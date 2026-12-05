"""Prepare, apply, verify or recover a local Godot P0 release."""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from .. import project_backup
from ..advanced.common import read_bounded
from ..operations import Cancelled, GuardError, Operation
from ._io import Rejected
from .godot import _signing, lease
from .godot.adapter import NativePckExport
from .godot.fork import Toolchain
from .godot.formal import GodotRelease, GodotTrust
from .godot.release import verified_release, verify_and_launch_window, verify_and_probe
from .lifecycle import P0Lifecycle
from .models import PublicSigningKey
from .planning import plan_document
from .profile import canonical_json, load_profile, profile_document


def _trust(options):
    try:
        public = read_bounded(project_backup.safe_path(options.trusted_public_key), 32)
    except (GuardError, OSError):
        raise Rejected("RELEASE_SIGNER_UNTRUSTED", "Supply the independently provisioned 32-byte public signing key.") from None
    if len(public) != 32 or not any(public):
        raise Rejected("RELEASE_SIGNER_UNTRUSTED", "The independent public signing key must contain 32 raw bytes.")
    return GodotTrust(_signing.signing_backend(options.sodium),
                      PublicSigningKey(_signing.signing_version(options.sign_key_version), public))


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "apply", "verify", "recover"):
        command = actions.add_parser(name)
        command.add_argument("--sodium", type=Path, required=True)
        command.add_argument("--sign-key-version", type=int, required=True)
        command.add_argument("--trusted-public-key", type=Path, required=True)
        if name in {"prepare", "apply"}:
            command.add_argument("project", type=Path)
            command.add_argument("--profile", type=Path, required=True)
            command.add_argument("--plugin-profile", type=Path)
            command.add_argument("--work", type=Path, required=True, help="private output root outside the project")
            command.add_argument("--build-id", required=True, help="also names the local transaction")
            command.add_argument("--editor", type=Path, required=True)
            command.add_argument("--template", type=Path, required=True)
            command.add_argument("--gdmaim-zip", type=Path, required=True)
            command.add_argument("--template-receipt", type=Path, required=True)
            command.add_argument("--asset-key-version", type=int, required=True)
            command.add_argument("--git", type=Path)
        if name == "apply":
            command.add_argument("--approve-plan", required=True)
        if name == "verify":
            command.add_argument("candidate", type=Path)
            command.add_argument("--manifest", type=Path, required=True)
            command.add_argument("--signature", type=Path, required=True)
            command.add_argument("--plan-sha256", required=True)
            command.add_argument("--manifest-sha256", required=True)
            command.add_argument("--build-id", required=True)
            command.add_argument("--probe-evidence", type=Path, help="new private evidence directory for a post-verification probe")
            command.add_argument("--launch-window-evidence", type=Path,
                                 help="new private evidence directory for a held-lock verified windowed launch")
            command.add_argument("--window-resolution", default="800x600", help="windowed resolution (e.g. 800x600)")
            command.add_argument("--window-timeout", type=float, help="optional timeout in seconds before closing the window")
        if name == "recover":
            command.add_argument("--work", type=Path, required=True)
            command.add_argument("--run-id", required=True)
    return parser


def _print(document):
    print(json.dumps(document, indent=2, ensure_ascii=True, default=str))


def _issue(issue):
    _print({"status": "REJECTED", "error": asdict(issue)})
    return 130 if issue.code == "CANCELLED" else 2


def main(argv=None, *, operation=None):
    options = _parser().parse_args(argv)
    op = operation or Operation()
    signer = asset = None
    try:
        if options.action != "apply":
            for name in (_signing.SEED_INPUT, _signing.VERSION_INPUT, lease.KEY_INPUT, lease.VERSION_INPUT):
                os.environ.pop(name, None)
        trust = _trust(options)
        if options.action == "verify":
            pins = {"plan_sha256": options.plan_sha256, "manifest_sha256": options.manifest_sha256, "build_id": options.build_id,
                    "sodium": trust.sodium, "trust": trust.trust}
            inputs = (options.candidate, options.manifest, options.signature)
            if options.probe_evidence is not None and options.launch_window_evidence is not None:
                raise Rejected("INVALID_LAUNCH_OPTIONS", "Choose either --probe-evidence or --launch-window-evidence, not both.")
            if options.probe_evidence is not None:
                gate, runtime = verify_and_probe(*inputs, evidence=options.probe_evidence, operation=op,
                                                 new_evidence=True, **pins)
                _print({**gate, "runtime": runtime})
            elif options.launch_window_evidence is not None:
                gate, runtime = verify_and_launch_window(
                    *inputs, evidence=options.launch_window_evidence, operation=op, new_evidence=True,
                    resolution=options.window_resolution, timeout=options.window_timeout, **pins)
                _print({**gate, "runtime": runtime})
            else:
                with verified_release(*inputs, operation=op, **pins) as (gate, _):
                    _print(gate)
            return 0
        if options.action == "recover":
            result = P0Lifecycle(options.work, godot=trust).recover(options.run_id)
        else:
            if options.action == "apply":
                signer = _signing.LocalReleaseSigner.consume_environment(trust.sodium, options.sign_key_version)
                asset = lease.LocalGodotKeyProvider.consume_environment(options.asset_key_version)
            else:
                signer = _signing.LocalReleaseSigner(trust.sodium, options.sign_key_version)
            godot = GodotRelease(trust.sodium, trust.public, Toolchain(options.gdmaim_zip, options.editor, options.template),
                                 NativePckExport(lease.key_version(options.asset_key_version), options.template_receipt),
                                 signer, asset)
            lifecycle = P0Lifecycle(options.work, git_executable=options.git, godot=godot)
            skill = load_profile(options.profile)
            plugin = load_profile(options.plugin_profile) if options.plugin_profile else skill
            for profile in (skill, plugin):
                if not profile.ok:
                    return _issue(profile.error)
            prepared = lifecycle.prepare(options.project, options.profile, build_id=options.build_id, operation=op,
                                         skill_effective=profile_document(skill.value), plugin_effective=profile_document(plugin.value),
                                         plugin_profile_path=options.plugin_profile)
            if not prepared.ok:
                return _issue(prepared.error)
            item = prepared.value
            if options.action == "prepare":
                document = plan_document(item.detected, item.plan, project_backup.safe_path(options.work))
                _print({"status": "PLANNED", "plan_sha256": item.plan_sha256,
                        "plan": json.loads(canonical_json(document))})
                return 0
            result = lifecycle.execute(item, run_id=options.build_id, approved_plan_sha256=options.approve_plan, operation=op)
        if not result.ok:
            return _issue(result.error)
        _print(asdict(result.value))
        if result.value.failure_code == "CANCELLED":
            return 130
        return 0 if result.value.status == "ACCEPTED" else 2
    except Rejected as error:
        return _issue(error.result(options.action).error)
    except (Cancelled, KeyboardInterrupt):
        return _issue(Rejected("CANCELLED", "The P0 operation was cancelled.").result(options.action).error)
    except (GuardError, OSError, ValueError):
        return _issue(Rejected("RUN_FAILED", "The local P0 inputs or evidence could not be read safely.").result(options.action).error)
    finally:
        for provider in (signer, asset):
            if provider is not None:
                provider.close()


if __name__ == "__main__":
    raise SystemExit(main())
