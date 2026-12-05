"""Read-only P0 hard gate for the project work tree, Git HEAD and index."""
from __future__ import annotations

import base64
import binascii
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .. import core, project_backup
from ..advanced import security
from ..operations import Cancelled, GuardError, Operation
from ._io import Rejected
from .models import Result

MAX_TEXT = 2 * 1024**2
_TEXT = security.TEXT | {
    ".py", ".gd", ".gml", ".csproj", ".uproject", ".uplugin", ".xml", ".toml", ".cfg",
    ".conf", ".properties", ".sh", ".ps1", ".bat", ".cmd", ".pem", ".key", ".txt", ".md", ".rst",
}
_PRIVATE = next(pattern for code, pattern, *_ in security.RULES if code == "PRIVATE_KEY_MATERIAL")
_OTHER_PRIVATE = re.compile(r"-----BEGIN (?:ENCRYPTED PRIVATE KEY|DSA PRIVATE KEY|PGP PRIVATE KEY BLOCK)-----")
_TOKEN = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk_live_[A-Za-z0-9]{16,}|AKIA[A-Z0-9]{16})\b")
_ASSIGNMENT = re.compile(
    r'''(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|private[_-]?key|master[_-]?key|'''
    r'''encryption[_-]?key|signing[_-]?key|(?:signing|rsa)(?:privateexponent|publicexponent|modulus)|password)\b'''
    r'''["']?\s*[:=]\s*(?:"([^"\r\n]+)"|'([^'\r\n]+)'|([A-Za-z0-9+/=@._-]{16,})(?![\w(]))'''
)
_PLACEHOLDER = re.compile(r"(?i)(?:example|placeholder|your[_-]|replace[_-]|changeme|dummy|redacted|test[_-]only)")
_CARRIERS = {".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".snk"}
_PRIVATE_NAMES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json", "secrets.json"}
_UE_PLATFORM = re.compile(r"config/([a-z0-9_-]+)/\1crypto\.ini", re.IGNORECASE)
_UE_RSA = {"signingprivateexponent", "signingpublicexponent", "signingmodulus"}
_SECONDARY_KEY = re.compile(r'(?i)^\+?SecondaryEncryptionKeys\s*=\s*\(.*?\bKey\s*=\s*"?([A-Za-z0-9+/]{43}=)')
_OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_JOB_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class SecretScan:
    work_tree_files: int
    head_files: int
    index_files: int
    git_checked: bool


def _relative(value):
    name = project_backup.relative_name(value)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise GuardError("Invalid diagnostic path.")
    # A Git filename is untrusted too. A recognizable credential must stay private.
    if _TOKEN.search(name):
        raise GuardError("Sensitive diagnostic path.")
    return name


def _kind(name, scope):
    leaf = PurePosixPath(name).name.casefold()
    suffix = PurePosixPath(leaf).suffix
    dotenv = leaf == ".env" or leaf.startswith(".env.")
    template = leaf.endswith((".example", ".sample", ".template"))
    if scope != "work tree" and (suffix in _CARRIERS or leaf in _PRIVATE_NAMES or (dotenv and not template)):
        return "carrier"
    return "text" if suffix in _TEXT or dotenv or leaf in _PRIVATE_NAMES else None


def _native_ue_config(project, name):
    return project.engine == "unreal" and (name.casefold() == "config/defaultcrypto.ini" or _UE_PLATFORM.fullmatch(name))


def _native_ue_value(section, name, value):
    if section != core.CRYPTO.casefold():
        return False
    if name != "encryptionkey" and name not in _UE_RSA:
        return False
    try:
        decoded = base64.b64decode(value, validate=True)
        return bool(any(decoded) and (name in _UE_RSA or len(decoded) == 32))
    except (ValueError, binascii.Error):
        return False


def _find(project, name, data, scope):
    text, _ = core.decode_config(data)
    native = _native_ue_config(project, name)
    section = ""
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if native and stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].casefold()
        if _PRIVATE.search(line) or _OTHER_PRIVATE.search(line):
            _found("PRIVATE_KEY_MATERIAL", name, scope, number)
        if _TOKEN.search(line):
            _found("CREDENTIAL_TOKEN", name, scope, number)
        if secondary := _SECONDARY_KEY.match(stripped):
            if not (native and _native_ue_value(section, "encryptionkey", secondary[1])):
                _found("HARDCODED_SECRET", name, scope, number)
        assignment = _ASSIGNMENT.search(line)
        if assignment:
            value = next(part for part in assignment.groups() if part is not None)
            if len(value) < 16 or _PLACEHOLDER.match(value) or value.startswith(("${", "$(", "env:")):
                continue
            key = re.split(r"[:=]", assignment.group(), maxsplit=1)[0].strip("\"' \t").casefold()
            if native and _native_ue_value(section, key, value):
                continue
            _found("HARDCODED_SECRET", name, scope, number)


def _found(rule, name, scope, line=None):
    raise Rejected("SECRET_FOUND", f"Secret gate matched {rule} in {scope}.",
                   path=name, line=line, field="/rules/" + rule)


def _incomplete(scope, name=None):
    raise Rejected("SECRET_SCAN_INCOMPLETE", f"Secret gate could not verify the {scope} scope.", path=name)


