"""Conservative lexical inventory of name and resource references in a Godot project."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from ... import core

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")
_LEX = re.compile(
    r"(?P<comment>\#[^\n]*)|(?P<string>&?\x22\x22\x22(?:\\.|(?!\x22\x22\x22).)*\x22\x22\x22|"
    r"&?'''(?:\\.|(?!''').)*'''|[&^]?\x22(?:\\.|[^\x22\\\n])*\x22|[&^]?'(?:\\.|[^'\\\n])*')|"
    r"(?P<word>[^\W\d]\w*)|(?P<space>\s+)|(?P<punct>.)",
    re.DOTALL,
)
_NAMES = {
    "call", "callv", "call_deferred", "rpc", "rpc_id", "has_method", "has_signal", "emit_signal",
    "connect", "disconnect", "is_connected", "set", "get", "set_deferred",
    "set_indexed", "get_indexed", "add_to_group", "remove_from_group", "is_in_group",
}
_NODES = {"get_node", "get_node_or_null", "has_node", "find_child", "find_children", "NodePath"}
_RESOURCES = {"load", "preload", "load_threaded_request", "load_threaded_get", "change_scene_to_file"}
_OPAQUE = {".scn", ".res"}
_OTHER_CODE = {".cs", ".csproj", ".gdextension", ".gdc", ".gdshader", ".gdshaderinc"}
_SCENES = {".tscn", ".tres"}


@dataclass(frozen=True, order=True)
class Finding:
    path: str
    line: int
    column: int
    kind: str
    detail: str
    symbols: tuple[str, ...] = ()
    value: str | None = None
    review: bool = False

    @property
    def review_id(self) -> str:
        return f"{self.path}:{self.line}:{self.column}:{self.kind}"


@dataclass(frozen=True)
class Scan:
    scripts: tuple[str, ...]
    resources: tuple[str, ...]
    findings: tuple[Finding, ...]

    @property
    def whitelist(self) -> tuple[str, ...]:
        return tuple(sorted({name for item in self.findings for name in item.symbols}))

    @property
    def pending_review(self) -> tuple[str, ...]:
        return tuple(sorted({item.review_id for item in self.findings if item.review}))


@dataclass(frozen=True)
class _Token:
    value: str
    kind: str
    line: int
    column: int


def _tokens(text):
    line = 1
    start = 0
    result = []
    for match in _LEX.finditer(text):
        value, kind = match[0], match.lastgroup
        if kind not in {"comment", "space"}:
            result.append(_Token(value, kind, line, match.start() - start + 1))
        if "\n" in value:
            line += value.count("\n")
            start = match.end() - len(value.rsplit("\n", 1)[1])
    return result


def declared_symbols(root, scripts):
    """Count distinct declared names in the scope the Text fork can rename."""
    names = set()
    for path in scripts:
        tokens = _tokens(core.local_path(root, path).read_text(encoding="utf-8-sig"))
        names.update(name.value for keyword, name in zip(tokens, tokens[1:])
                     if keyword.value in {"var", "const", "func", "signal", "class"}
                     and name.kind == "word" and IDENTIFIER.fullmatch(name.value))
    return names


def _literal(tokens):
    if len(tokens) != 1 or tokens[0].kind != "string":
        return None
    text = tokens[0].value.lstrip("&^")
    if "\\" in text or text.startswith(('"""', "'''")):
        return None
    return text[1:-1]


def _arguments(tokens, open_index):
    """Return argument tokens and the token after the matching parenthesis."""
    stack, args, start = [], [], open_index + 1
    closes = {"(": ")", "[": "]", "{": "}"}
    for index in range(start, len(tokens)):
        text = tokens[index].value
        if text in closes:
            stack.append(closes[text])
        elif text in closes.values():
            if not stack and text == ")":
                return (*args, tokens[start:index]), index + 1
            if not stack or stack.pop() != text:
                break
        elif text == "," and not stack:
            args.append(tokens[start:index])
            start = index + 1
    return (), len(tokens)


def _path_symbols(value):
    return tuple(sorted({part for part in re.split(r"[/:%]", value) if IDENTIFIER.fullmatch(part)}))


