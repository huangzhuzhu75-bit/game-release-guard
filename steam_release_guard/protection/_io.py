"""Small shared boundaries for P0 files and structured errors."""
from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager

from .. import core
from ..project_backup import safe_path
from .models import FileRef, Result


class Rejected(Exception):
    def __init__(self, code, message, **context):
        super().__init__(message)
        self.code = code
        self.context = context

    def result(self, phase):
        return Result.failure(self.code, str(self), phase, **self.context)


def file_ref(path):
    path = safe_path(path)
    return FileRef(path, path.stat().st_size, core.file_digest(path))


@contextmanager
def new_file(path):
    """Publish a closed, flushed file without replacing a concurrent target."""
    path = safe_path(path)
    if path.exists():
        raise Rejected("OUTPUT_EXISTS", "Choose a new output file.")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".grg-", delete=False) as handle:
        temporary = type(path)(handle.name)
        try:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.link(temporary, path)
        finally:
            handle.close()
            temporary.unlink(missing_ok=True)
