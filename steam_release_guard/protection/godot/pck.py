"""Observe the index and payload checksums of our standalone Godot 4.6.3/4.7.2 PCK v3/v4."""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import md5, sha256
from io import BytesIO
from struct import Struct

from ... import core
from ...operations import Operation
from .._io import Rejected
from ..models import FileRef
from ._cng import pck_decryptor

_SUPPORTED_HEADERS = {
    "4.6.3": (b"GDPC", 3, 4, 6, 3),
    "4.7.2": (b"GDPC", 4, 4, 7, 2),
}

_HEADER = Struct("<4s5I2Q")
_U32 = Struct("<I")
_ENTRY = Struct("<QQ16sI")
_ENCRYPTED_REGION = Struct("<16sQ16s")
_ENCRYPTED = 1
_RELATIVE_FILE_BASE = 2
_HEADER_BYTES = _HEADER.size + 64
_BLOCK = 1024 * 1024
_INDEX_LIMIT = 64 * _BLOCK


@dataclass(frozen=True)
class PckEntry:
    path: str
    offset: int
    size: int
    sha256: str


@dataclass(frozen=True)
class PckInspection:
    entries: tuple[PckEntry, ...]
    header_flags: int
    encrypted_paths: tuple[str, ...]


def _invalid(description):
    raise Rejected("PCK_INVALID", description)


def _read(handle, count):
    raw = handle.read(count)
    if len(raw) != count:
        _invalid("Truncated PCK index or payload.")
    return raw


def _private_path(name):
    parts = name.casefold().split("/")
    return (any(part in {"gdmaim", ".gdmaim", "gdbc", ".steam-release-guard", "ignore_tokens.txt"}
                or part.startswith(("gdbc.", "libgdbc.")) or part.endswith(".gd.map") for part in parts))


def _cipher_size(size):
    return (size + 15) & ~15


def _encrypted_blocks(handle, limit, decrypt, operation, *, size=None, checksum=None):
    if handle.tell() + _ENCRYPTED_REGION.size > limit:
        _invalid("Truncated Godot encrypted region header.")
    expected, length, iv = _ENCRYPTED_REGION.unpack(_read(handle, _ENCRYPTED_REGION.size))
    if (handle.tell() + _cipher_size(length) != limit or (size is not None and length != size)
            or (checksum is not None and expected != checksum)):
        _invalid("Encrypted region disagrees with its PCK bounds or index.")
    actual = md5(usedforsecurity=False)
    remaining = length
    while remaining:
        operation.check_cancel()
        count = min(_BLOCK, remaining)
        ciphertext = _read(handle, _cipher_size(count))
        decoded = decrypt(ciphertext, iv)
        iv = ciphertext[-16:]
        if len(decoded) != len(ciphertext) or any(decoded[count:]):
            _invalid("Godot encrypted region has invalid decoded padding.")
        chunk = decoded[:count]
        actual.update(chunk)
        yield chunk
        remaining -= count
    if actual.digest() != expected:
        _invalid("Godot encrypted region failed its decoded checksum.")