def _reference(path, token, kind, value, *, dynamic=False):
    if kind == "resource_path" and value and value.startswith("res://"):
        return Finding(path, token.line, token.column, kind, token.value, value=value)
    if kind == "node_path" and value and not value.startswith("uid://"):
        return Finding(path, token.line, token.column, kind, token.value, _path_symbols(value), value)
    if kind == "dynamic_name" and dynamic and value and IDENTIFIER.fullmatch(value):
        return Finding(path, token.line, token.column, kind, token.value, (value,), value)
    return Finding(path, token.line, token.column, kind,
                   f"{token.value}: review computed, escaped or unsupported reference", review=True)


def _script(path, text):
    tokens = _tokens(text)
    signals = {b.value for a, b in zip(tokens, tokens[1:]) if a.value == "signal" and b.kind == "word"}
    methods = {b.value for a, b in zip(tokens, tokens[1:]) if a.value == "func" and b.kind == "word"}
    for index, token in enumerate(tokens):
        name = token.value
        next_value = tokens[index + 1].value if index + 1 < len(tokens) else ""
        previous = tokens[index - 1].value if index else ""
        if name == "@" and (next_value.startswith("export") or next_value in {"rpc", "tool"}):
            target = index + 2
            if target < len(tokens) and tokens[target].value == "(":
                _, target = _arguments(tokens, target)
            if next_value in {"export_group", "export_subgroup", "export_category"}:
                continue
            while target + 1 < len(tokens) and tokens[target].value in {"static", "@"}:
                if tokens[target].value == "@":
                    break
                target += 1
            kind = "rpc_method" if next_value == "rpc" else "export_field"
            if (target + 1 < len(tokens) and tokens[target].value == ("func" if next_value == "rpc" else "var")
                    and IDENTIFIER.fullmatch(tokens[target + 1].value)):
                yield Finding(path, token.line, token.column, kind, next_value, (tokens[target + 1].value,))
            elif next_value == "tool":
                yield Finding(path, token.line, token.column, "tool_script",
                              "Script executes in the editor", review=True)
            else:
                yield Finding(path, token.line, token.column, kind, f"Review @{next_value} declaration", review=True)
        elif name in {"$", "%"} and next_value and previous not in {"%", "$"}:
            following = tokens[index + 1]
            if name == "%" and following.kind != "string" and following.column != token.column + 1:
                continue  # The modulo operator also uses this character.
            nodes = _literal([following])
            if following.kind == "word":
                nodes = following.value
                end = index + 2
                while end + 1 < len(tokens) and tokens[end].value == "/" and tokens[end + 1].kind == "word":
                    nodes += "/" + tokens[end + 1].value
                    end += 2
            yield _reference(path, token, "node_path", nodes)
        elif token.kind == "string" and name.startswith("^"):
            yield _reference(path, token, "node_path", _literal([token]))
        elif token.kind == "string" and name.lstrip("&")[1:].startswith(("res://", "uid://")):
            yield _reference(path, token, "resource_path", _literal([token]))
        elif token.kind == "string" and next_value == ":" and previous in {"{", ","}:
            key = _literal([token])
            if key and IDENTIFIER.fullmatch(key):
                yield Finding(path, token.line, token.column, "dict_key", "Dictionary literal key", (key,), key)
        elif token.kind == "punct" and name in {'"', "'"}:
            yield Finding(path, token.line, token.column, "script_syntax", "Unrecognized string spelling", review=True)
        elif next_value == "(" and previous != "func" and name in _NAMES | _NODES | _RESOURCES | {"Callable"}:
            args, _ = _arguments(tokens, index + 1)
            if name in {"connect", "disconnect", "is_connected"} and index > 1 and previous == "." and tokens[index - 2].value in signals:
                callback = "".join(t.value for t in args[0]) if args else ""
                method = callback.removeprefix("self.")
                keep = (tokens[index - 2].value, method) if method in methods else (tokens[index - 2].value,)
                yield Finding(path, token.line, token.column, "script_signal",
                              "Signal object connection" if method in methods else "Review indirect signal callback",
                              keep, review=method not in methods)
                continue
            arg = 1 if name == "Callable" else (1 if name == "rpc_id" else 0)
            value = _literal(args[arg]) if len(args) > arg else None
            kind = "node_path" if name in _NODES else "resource_path" if name in _RESOURCES else "dynamic_name"
            if name in {"set_indexed", "get_indexed"}:
                kind = "node_path"
            yield _reference(path, token, kind, value, dynamic=(kind == "dynamic_name"))


