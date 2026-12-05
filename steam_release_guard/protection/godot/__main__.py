"""Preview and build a local Godot obfuscation or native PCK trial."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ...advanced.common import read_bounded
from ...operations import GuardError, safe_error
from .._io import Rejected
from .adapter import GodotM1Adapter, NativePckExport
from .export import Probe
from .fork import Toolchain
from .lease import LocalGodotKeyProvider, key_version


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "build"))
    parser.add_argument("project", type=Path)
    parser.add_argument("--work", type=Path, required=True, help="new private directory outside the project")
    parser.add_argument("--editor", type=Path, required=True, help="pinned Windows x64 GUI editor with console sibling")
    parser.add_argument("--template", type=Path, required=True, help="official or receipt-bound Windows x64 release template")
    parser.add_argument("--gdmaim-zip", type=Path, required=True)
    parser.add_argument("--probe-spec", type=Path, required=True, help="JSON arguments and ordered output of the project's probe")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--build-id", required=True)
    parser.add_argument("--seed", type=int, default=61204)
    parser.add_argument("--preserve", action="append", default=[])
    parser.add_argument("--reviewed", action="append", default=[])
    parser.add_argument("--git", type=Path)
    parser.add_argument("--approve-plan")
    parser.add_argument("--key-version", type=int, help="explicit version for the native Godot AES-256 trial")
    parser.add_argument("--template-receipt", type=Path, help="private receipt from the keyed template build")
    parser.add_argument("--pck-directory-open", action="store_true", help="encrypt files with a plaintext diagnostic index")
    parser.add_argument("--exclude-assets", default="", help="comma-separated asset globs excluded from PCK encryption (e.g. *.png,*.jpg)")
    args = parser.parse_args(argv)
    if args.action == "build" and args.approve_plan is None:
        parser.error("build requires --approve-plan with the SHA-256 from plan")
    if (args.key_version is None) != (args.template_receipt is None) or (
            (args.pck_directory_open or args.exclude_assets) and args.key_version is None):
        parser.error("native PCK scope requires both --key-version and --template-receipt")
    provider = None
    try:
        native = None
        if args.key_version is not None:
            native = NativePckExport(key_version(args.key_version), args.template_receipt,
                                     not args.pck_directory_open, args.exclude_assets)
            if args.action == "build":
                provider = LocalGodotKeyProvider.consume_environment(args.key_version)
        spec = json.loads(read_bounded(args.probe_spec, 64 * 1024))
        if (not isinstance(spec, dict) or set(spec) != {"arguments", "required_output"}
                or any(not isinstance(value, list) for value in spec.values())):
            raise Rejected("INVALID_PROBE", "Probe specification requires arguments and required_output arrays.")
        probe = Probe(tuple(spec["arguments"]), tuple(spec["required_output"]))
        adapter = GodotM1Adapter(Toolchain(args.gdmaim_zip, args.editor, args.template), args.work, probe,
                                 seed=args.seed, preserve=args.preserve, reviewed=args.reviewed, git_executable=args.git,
                                 native=native, key_provider=provider)
        if args.action == "plan":
            _, plan, digest = adapter.preview(args.project, args.project_id, args.build_id)
            result = {"status": "PLANNED", "plan_sha256": digest, "plan": asdict(plan)}
        else:
            result = adapter.execute(args.project, args.project_id, args.build_id, args.approve_plan)
    except Rejected as error:
        print(json.dumps({"status": "FAILED", "error": asdict(error.result(args.action).error)}, indent=2))
        if native and error.code == "CANCELLED":
            return 130
        return 2
    except KeyboardInterrupt:
        return 130
    except (GuardError, OSError, ValueError) as error:
        print(json.dumps({"status": "FAILED", "message": safe_error(error)}, indent=2))
        return 1
    finally:
        if provider is not None:
            provider.close()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
