"""Scan complete lease material in our own candidate files without emitting it."""
from __future__ import annotations

from hashlib import sha256

from .._io import Rejected

_BLOCK_BYTES = 1024 * 1024


def residue_counts(path, material, *, operation, expected=None):
    lower = material.hex().encode("ascii")
    patterns = (material, lower, lower.upper())
    totals = [0, 0, 0]
    tail = b""
    digest, size = sha256(), 0
    with path.open("rb") as source:
        while chunk := source.read(_BLOCK_BYTES):
            operation.check_cancel()
            digest.update(chunk)
            size += len(chunk)
            window = tail + chunk
            for index, pattern in enumerate(patterns):
                # A match is new when its last byte is in the current chunk.
                start = max(0, len(tail) - len(pattern) + 1)
                while (match := window.find(pattern, start)) >= 0:
                    totals[index] += 1
                    start = match + 1
            tail = window[-(len(lower) - 1):]
    if patterns[1] == patterns[2]:
        totals[2] = 0
    if expected is not None and (digest.hexdigest(), size) != (expected.sha256, expected.size):
        raise Rejected("PCK_EVIDENCE_MISMATCH", "The scanned bytes differ from the approved candidate file.")
    return dict(zip(("raw", "hex_lower", "hex_upper"), totals))


def require_no_key_residue(path, material, *, operation, expected=None):
    counts = residue_counts(path, material, operation=operation, expected=expected)
    if any(counts.values()):
        raise Rejected("TEMPLATE_KEY_RESIDUE", "A candidate file contains complete asset key material.")
    return counts