def _configuration(path, text):
    section = ""
    for number, line in enumerate(text.splitlines(), 1):
        content = line.strip()
        if not content or content.startswith((";", "#")):
            continue
        if content.startswith("["):
            section = content
            continue
        key, equal, value = content.partition("=")
        key = key.strip()
        if section == "[autoload]":
            target = _literal(_tokens(value))
            if equal and target and target.removeprefix("*").startswith("res://") and IDENTIFIER.fullmatch(key):
                yield Finding(path, number, 1, "autoload", "Autoload name and resource", (key,), target.removeprefix("*"))
            else:
                yield Finding(path, number, 1, "autoload", "Review unrecognized autoload declaration", review=True)
        elif key in {"run/main_scene", "config/icon", "boot_splash/image"} and equal:
            yield _reference(path, _Token(key, "word", number, 1), "resource_path", _literal(_tokens(value)))


def _scene(path, text):
    for number, line in enumerate(text.splitlines(), 1):
        content = line.strip()
        if not content or content.startswith((";", "#")):
            continue
        tokens = _tokens(content)
        if len(tokens) >= 2 and tokens[0].value == "[":
            header = tokens[1].value
            properties = {key.value: _literal([value]) for key, equal, value in zip(tokens, tokens[1:], tokens[2:])
                          if key.kind == "word" and equal.value == "="}
            if header == "connection":
                symbols = tuple(properties.get(key) for key in ("signal", "method"))
                valid = all(symbol and IDENTIFIER.fullmatch(symbol) for symbol in symbols)
                paths = tuple(properties.get(key) for key in ("from", "to"))
                yield Finding(path, number, 1, "scene_connection", "Serialized signal connection",
                              symbols if valid else (), review=not (valid and all(paths)))
                for node_path in paths:
                    if node_path:
                        yield Finding(path, number, 1, "scene_node_path", "Connection node path",
                                      _path_symbols(node_path), node_path)
            elif header == "ext_resource":
                yield _reference(path, _Token("ext_resource", "word", number, 1), "resource_path", properties.get("path"))
            elif header == "node":
                for key in ("name", "parent", "owner"):
                    value = properties.get(key)
                    if value:
                        yield Finding(path, number, 1, "scene_node_path", key, _path_symbols(value), value)
            elif header == "sub_resource" and properties.get("type") == "GDScript":
                yield Finding(path, number, 1, "embedded_script",
                              "Embedded script requires export and runtime review", review=True)
        else:
            for item in _script(path, content):
                yield Finding(path, number, item.column, item.kind, item.detail, item.symbols, item.value, item.review)


def scan_project(root, names, *, operation):
    findings, scripts, resources = [], [], []
    names = frozenset(names)
    for name in sorted(names):
        operation.check_cancel()
        path = PurePosixPath(name)
        if name != "project.godot" and any(part.startswith(".") for part in path.parts):
            continue
        if any((parent / ".gdignore").as_posix() in names for parent in path.parents):
            continue
        suffix = path.suffix.lower()
        if suffix in _OPAQUE | _SCENES:
            resources.append(name)
        if suffix in _OPAQUE | _OTHER_CODE:
            reason = "Binary resource needs export and runtime evidence" if suffix in _OPAQUE else "Additional code format needs review"
            findings.append(Finding(name, 1, 1, "unsupported_format", reason, review=True))
        if suffix not in _SCENES | {".gd"} and name != "project.godot":
            continue
        if suffix == ".gd":
            scripts.append(name)
        try:
            text = core.local_path(root, name).read_text(encoding="utf-8-sig")
        except UnicodeError:
            findings.append(Finding(name, 1, 1, "encoding", "Review non-UTF-8 source", review=True))
            continue
        read = _script if suffix == ".gd" else _configuration if name == "project.godot" else _scene
        findings.extend(read(name, text))
    return Scan(tuple(scripts), tuple(resources), tuple(sorted(set(findings))))
