import hashlib
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from steam_release_guard import core
from steam_release_guard.operations import Operation
from steam_release_guard.protection._io import Rejected, file_ref
from steam_release_guard.protection.assets import classify_assets
from steam_release_guard.protection.godot.adapter import GodotM1Adapter
from steam_release_guard.protection.godot.export import Probe, export_pack, require_probe
from steam_release_guard.protection.godot.fork import BANNER_VERSION
from steam_release_guard.protection.godot.pck import inspect_plain_pck
from steam_release_guard.protection.godot.scan import scan_project
from steam_release_guard.protection.grgpack import GRGPack, RELEASE_DOMAIN, SIGN_DOMAIN
from steam_release_guard.protection.models import (
    AssetsPolicy, ClassificationRequest, EncryptRequest, EvidenceRef, FileRef, NativeCarrierEvidence,
    NativeCarrierIdentity, PlanRequest, PrepareBuildRequest, RunWorkspace,
)
from steam_release_guard.protection.planning import plan_digest
from steam_release_guard.protection.profile import canonical_json


class NativeCarrierTests(unittest.TestCase):
    def test_closed_pairs_and_legacy_grgpack_contracts(self):
        godot = NativeCarrierIdentity("godot-pck", "build", "game", "test-1", "game.pck")
        unreal = NativeCarrierIdentity("unreal-pak", "encrypt", "game", "test-1", "Content/Paks/game.pak")
        self.assertEqual((godot.engine, unreal.engine), ("godot", "unreal"))
        for kwargs in ({"protection_stage": "encrypt"}, {"kind": "grgpack"},
                       {"relative_path": "../game.pck"}, {"relative_path": "game.pak"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(godot, **kwargs)
        ref = FileRef(Path("game.pak"), 100, "1" * 64)
        evidence = (EvidenceRef("engine-artifact.json", "2" * 64),)
        self.assertEqual(NativeCarrierEvidence(unreal, ref, "build", "not_verified").encryption, "not_verified")
        self.assertEqual(NativeCarrierEvidence(unreal, ref, "build", "plaintext", evidence).encryption, "plaintext")
        self.assertEqual(NativeCarrierEvidence(unreal, ref, "encrypt", "encrypted_verified", evidence).identity, unreal)
        with self.assertRaises(ValueError):
            NativeCarrierEvidence(unreal, ref, "build", "encrypted_verified", evidence)
        with self.assertRaises(ValueError):
            NativeCarrierEvidence(unreal, ref, "encrypt", "encrypted_verified")
        self.assertEqual(RELEASE_DOMAIN, b"GRGRelease-v1\x00")
        self.assertEqual(SIGN_DOMAIN, b"GRGPack-v1\x00")

    def test_classification_propagates_identity_and_blocks_grgpack_encryption(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = core.Project(root, "godot", "4.6.3", root / "project.godot")
            native = NativeCarrierIdentity("godot-pck", "build", "game", "m1", "game.pck")
            request = ClassificationRequest(project, (), AssetsPolicy("disabled", ()), native)
            self.assertEqual(classify_assets(request, operation=Operation()).native_carrier, native)
            with self.assertRaises(Rejected):
                classify_assets(replace(request, policy=AssetsPolicy("grgpack", ())), operation=Operation())
            with self.assertRaises(Rejected):
                classify_assets(replace(request, project=replace(project, engine="unreal")), operation=Operation())
            pack = GRGPack(None, None)
            native_plan = pack.classify(request, operation=Operation()).value
            self.assertIsNone(pack.classify(replace(request, native_carrier=None), operation=Operation()).value.native_carrier)
            unsupported = pack.encrypt(EncryptRequest(None, native_plan, None, None, None, None), operation=Operation())
            self.assertEqual(unsupported.error.code, "PACK_INVALID")


class GodotPlanTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "project"
        self.source.mkdir()
        (self.source / "project.godot").write_text(
            'config_version=5\n[application]\nrun/main_scene="res://room.tscn"\n'
            '[autoload]\nLedger="*res://room.gd"\n', encoding="utf-8")
        (self.source / "room.gd").write_text(
            '''extends Node
signal collected(item)
@export_range(
    0, 100
) var amount: int
func callback():
    collected.connect(callback)
    call(
        &"update_score",
        2,
    )
    Callable(self, "receive")
    connect("string_signal", callback)
    call("prefix" + suffix)
    get_node_or_null(lookup)
    var target = $"SceneRoot/Child"
    var scene = preload("res://room.tscn")
    # call("comment_only")
    print("call('string_only')")
''', encoding="utf-8")
        (self.source / "room.tscn").write_text(
            '[ext_resource type="Script" path="res://room.gd" id="1"]\n'
            '[node name="SceneRoot" type="Node"]\n'
            '[connection signal="pressed" from="Child" to="." method="on_pressed"]\n', encoding="utf-8")
        (self.source / "binary.scn").write_bytes(b"fixture")

    def test_scan_reports_literal_and_indirect_references_with_stable_locations(self):
        files = ["room.tscn", "room.gd", "project.godot", "binary.scn"]
        scan = scan_project(self.source, files, operation=Operation())
        self.assertEqual(scan, scan_project(self.source, reversed(files), operation=Operation()))
        self.assertEqual(scan.whitelist,
                         ("Child", "Ledger", "SceneRoot", "amount", "callback", "collected", "on_pressed",
                          "pressed", "receive", "string_signal", "update_score"))
        self.assertEqual({item.kind for item in scan.findings if item.review},
                         {"unsupported_format", "dynamic_name", "node_path"})
        self.assertTrue(any(item.review and item.line == 14 and item.path == "room.gd" for item in scan.findings))
        self.assertTrue(any(item.value == "res://room.gd" and item.kind == "resource_path" for item in scan.findings))

    def test_read_only_approval_binds_source_review_dependencies_and_seed(self):
        class PinnedTools:
            template = self.root / "template.exe"

            def __init__(self, name):
                self.name = name

            def verify(self):
                return {"tool": self.name}

        def preview(*, seed=17, reviewed=(), tool="one"):
            adapter = GodotM1Adapter(PinnedTools(tool), self.root / "run", Probe(("--probe",), ("verified",)),
                                     seed=seed, reviewed=reviewed)
            return adapter, adapter.preview(self.source, "game", "m1")

        adapter, (detected, pending, digest) = preview()
        _, (detected, accepted, accepted_digest) = preview(reviewed=pending.effective_options["unresolved"])
        self.assertFalse(accepted.effective_options["unresolved"])
        self.assertNotEqual(digest, accepted_digest)
        self.assertNotEqual(digest, preview(seed=37)[1][2])
        self.assertNotEqual(digest, preview(tool="two")[1][2])
        old = replace(pending, native_carrier=None)
        options = {key: getattr(old, key) for key in ("build_id", "profile_sha256", "source_manifest_sha256",
                   "adapter_version", "key_versions", "changes", "effective_options", "required_checks")}
        options.update(assets=[], source=str(detected.project.root), engine="godot", engine_version="4.6.3",
                       work_root=str(adapter.root))
        self.assertEqual(plan_digest(detected, old, adapter.root), core.digest(canonical_json(options)))
        self.assertNotEqual(plan_digest(detected, old, adapter.root), digest)
        (self.source / "room.gd").write_bytes((self.source / "room.gd").read_bytes() + b"\n# delta\n")
        self.assertNotEqual(digest, preview()[1][2])
        self.assertFalse(adapter.root.exists())
        staged = RunWorkspace("m1", detected.project, adapter.root / "build", adapter.root / "evidence",
                              adapter.root / "candidate", digest)
        self.assertEqual(adapter.before_build(PrepareBuildRequest(staged, pending), operation=Operation()).error.code,
                         "PLAN_STALE")
        self.assertEqual(adapter.plan(PlanRequest(detected, None, "m1", "0" * 64, ()), operation=Operation()).error.code,
                         "ADAPTER_UNAVAILABLE")
        self.assertEqual(adapter.after_build(None, operation=Operation()).error.code, "NOT_VERIFIED")


class PckAndRuntimeTests(unittest.TestCase):
    @staticmethod
    def packed(rows, *, flags=2):
        payload, index = bytearray(), bytearray(struct.pack("<I", len(rows)))
        for name, data, file_flags in rows:
            encoded = name.encode()
            encoded += bytes(-len(encoded) % 4)
            index.extend(struct.pack("<I", len(encoded)) + encoded)
            index.extend(struct.pack("<QQ16sI", len(payload), len(data), hashlib.md5(data, usedforsecurity=False).digest(),
                                     file_flags))
            payload.extend(data)
        header = struct.pack("<4s5I2Q", b"GDPC", 3, 4, 6, 3, flags, 104, 104 + len(payload)) + bytes(64)
        return header + payload + index

    def test_pck_validates_payload_metadata_and_private_markers(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.pck"
            data = self.packed([("project.binary", b"ECFG", 0), ("game.gd", b"extends Node", 0)])
            path.write_bytes(data)
            self.assertEqual([item.path for item in inspect_plain_pck(file_ref(path))], ["game.gd", "project.binary"])
            for fixture, code in (
                (data[:-3], "PCK_INVALID"),
                (data + b"trailing", "PCK_INVALID"),
                (data.replace(b"ECFG", b"FAKE"), "PCK_INVALID"),
                (self.packed([("game.gd", b"data", 1)]), "PCK_INVALID"),
                (self.packed([("game.gd", b"data", 0)], flags=3), "PCK_INVALID"),
                (self.packed([("game.gd", b"data", 0), ("Game.gd", b"data", 0)]), "PCK_INVALID"),
                (self.packed([("addons/gdmaim/payload.gd", b"data", 0)]), "PRIVATE_ARTIFACT"),
                (self.packed([(".godot/uid_cache.bin", b"res://addons/gdmaim/plugin.cfg", 0)]), "PRIVATE_ARTIFACT"),
                (self.packed([("alias.bin", b'x' * (1024**2 - 2) + b'"source_mappings"', 0)]), "PRIVATE_ARTIFACT"),
            ):
                with self.subTest(code=code, size=len(fixture)), self.assertRaises(Rejected) as rejected:
                    path.write_bytes(fixture)
                    inspect_plain_pck(file_ref(path))
                self.assertEqual(rejected.exception.code, code)

    def test_probe_requires_runtime_evidence_even_on_exit_zero(self):
        probe = Probe(("--probe",), ("start", "click", "finish"))
        banner = f"Godot Engine v{BANNER_VERSION}\n"
        require_probe(0, banner + "start\nclick\nfinish\n", probe)
        for code, details in ((0, "start\nfinish\n"), (0, "click\nstart\nfinish\n"),
                              (0, "start\nclick\nSCRIPT ERROR: input failed\nfinish\n"),
                              (23, "start\nclick\nfinish\n")):
            with self.subTest(code=code, details=details), self.assertRaises(Rejected):
                require_probe(code, banner + details, probe)

    def test_exit_zero_with_missing_plugin_evidence_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "game.pck"
            package.touch()
            tools = type("Tools", (), {"archive": root / "plugin.zip", "editor_console": root / "editor.exe"})()
            module = "steam_release_guard.protection.godot.export"
            with patch(module + ".install_fork"), patch(module + "._invoke", return_value=(0, f"Godot Engine v{BANNER_VERSION}")):
                with self.assertRaises(Rejected) as rejected:
                    export_pack(tools, root, package, root, root, Operation())
            self.assertEqual(rejected.exception.code, "EXPORT_INCOMPLETE")
