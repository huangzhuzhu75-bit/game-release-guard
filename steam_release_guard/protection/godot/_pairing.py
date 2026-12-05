"""Verify a specific template with a fresh, disposable encrypted Godot project."""
from __future__ import annotations

import shutil
import struct
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import md5
from pathlib import Path
from secrets import token_bytes, token_hex
from tempfile import TemporaryDirectory
from time import sleep

from ... import core
from .._io import Rejected, file_ref
from ._cng import pck_encryptor
from ._desktop import run_pairing_process
from .export import host_path
from .lease import child_environment


@contextmanager
def _temporary_probe(root):
    temporary = TemporaryDirectory(prefix="pairing-", dir=root)
    try:
        yield Path(temporary.name)
    finally:
        # Windows can briefly hold the executable image after the process exits.
        for attempt in range(21):
            try:
                temporary.cleanup()
                break
            except PermissionError:
                if attempt == 20:
                    raise Rejected("TEMPLATE_PAIRING_FAILED", "The private Godot probe directory could not be cleaned up.") from None
                sleep(0.15)


def _probe_pack(marker, material, *, engine="4.6.3"):
    pck_ver, major, minor, patch = (4, 4, 7, 2) if engine == "4.7.2" else (3, 4, 6, 3)
    files = (
        (b"project.godot", b'config_version=5\n[application]\nrun/main_scene="res://probe.tscn"\n'
                            b'[rendering]\nrenderer/rendering_method="gl_compatibility"\n'),
        (b"probe.tscn", b'[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://probe.gd" id="1"]\n'
                         b'[node name="Probe" type="Node"]\nscript = ExtResource("1")\n'),
        (b"probe.gd", b'extends Node\nfunc _ready() -> void:\n\tprint("' + marker + b'")\n\tget_tree().quit(0)\n'),
        (b".godot/global_script_class_cache.cfg", b"list=Array[Dictionary]([])\n"),
    )
    payload, directory = bytearray(), bytearray()
    with pck_encryptor(material) as encrypt:
        def region(data, checksum):
            iv = token_bytes(16)
            return struct.pack("<16sQ16s", checksum, len(data), iv) + encrypt(data + bytes(-len(data) % 16), iv)

        for name, data in files:
            name += bytes(-len(name) % 4)
            checksum = md5(data, usedforsecurity=False).digest()
            directory.extend(struct.pack("<I", len(name)) + name)
            directory.extend(struct.pack("<QQ16sI", len(payload), len(data), checksum, 1))
            payload.extend(region(data, checksum))
        encrypted_index = region(bytes(directory), md5(directory, usedforsecurity=False).digest())
    base = 104
    return (struct.pack("<4s5I2Q", b"GDPC", pck_ver, major, minor, patch, 3, base, base + len(payload)) + bytes(64)
            + payload + struct.pack("<I", len(files)) + encrypted_index)


def require_pairing(template, version, material, evidence_root, *, operation, engine="4.6.3"):
    """Run the exact template with a package protected by the active lease."""
    receipt = {"template_sha256": template.sha256, "key_version": asdict(version), "exit_code": None,
               "challenge_observed": False, "mount_error_observed": False, "private_desktop": True}
    try:
        operation.step("checking Godot template and asset lease pairing")
        with _temporary_probe(evidence_root) as folder:
            image, sidecar = folder / "binding.exe", folder / "binding.pck"
            shutil.copyfile(template.path, image)
            if core.file_digest(image) != template.sha256:
                raise Rejected("TEMPLATE_MISMATCH", "The Godot template changed before its pairing probe.")
            marker = ("GRG_PAIRING_OK " + token_hex(16)).encode("ascii")
            sidecar.write_bytes(_probe_pack(marker, material, engine=engine))
            path = host_path(folder)
            env = dict(child_environment(), APPDATA=path, LOCALAPPDATA=path, TEMP=path, TMP=path, TMPDIR=path)
            command = [host_path(image), "--headless", "--quit-after", "90"]
            code, log, alerts = run_pairing_process(command, path, folder / "probe.log", env, operation=operation)
            receipt.update(exit_code=code, challenge_observed=log.splitlines().count(marker) == 1,
                           mount_error_observed=b"Can't open encrypted pack directory" in log,
                           acknowledged_alerts=alerts)
            if (code == 1 and receipt["mount_error_observed"]
                    and b"MD5 sum of the decrypted file does not match" in log
                    and not receipt["challenge_observed"]):
                raise Rejected("TEMPLATE_KEY_MISMATCH", "The Godot template rejected the leased asset key before export.")
            if (code != 0 or not receipt["challenge_observed"] or receipt["mount_error_observed"] or alerts
                    or any(line.startswith((b"ERROR:", b"SCRIPT ERROR:")) for line in log.splitlines())):
                raise Rejected("TEMPLATE_PAIRING_FAILED", "The Godot template did not complete its private pairing probe.")
            if file_ref(template.path) != template or core.file_digest(image) != template.sha256:
                raise Rejected("TEMPLATE_MISMATCH", "The Godot template changed during its pairing probe.")
        return receipt
    finally:
        core.write_json(evidence_root / "template-pairing.json", receipt)
