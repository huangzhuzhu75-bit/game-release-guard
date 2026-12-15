"""Cross-platform pure-byte PE Authenticode & Windows 11 SAC (0x11C7) inspector.

Checks PE directory and WIN_CERTIFICATE record headers offline.
Does not validate signature contents, certificate chains or Windows policy.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .operations import GuardError

RULE_WIN_UNSIGNED_PE_SAC_RISK = "WIN_UNSIGNED_PE_SAC_RISK"
RULE_WIN_PE_SIGNATURE_UNKNOWN = "WIN_PE_SIGNATURE_UNKNOWN"
MAX_AUTHENTICODE_EVIDENCE_PATHS = 64

_PE_MAGIC_32 = 0x010B
_PE_MAGIC_64 = 0x020B
_WIN_CERT_TYPE_PKCS_SIGNED = 0x0002
_MAX_WIN_CERT_TABLE_ENTRIES = 16


@dataclass(frozen=True)
class PEAuthenticodeResult:
    rel_path: str
    signed: bool
    reason: str
    format: str = ""
    cert_table_offset: int = 0
    cert_table_size: int = 0
    cert_revision: int = 0
    cert_type: int = 0


def _incomplete_binary_read_error(rel_label: str) -> GuardError:
    return GuardError(
        f'Inspection incomplete: cannot read Windows binary "{rel_label}". '
        "Close the editor or check file access, then retry."
    )


def is_windows_pe_filename(name: str) -> bool:
    lower = name.lower()
    return lower.endswith(".exe") or lower.endswith(".dll")


def inspect_pe_authenticode(full_path: Path | str, rel_label: str = "") -> PEAuthenticodeResult:
    """Inspect a Windows .exe or .dll via pure-byte PE header parsing.

    Raises GuardError("Inspection incomplete: ...") if the file cannot be opened or read.
    """
    path = Path(full_path)
    label = rel_label or str(path)

    try:
        fh = path.open("rb")
    except OSError:
        raise _incomplete_binary_read_error(label) from None

    with fh:
        try:
            st = os.fstat(fh.fileno())
            if not os.path.isfile(path):
                raise _incomplete_binary_read_error(label)
            file_size = st.st_size
        except OSError:
            raise _incomplete_binary_read_error(label) from None

        def read_exact(offset: int, length: int) -> bytes | None:
            if offset < 0 or length < 0 or offset > file_size or length > file_size - offset:
                return None
            try:
                fh.seek(offset)
                data = fh.read(length)
            except OSError:
                raise _incomplete_binary_read_error(label) from None
            if len(data) != length:
                raise _incomplete_binary_read_error(label)
            return data

        if file_size < 64:
            if file_size > 0:
                read_exact(0, file_size)
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="file_too_small")

        dos_hdr = read_exact(0, 64)
        if dos_hdr is None or dos_hdr[:2] != b"MZ":
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="not_pe_mz")

        e_lfanew = struct.unpack_from("<I", dos_hdr, 0x3C)[0]
        if e_lfanew < 64 or e_lfanew + 24 > file_size:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="truncated_pe_header")

        pe_coff = read_exact(e_lfanew, 24)
        if pe_coff is None or pe_coff[:4] != b"PE\x00\x00":
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="invalid_pe_signature")

        opt_size = struct.unpack_from("<H", pe_coff, 20)[0]
        opt_off = e_lfanew + 24
        if opt_size < 2 or opt_off + opt_size > file_size:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="truncated_optional_header")

        opt_hdr = read_exact(opt_off, opt_size)
        if opt_hdr is None:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="truncated_optional_header")

        magic = struct.unpack_from("<H", opt_hdr, 0)[0]
        if magic == _PE_MAGIC_32:
            fmt = "PE32"
            num_dir_off = 92
            sec_dir_off = 128  # 96 + 4*8
            min_opt_size = 136
        elif magic == _PE_MAGIC_64:
            fmt = "PE32+"
            num_dir_off = 108
            sec_dir_off = 144  # 112 + 4*8
            min_opt_size = 152
        else:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="unsupported_optional_header_magic")

        if opt_size < min_opt_size:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="no_security_directory_slot", format=fmt)

        num_rva_and_sizes = struct.unpack_from("<I", opt_hdr, num_dir_off)[0]
        if num_rva_and_sizes <= 4:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="no_security_directory", format=fmt)

        if num_rva_and_sizes > (opt_size - num_dir_off - 4) // 8:
            return PEAuthenticodeResult(rel_path=label, signed=False, reason="invalid_directory_count", format=fmt)

        cert_table_offset, cert_table_size = struct.unpack_from("<II", opt_hdr, sec_dir_off)
        if cert_table_offset == 0 and cert_table_size == 0:
            return PEAuthenticodeResult(
                rel_path=label,
                signed=False,
                reason="unsigned_no_certificate_table",
                format=fmt,
            )
        if cert_table_offset < opt_off + opt_size or cert_table_offset % 8 or cert_table_size < 8:
            return PEAuthenticodeResult(
                rel_path=label,
                signed=False,
                reason="invalid_certificate_table",
                format=fmt,
                cert_table_offset=cert_table_offset,
                cert_table_size=cert_table_size,
            )

        table_start = cert_table_offset
        table_end = table_start + cert_table_size
        if table_end > file_size:
            return PEAuthenticodeResult(
                rel_path=label,
                signed=False,
                reason="truncated_certificate_table",
                format=fmt,
                cert_table_offset=cert_table_offset,
                cert_table_size=cert_table_size,
            )

        pos = table_start
        revision = 0
        for _ in range(_MAX_WIN_CERT_TABLE_ENTRIES):
            if pos + 8 > table_end:
                break
            cert_hdr = read_exact(pos, 8)
            if cert_hdr is None:
                break
            dw_length, w_revision, w_cert_type = struct.unpack("<IHH", cert_hdr)
            aligned = (dw_length + 7) & ~7
            if dw_length <= 8 or pos + aligned > table_end or w_revision not in (0x0100, 0x0200):
                break
            if w_cert_type == _WIN_CERT_TYPE_PKCS_SIGNED:
                revision = w_revision
            pos += aligned

        if pos == table_end and revision:
            return PEAuthenticodeResult(
                rel_path=label,
                signed=True,
                reason="embedded_authenticode_pkcs7_present",
                format=fmt,
                cert_table_offset=cert_table_offset,
                cert_table_size=cert_table_size,
                cert_revision=revision,
                cert_type=_WIN_CERT_TYPE_PKCS_SIGNED,
            )

        return PEAuthenticodeResult(
            rel_path=label,
            signed=False,
            reason="invalid_win_certificate",
            format=fmt,
            cert_table_offset=cert_table_offset,
            cert_table_size=cert_table_size,
        )


def _bound_evidence_paths(paths: list[str], kind_label: str) -> list[str]:
    evidence = paths[:MAX_AUTHENTICODE_EVIDENCE_PATHS]
    omitted = len(paths) - len(evidence)
    if omitted:
        evidence.append(f"... (+{omitted} more {kind_label} files omitted)")
    return evidence


def audit_windows_authenticode(
    targets: Sequence[tuple[Path | str, str]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Inspect all supplied Windows .exe and .dll targets and return (finding_or_None, summary)."""
    signed_files: list[str] = []
    unsigned_files: list[str] = []
    invalid_files: list[str] = []
    unknown_files: list[str] = []
    reasons: dict[str, str] = {}

    for full_path, rel_path in sorted(targets, key=lambda item: item[1]):
        info = inspect_pe_authenticode(full_path, rel_path)
        if info.reason == "embedded_authenticode_pkcs7_present":
            signed_files.append(rel_path)
        elif info.reason == "unsigned_no_certificate_table":
            unsigned_files.append(rel_path)
        else:
            reasons[rel_path] = info.reason
            if info.reason in {"file_too_small", "not_pe_mz", "invalid_pe_signature"}:
                invalid_files.append(rel_path)
            else:
                unknown_files.append(rel_path)

    summary = {
        "scanned_count": len(targets),
        "signed_count": len(signed_files),
        "unsigned_count": len(unsigned_files),
        "invalid_count": len(invalid_files),
        "unknown_count": len(unknown_files),
        "signed_files": signed_files,
        "unsigned_files": unsigned_files,
        "invalid_files": invalid_files,
        "unknown_files": unknown_files,
    }
    if not targets:
        return None, summary

    rule = RULE_WIN_UNSIGNED_PE_SAC_RISK
    detail = ""
    paths, kind = unsigned_files, "unsigned"
    if unsigned_files:
        detail = (
            f"Found {len(unsigned_files)} unsigned Windows PE file(s) with an empty Certificate Table directory. "
            "Windows 11 Smart App Control may block launch (0x11C7). Allow 1 to 2 weeks to arrange code signing and test the release build."
        )
    if reasons:
        summary["inspection_reasons"] = reasons
        labels = set(reasons.values())
        if not unsigned_files and labels.isdisjoint({"invalid_certificate_table", "truncated_certificate_table", "invalid_win_certificate"}):
            rule = RULE_WIN_PE_SIGNATURE_UNKNOWN
        detail += (
            f" Signature undetermined for {len(invalid_files)} invalid input(s) and {len(unknown_files)} inconclusive PE inspection(s) "
            f"({', '.join(sorted(labels))}). Check the files before release."
        )
        paths, kind = unsigned_files + unknown_files + invalid_files, "flagged"
    if len(signed_files) == len(targets):
        detail = f"Found a WIN_CERTIFICATE record marked as PKCS#7 in all {len(signed_files)} scanned PE file(s)."
        paths, kind = signed_files, "signed"
    finding = {
        "id": rule,
        "status": "pass" if len(signed_files) == len(targets) else "warn",
        "category": "signing",
        "title": "Windows embedded signature check",
        "detail": detail.strip() + " This offline check only inspects embedded table structure. Signature validity and certificate trust are unverified.",
        "evidence": _bound_evidence_paths(paths, kind),
    }
    return finding, summary
