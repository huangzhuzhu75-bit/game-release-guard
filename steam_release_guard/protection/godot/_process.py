"""Capture secret-bearing children in memory and persist only public observations."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from time import monotonic

from .._io import Rejected


def run_private(command, cwd, env, *, operation, timeout):
    operation.check_cancel()
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    deadline = monotonic() + timeout
    with subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=hidden) as proc:
        try:
            while monotonic() < deadline:
                operation.check_cancel()
                try:
                    output, _ = proc.communicate(timeout=min(1, max(0, deadline - monotonic())))
                except subprocess.TimeoutExpired:
                    continue
                operation.check_cancel()
                return proc.returncode, output
            raise Rejected("GODOT_TIMEOUT", "The Godot build process exceeded its time limit.")
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    taskkill = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
                    try:
                        subprocess.run([taskkill, "/PID", str(proc.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=hidden, timeout=10)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                proc.kill()
                proc.wait()