def _tree(project, operation, files):
    count = 0
    for name in files:
        operation.check_cancel()
        if any(part.casefold() == ".git" for part in PurePosixPath(name).parts):
            continue
        if _kind(name, "work tree") is None:
            continue
        name = _relative(name)
        try:
            with core.local_path(project.root, name).open("rb") as handle:
                data = handle.read(MAX_TEXT + 1)
            if len(data) > MAX_TEXT:
                _incomplete("work tree", name)
            _find(project, name, data, "work tree")
        except (OSError, UnicodeError):
            _incomplete("work tree", name)
        count += 1
    return count


def _git_path(path):
    spelling = str(path)
    if spelling.startswith("\\\\?\\UNC\\"):
        return "\\\\" + spelling[8:]
    return spelling[4:] if spelling.startswith("\\\\?\\") else spelling


class _Git:
    def __init__(self, root, executable):
        git = executable if executable is not None else shutil.which("git")
        if git is None:
            _incomplete("Git")
        self.command = [_git_path(project_backup.safe_path(git)), "--no-pager", "--literal-pathspecs",
                        "-C", _git_path(root)]
        self.env = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
                        GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")

    def run(self, *args, allowed=(0,)):
        process = subprocess.run([*self.command, *args], env=self.env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
                                 creationflags=_JOB_FLAGS)
        if process.returncode not in allowed:
            _incomplete("Git")
        return process.returncode, process.stdout

    def head(self):
        status, head = self.run("rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1))
        if status == 0 and _OID.fullmatch(head.strip()):
            return head.strip().decode("ascii")
        if status != 1:
            _incomplete("Git HEAD")
        _, reference = self.run("symbolic-ref", "-q", "HEAD")
        branch = reference.strip().decode("utf-8")
        if not branch.startswith("refs/heads/") or self.run("show-ref", "--verify", "--quiet", branch,
                                                           allowed=(0, 1))[0] != 1:
            _incomplete("Git HEAD")
        return None

    def blobs(self, project, entries, scope, operation):
        if not entries:
            return 0
        child = subprocess.Popen([*self.command, "cat-file", "--batch"], env=self.env,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 creationflags=_JOB_FLAGS)
        try:
            for oid, name in entries:
                operation.check_cancel()
                child.stdin.write(oid + b"\n")
                child.stdin.flush()
                header = child.stdout.readline(160).split()
                if len(header) != 3 or header[:2] != [oid, b"blob"] or not header[2].isdigit():
                    _incomplete(scope, name)
                size = int(header[2])
                if size > MAX_TEXT:
                    _incomplete(scope, name)
                data = child.stdout.read(size)
                if len(data) != size or child.stdout.read(1) != b"\n":
                    _incomplete(scope, name)
                try:
                    _find(project, name, data, scope)
                except UnicodeError:
                    _incomplete(scope, name)
        finally:
            child.stdin.close()
            child.stdout.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        if child.returncode:
            _incomplete(scope)
        return len(entries)


def _records(raw, scope, prefix=b""):
    entries = []
    for item in raw.split(b"\x00"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, second, third = meta.split()
        if prefix:
            if not name.startswith(prefix):
                _incomplete(scope)
            name = name[len(prefix):]
        name = _relative(name.decode("utf-8"))
        classification = _kind(name, scope)
        if classification == "carrier":
            _found("TRACKED_KEY_CARRIER", name, scope)
        if mode == b"160000":
            continue  # Gitlinks identify another repository, not a blob in this one.
        oid = third if scope == "Git HEAD" else second
        if mode not in {b"100644", b"100755", b"120000"} or not _OID.fullmatch(oid):
            _incomplete(scope, name)
        if classification == "text" or mode == b"120000":
            entries.append((oid, name))
    return entries


def scan(project, *, operation=None, git_executable=None, include_git=True) -> Result[SecretScan]:
    """Report only scope, relative location and a fixed rule ID on rejection."""
    op = operation or Operation()
    try:
        root = project_backup.safe_path(project.root)
        files, _ = project_backup.inventory(root, op)
        work_tree = _tree(project, op, files)
        if not include_git or not any(os.path.lexists(parent / ".git") for parent in (root, *root.parents)):
            return Result.success(SecretScan(work_tree, 0, 0, False))
        git = _Git(root, git_executable)
        if git.run("rev-parse", "--is-inside-work-tree")[1].strip() != b"true":
            _incomplete("Git")
        _, prefix = git.run("rev-parse", "--show-prefix")
        prefix = prefix.removesuffix(b"\n").removesuffix(b"\r")
        head = git.head()
        head_list = git.run("ls-tree", "-r", "-z", "--full-tree", head, "--",
                            (prefix.decode("utf-8") or "."))[1] if head else b""
        index_list = git.run("ls-files", "--stage", "-z", "--", ".")[1]
        count_head = git.blobs(project, _records(head_list, "Git HEAD", prefix), "Git HEAD", op)
        count_index = git.blobs(project, _records(index_list, "Git index"), "Git index", op)
        return Result.success(SecretScan(work_tree, count_head, count_index, True))
    except Rejected as error:
        return error.result("audit")
    except Cancelled:
        return Result.failure("CANCELLED", "Secret scanning cancelled.", "audit")
    except (GuardError, OSError, UnicodeError, ValueError, subprocess.SubprocessError):
        return Result.failure("SECRET_SCAN_INCOMPLETE", "Secret gate could not verify its local file or Git scope.", "audit")
