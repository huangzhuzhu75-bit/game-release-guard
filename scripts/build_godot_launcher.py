"""Deterministically build the Win64 native verified Godot M3 launcher from C source."""
from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "steam_release_guard/protection/godot/native"
SOURCE = NATIVE / "grg_godot_launcher.c"
OUTPUT = NATIVE / "grg_godot_launcher_win64.exe"
DEFAULT_CLANG = Path("D:/grg-ag-animal47-20261205/tpl-472-3d/llvm-mingw-20261202-ucrt-x86_64/bin/clang.exe")


def build(compiler: Path, output: Path) -> str:
    argv = [
        str(compiler),
        "-O3",
        "-municode",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wl,--no-insert-timestamp",
        "-Wl,--nxcompat",
        "-Wl,--dynamicbase",
        "-Wl,--high-entropy-va",
        "-s",
        str(SOURCE),
        "-luser32",
        "-o",
        str(output),
    ]
    subprocess.run(argv, check=True)
    return hashlib.sha256(output.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clang", type=Path, default=DEFAULT_CLANG)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    digest = build(args.clang, args.output)
    print(f"Built {args.output} ({args.output.stat().st_size} bytes) sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
