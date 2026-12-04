"""Inspect a standalone plaintext Godot 4.6.3 PCK v3 using its real index."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import md5, sha256
from struct import Struct

from ... import core
from .._io import Rejected
from ..models import FileRef

_HEADER = Struct("<4s5I2Q")
_U32 = Struct("<I")
_ENTRY = Struct("<QQ16sI")
_RELATIVE_FILE_BASE = 2
_HEADER_BYTES = _HEADER.size + 64
_BLOCK = 1024 * 1024


@dataclass(frozen=True)
class PckEntry:
    path: str
    offset: int
    size: int
    sha256: str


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


def _index(handle, end):
    magic, version, major, minor, patch, flags, base, directory = _HEADER.unpack(_read(handle, _HEADER.size))
    if (magic, version, major, minor, patch, flags) != (b"GDPC", 3, 4, 6, 3, _RELATIVE_FILE_BASE):
        _invalid("M1 requires a standalone Godot 4.6.3 PCK v3 with a plaintext index.")
    if not _HEADER_BYTES <= base <= directory <= end - _U32.size:
        _invalid("Invalid PCK index or payload bounds.")
    handle.seek(directory)
    count, = _U32.unpack(_read(handle, _U32.size))
    if not 0 < count <= min(1_000_000, (end - handle.tell()) // (4 + 4 + _ENTRY.size)):
        _invalid("Invalid PCK entry count.")
    names, entries = set(), []
    for _ in range(count):
        length, = _U32.unpack(_read(handle, _U32.size))
        if not 0 < length <= 64 * 1024 or length % 4 or handle.tell() + length + _ENTRY.size > end:
            _invalid("Invalid PCK path length.")
        raw_name = _read(handle, length).rstrip(b"\0")
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            _invalid("Invalid UTF-8 PCK path.")
        offset, size, checksum, file_flags = _ENTRY.unpack(_read(handle, _ENTRY.size))
        offset += base
        if (not name or ":" in name or "\\" in name or any(ord(char) < 32 for char in name)
                or any(part in {"", ".", ".."} for part in name.split("/")) or name.casefold() in names
                or file_flags != 0 or offset + size > directory):
            _invalid("Invalid, encrypted, delta, or duplicate PCK entry.")
        if _private_path(name):
            raise Rejected("PRIVATE_ARTIFACT", "PCK index contains a private mapping, plugin or build file.", path=name)
        names.add(name.casefold())
        entries.append((offset, size, name, checksum))
    if handle.tell() != end:
        _invalid("Unexpected trailing PCK data.")
    return sorted(entries)


def _payload(handle, entries, forbidden):
    overlap = max(map(len, forbidden)) - 1
    previous_end = 0
    for offset, size, name, expected in entries:
        if size and offset < previous_end:
            _invalid("PCK payload ranges overlap.")
        previous_end = max(previous_end, offset + size)
        handle.seek(offset)
        checksum, content = md5(usedforsecurity=False), sha256()
        remaining, tail = size, b""
        while remaining:
            raw = _read(handle, min(_BLOCK, remaining))
            window = tail + raw
            if any(marker in window for marker in forbidden):
                raise Rejected("PRIVATE_ARTIFACT", "PCK content references private mapping or editor plugin data.", path=name)
            tail = window[-overlap:]
            checksum.update(raw)
            content.update(raw)
            remaining -= len(raw)
        if checksum.digest() != expected:
            _invalid("PCK content disagrees with the indexed checksum.")
        yield PckEntry(name, offset, size, content.hexdigest())


def inspect_plain_pck(artifact: FileRef, *, mapping_name=None) -> tuple[PckEntry, ...]:
    markers = (b".gd.map", b'"source_mappings"', b"res://addons/gdmaim/", b"gdbc.gdextension",
               b"ignore_tokens.txt")
    if mapping_name:
        markers += (mapping_name.encode("utf-8"),)
    with artifact.path.open("rb") as handle:
        entries = _index(handle, artifact.size)
        indexed = tuple(_payload(handle, entries, markers))
    if artifact.path.stat().st_size != artifact.size or core.file_digest(artifact.path) != artifact.sha256:
        _invalid("PCK changed during inspection.")
    return tuple(sorted(indexed, key=lambda entry: entry.path))
