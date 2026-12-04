"""Versioned SHA-256 ranges in the signed Godot distribution manifest."""
from __future__ import annotations

import hashlib
import mmap
import os
import re
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Condition, Event

from ...advanced.common import shape
from .._io import Rejected

CHUNK_BYTES = 1024**2
_MAX_WORKERS = 12
_MAX_RANGES_PER_JOB = 8
_SHA = re.compile(r"[0-9a-f]{64}")
_HASH_POOL = ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, _MAX_WORKERS), thread_name_prefix="godot-sha256")


def validate(policy, files):
    shape(policy, {"version", "chunk_bytes", "files"})
    indexed = policy["files"]
    if (type(policy["version"]) is not int or policy["version"] != 1
            or type(policy["chunk_bytes"]) is not int or policy["chunk_bytes"] != CHUNK_BYTES
            or type(indexed) is not list or len(indexed) != len(files)):
        raise ValueError("Unknown or incomplete Godot chunk policy.")
    for row, signed in zip(files, indexed):
        shape(signed, {"path", "file_sha256", "chunks"})
        size, chunks = row["bytes"], signed["chunks"]
        if (signed["path"] != row["path"] or signed["file_sha256"] != row["sha256"]
                or type(chunks) is not list or len(chunks) != (size + CHUNK_BYTES - 1) // CHUNK_BYTES):
            raise ValueError("Chunk inventory differs from the signed file inventory.")
        for index, chunk in enumerate(chunks):
            shape(chunk, {"offset", "bytes", "sha256"})
            offset = index * CHUNK_BYTES
            if (type(chunk["offset"]) is not int or chunk["offset"] != offset
                    or type(chunk["bytes"]) is not int or chunk["bytes"] != min(CHUNK_BYTES, size - offset)
                    or not isinstance(chunk["sha256"], str) or not _SHA.fullmatch(chunk["sha256"])):
                raise ValueError("Invalid or noncontiguous signed file range.")


def _changed(name):
    return Rejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed bytes or SHA-256.", path=name)


def _proof(method, covered, reads):
    return {"method": method, "file_streams": len(covered), "read_calls": reads,
            "bytes_hashed": sum(row["bytes_hashed"] for row in covered), "files": covered}


def snapshot(readers, operation):
    """Derive conventional hashes and per-range hashes from the same reads."""
    files, indexed, covered = [], [], []
    reads = 0
    for name, file in readers.items():
        before = os.fstat(file.fileno())
        size = before.st_size
        if size <= 0:
            raise _changed(name)
        whole, chunks = hashlib.sha256(), []
        for offset in range(0, size, CHUNK_BYTES):
            operation.check_cancel()
            width = min(CHUNK_BYTES, size - offset)
            block = file.read(width)
            reads += 1
            if len(block) != width:
                raise _changed(name)
            whole.update(block)
            chunks.append({"offset": offset, "bytes": width, "sha256": hashlib.sha256(block).hexdigest()})
        reads += 1
        if file.read(1):
            raise _changed(name)
        after = os.fstat(file.fileno())
        if (after.st_size, after.st_ino, after.st_mtime_ns) != (size, before.st_ino, before.st_mtime_ns):
            raise _changed(name)
        checksum = whole.hexdigest()
        files.append({"path": name, "bytes": size, "sha256": checksum})
        indexed.append({"path": name, "file_sha256": checksum, "chunks": chunks})
        covered.append({"path": name, "bytes_hashed": size, "chunks": len(chunks)})
    operation.check_cancel()
    return files, {"version": 1, "chunk_bytes": CHUNK_BYTES, "files": indexed}, _proof("full-and-chunk-sha256", covered, reads)


def _digest(view, offset, length):
    with view[offset:offset + length] as block:
        return hashlib.sha256(block).hexdigest()


def _check_chunks(view, chunks, name, operation):
    stopped = Event()

    def check(batch):
        for chunk in batch:
            if stopped.is_set():
                return
            operation.check_cancel()
            if _digest(view, chunk["offset"], chunk["bytes"]) != chunk["sha256"]:
                raise _changed(name)

    workers = min(len(chunks), os.cpu_count() or 1, _MAX_WORKERS)
    if workers == 1:
        check(chunks)
        return

    idle = Condition()
    active = 0

    def guarded_check(batch):
        # The lifetime guard also covers a job queued by a submit() that raised
        # before returning its future to the requesting thread.
        nonlocal active
        with idle:
            if stopped.is_set():
                return
            active += 1
        try:
            check(batch)
        finally:
            with idle:
                active -= 1
                if not active:
                    idle.notify_all()

    width = min(_MAX_RANGES_PER_JOB, (len(chunks) + workers - 1) // workers)
    pending = deque()
    try:
        for index in range(0, len(chunks), width):
            operation.check_cancel()
            pending.append(_HASH_POOL.submit(guarded_check, chunks[index:index + width]))
            if len(pending) >= workers + 1:
                pending[0].result()
                pending.popleft()
        while pending:
            operation.check_cancel()
            pending[0].result()
            pending.popleft()
    finally:
        stopped.set()
        for job in pending:
            job.cancel()
        with idle:
            idle.wait_for(lambda: not active)


def verify_held(readers, files, policy, operation):
    """Authenticate every byte through read-only views of the held file descriptors."""
    covered = []
    for row, signed in zip(files, policy["files"]):
        name, size, chunks = row["path"], row["bytes"], signed["chunks"]
        file = readers[name]
        if os.fstat(file.fileno()).st_size != size:
            raise _changed(name)
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as mapping, memoryview(mapping) as view:
            if len(view) != size:
                raise _changed(name)
            _check_chunks(view, chunks, name, operation)
        covered.append({"path": name, "bytes_hashed": size, "chunks": len(chunks)})
    operation.check_cancel()
    return _proof("signed-sha256-chunks-v1", covered, 0)
