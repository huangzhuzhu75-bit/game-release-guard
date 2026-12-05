"""Lightweight shared runtime types and constants for fast verified launch imports."""
from __future__ import annotations

from dataclasses import dataclass

from ... import core
from ..models import EvidenceRef

M3_VERSION = "0.3.0-m3"
TARGET = "windows-x86_64"
ENGINE = "4.6.3"
SUPPORTED_ENGINES = ("4.6.3", "4.7.2")
RELEASE_DOMAIN = b"GRGRelease-v1\0"


def host_path(path):
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    return value.removeprefix("\\\\?\\")


@dataclass(frozen=True)
class Probe:
    arguments: tuple[str, ...]
    required_output: tuple[str, ...]

    def __post_init__(self):
        for sequence in (self.arguments, self.required_output):
            if not isinstance(sequence, tuple) or any(
                    not isinstance(value, str) or not value or len(value) > 4096
                    or any(char in value for char in "\0\r\n") for value in sequence):
                raise ValueError("Probe requires single-line strings.")
        if not self.required_output or len(set(self.required_output)) != len(self.required_output):
            raise ValueError("Probe requires distinct, ordered output checks.")


def evidence_file(path):
    return EvidenceRef(path.name, core.file_digest(path))