def _index(handle, end, count, base, directory, operation, secret_markers):
    if not 0 < count <= min(1_000_000, (end - handle.tell()) // (4 + 4 + _ENTRY.size)):
        _invalid("Invalid PCK entry count.")
    names, entries = set(), []
    for _ in range(count):
        operation.check_cancel()
        length, = _U32.unpack(_read(handle, _U32.size))
        if not 0 < length <= 64 * 1024 or length % 4 or handle.tell() + length + _ENTRY.size > end:
            _invalid("Invalid PCK path length.")
        raw_name = _read(handle, length).rstrip(b"\0")
        if any(marker in raw_name for marker in secret_markers):
            raise Rejected("PRIVATE_ARTIFACT", "A PCK path contains restricted material.")
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            _invalid("Invalid UTF-8 PCK path.")
        offset, size, checksum, file_flags = _ENTRY.unpack(_read(handle, _ENTRY.size))
        offset += base
        wire_size = _ENCRYPTED_REGION.size + _cipher_size(size) if file_flags & _ENCRYPTED else size
        if (not name or ":" in name or "\\" in name or any(ord(char) < 32 for char in name)
                or any(part in {"", ".", ".."} for part in name.split("/")) or name.casefold() in names
                or file_flags not in {0, _ENCRYPTED} or offset + wire_size > directory):
            _invalid("Invalid, delta, or duplicate PCK entry.")
        if _private_path(name):
            raise Rejected("PRIVATE_ARTIFACT", "PCK index contains a private mapping, plugin or build file.", path=name)
        names.add(name.casefold())
        entries.append((offset, wire_size, size, name, checksum, file_flags))
    if handle.tell() != end:
        _invalid("Unexpected trailing PCK data.")
    return sorted(entries)


def _plain_blocks(handle, size, operation):
    while size:
        operation.check_cancel()
        raw = _read(handle, min(_BLOCK, size))
        yield raw
        size -= len(raw)


def _payload(handle, entries, forbidden, decrypt, operation):
    overlap = max(map(len, forbidden)) - 1
    previous_end = 0
    for offset, wire_size, size, name, expected, flag in entries:
        if wire_size and offset < previous_end:
            _invalid("PCK payload ranges overlap.")
        previous_end = max(previous_end, offset + wire_size)
        handle.seek(offset)
        checksum, content = md5(usedforsecurity=False), sha256()
        blocks = (_encrypted_blocks(handle, offset + wire_size, decrypt, operation, size=size, checksum=expected)
                  if flag else _plain_blocks(handle, size, operation))
        tail = b""
        for raw in blocks:
            window = tail + raw
            if any(marker in window for marker in forbidden):
                raise Rejected("PRIVATE_ARTIFACT", "PCK content references private mapping or editor plugin data.", path=name)
            tail = window[-overlap:]
            checksum.update(raw)
            content.update(raw)
        if checksum.digest() != expected:
            _invalid("PCK content disagrees with the indexed checksum.")
        yield PckEntry(name, offset, size, content.hexdigest())


def _header(handle, *, engine=None):
    magic, version, major, minor, patch, flags, base, directory = _HEADER.unpack(_read(handle, _HEADER.size))
    allowed = (_SUPPORTED_HEADERS[engine],) if engine is not None else tuple(_SUPPORTED_HEADERS.values())
    if ((magic, version, major, minor, patch) not in allowed
            or flags not in {_RELATIVE_FILE_BASE, _RELATIVE_FILE_BASE | _ENCRYPTED}):
        label = f"Godot {engine}" if engine else "Godot 4.6.3/4.7.2"
        _invalid(f"Expected a standalone {label} PCK with supported flags.")
    return flags, base, directory


def require_directory_flag(artifact, encrypted, *, engine=None):
    with artifact.path.open("rb") as handle:
        flags, _, _ = _header(handle, engine=engine)
    if bool(flags & _ENCRYPTED) != encrypted:
        raise Rejected("PCK_SCOPE_MISMATCH", "The actual PCK directory mark differs from the approved scope.")
    return flags


def parse_exclude_filters(raw: str) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def is_excluded_path(path: str, patterns: tuple[str, ...]) -> bool:
    if not patterns:
        return False
    lowered = path.casefold()
    base = lowered.rsplit("/", 1)[-1]
    return any(fnmatchcase(lowered, pat.casefold()) or fnmatchcase(base, pat.casefold()) for pat in patterns)


def _inspect(artifact, mapping_name, *, directory_encrypted, decrypt, operation, map_prefix=b"", secret_markers=(),
             engine=None, excluded_patterns=()):
    markers = (b".gd.map", b'"source_mappings"', b"res://addons/gdmaim/", b"gdbc.gdextension",
               b"ignore_tokens.txt")
    if mapping_name:
        markers += (mapping_name.encode("utf-8"),)
    if map_prefix:
        markers += (map_prefix,)
    with artifact.path.open("rb") as handle:
        flags, base, directory = _header(handle, engine=engine)
        if bool(flags & _ENCRYPTED) != directory_encrypted:
            if decrypt is None:
                _invalid("M1 requires a standalone Godot PCK with a plaintext index.")
            raise Rejected("PCK_SCOPE_MISMATCH", "The actual PCK directory encryption flag differs from the approved scope.")
        if not _HEADER_BYTES <= base <= directory <= artifact.size - _U32.size:
            _invalid("Invalid PCK index or payload bounds.")
        handle.seek(directory)
        count, = _U32.unpack(_read(handle, _U32.size))
        if directory_encrypted:
            if artifact.size - handle.tell() > _INDEX_LIMIT:
                _invalid("Encrypted PCK directory exceeds the verification limit.")
            index = BytesIO(b"".join(_encrypted_blocks(handle, artifact.size, decrypt, operation)))
            end = index.getbuffer().nbytes
        else:
            index, end = handle, artifact.size
        entries = _index(index, end, count, base, directory, operation, secret_markers)
        encrypted_paths = tuple(sorted(name for _, _, _, name, _, flag in entries if flag))
        if decrypt is None and encrypted_paths:
            _invalid("Unexpected encrypted entry in the M1 plaintext PCK.")
        if decrypt is not None:
            expected_encrypted = tuple(sorted(name for _, _, _, name, _, _ in entries
                                              if not is_excluded_path(name, excluded_patterns)))
            if encrypted_paths != expected_encrypted:
                raise Rejected("PCK_SCOPE_MISMATCH", "Actual PCK file encryption flags differ from the approved scope.")
        indexed = tuple(_payload(handle, entries, (*markers, *secret_markers), decrypt, operation))
    if artifact.path.stat().st_size != artifact.size or core.file_digest(artifact.path) != artifact.sha256:
        _invalid("PCK changed during inspection.")
    return PckInspection(tuple(sorted(indexed, key=lambda entry: entry.path)), flags, encrypted_paths)


def inspect_plain_pck(artifact: FileRef, *, mapping_name=None, engine=None) -> tuple[PckEntry, ...]:
    return _inspect(artifact, mapping_name, directory_encrypted=False, decrypt=None,
                    operation=Operation(), engine=engine).entries


def inspect_encrypted_pck(artifact: FileRef, *, mapping_name, directory_encrypted, material, operation, map_prefix=b"",
                          engine=None, excluded_patterns=()):
    with pck_decryptor(material) as decrypt:
        hex_text = material.hex().encode("ascii")
        return _inspect(artifact, mapping_name, directory_encrypted=directory_encrypted, decrypt=decrypt,
                        operation=operation, map_prefix=map_prefix, secret_markers=(material, hex_text, hex_text.upper()),
                        engine=engine, excluded_patterns=excluded_patterns)
