"""GuardProfile v1 schema, safe YAML subset and two-line effective settings."""
from __future__ import annotations

import json
import re
from dataclasses import fields, is_dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from ..advanced.common import read_bounded
from ..core import digest
from ..operations import GuardError
from ..project_backup import relative_name
from ._io import Rejected
from .models import (
    AssetRule, AssetsPolicy, BuildPolicy, Exclusion, GuardProfile, KeysPolicy,
    ObfuscatePolicy, PackPolicy, Result, VerifyPolicy,
)

PYYAML_VERSION = "6.0.3"
PROFILE_BYTES = 1024 * 1024
PROFILE_DEPTH = 16
MAX_JSON_INT = 2**53 - 1
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")
SLUG = re.compile(r"[a-z][a-z0-9-]{0,63}")
ENGINE_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){2,3}(?:[A-Za-z][A-Za-z0-9.+-]*)?")
ENGINES = {"noop", "unity", "unreal", "godot", "cocos-creator", "gamemaker"}
SCHEMA_PATH = Path(__file__).with_name("guard-profile-v1.schema.json")
_PRIVATE_FIELDS = re.compile(
    r"(?i)(?:master[-_]?key|private[-_]?key|secret[-_]?key|(?:api|asset|build|project|signing|encryption)[-_]?key|"
    r"password|passphrase|token|credential|client[-_]?secret|secret|aes[-_]?key|key[-_]?material|key[-_]?bytes)\Z"
)


def _pointer(parent, name):
    return parent + "/" + str(name).replace("~", "~0").replace("/", "~1")


def _invalid(path="", message="Value does not satisfy GuardProfile v1."):
    raise Rejected("PROFILE_INVALID", message, field=path)


def bounded_json_depth(text, maximum, *, compact=False):
    """Bound nesting before the JSON decoder can recurse into the input."""
    quoted = escaped = False
    depth = 0
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
            if depth > maximum:
                raise ValueError("JSON depth")
        elif ch in "]}":
            depth -= 1
        elif compact and ch in " \t\r\n":
            raise ValueError("JSON whitespace")


def _reject_numeric(_):
    raise ValueError("Expected a JSON integer")


def _pairs(items):
    obj = {}
    for key, value in items:
        if key in obj or key == "<<":
            raise ValueError("Duplicate or merge key")
        obj[key] = value
    return obj


def profile_document(profile: GuardProfile):
    return _plain(profile)


def _plain(value, depth=0):
    if type(value) in (str, int, bool, type(None)):
        return value
    if depth >= PROFILE_DEPTH:
        raise ValueError("JSON depth")
    if isinstance(value, AssetRule):
        return {"pattern": value.pattern, "class": value.classification, "type": value.type}
    if isinstance(value, AssetsPolicy):
        result = {"mode": value.mode, "rules": _plain(value.rules, depth + 1)}
        if value.grgpack is not None:
            result["grgpack"] = _plain(value.grgpack, depth + 1)
        return result
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name), depth + 1) for f in fields(value)}
    if isinstance(value, Mapping):
        return {k: _plain(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v, depth + 1) for v in value]
    raise ValueError("Expected a JSON value")


def _canonical_order(value):
    if isinstance(value, dict):
        return {key: _canonical_order(value[key]) for key in sorted(value, key=lambda k: k.encode("utf-16be"))}
    if isinstance(value, list):
        return [_canonical_order(item) for item in value]
    if type(value) is int and abs(value) > MAX_JSON_INT:
        raise ValueError("Integer outside the interoperable JSON range")
    return value


def canonical_json(value):
    """RFC 8785 for the P0 integer-only subset. UTF-16 sorts object names."""
    return json.dumps(_canonical_order(_plain(value)), ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


def _same(left, right):
    return canonical_json(left) == canonical_json(right)


_SCHEMA_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
_SCHEMA_WORDS = {
    "$schema", "title", "$defs", "$ref", "type", "const", "enum", "allOf", "anyOf", "oneOf", "if", "then", "else",
    "not", "properties", "propertyNames", "required", "additionalProperties", "maxProperties", "items", "contains",
    "minItems", "maxItems", "uniqueItems", "pattern", "minLength", "maxLength", "minimum", "maximum", "multipleOf",
}


def _matches(value, rule, definitions, path):
    try:
        _validate(value, rule, definitions, path)
    except Rejected:
        return False
    return True


def _validate(value, rule, definitions, path=""):
    """Evaluate the keywords used by the v1 schema, with sanitized locations."""
    if rule.keys() - _SCHEMA_WORDS:
        raise ValueError("Unsupported schema keyword")
    if "$ref" in rule:
        prefix, name = rule["$ref"].rsplit("/", 1)
        if prefix != "#/$defs":
            raise ValueError("Unsupported schema reference")
        _validate(value, definitions[name], definitions, path)
    if "type" in rule and type(value) is not _SCHEMA_TYPES[rule["type"]]:
        _invalid(path)
    if ("const" in rule and not _same(value, rule["const"])) or (
        "enum" in rule and not any(_same(value, x) for x in rule["enum"])
    ):
        _invalid(path)
    if type(value) is dict:
        properties = rule.get("properties", {})
        for name in rule.get("required", ()):
            if name not in value:
                _invalid(_pointer(path, name), "Required field is missing.")
        if len(value) > rule.get("maxProperties", len(value)):
            _invalid(path)
        for name, item in value.items():
            # Unknown input keys can themselves contain secrets. Echo only schema names or known forbidden names.
            child = _pointer(path, name) if name in properties or (path == "/keys" and name == "master_key") else path
            if "propertyNames" in rule:
                _validate(name, rule["propertyNames"], definitions, path)
            if name in properties:
                _validate(item, properties[name], definitions, child)
            elif rule.get("additionalProperties") is False:
                _invalid(child, "Unknown field is forbidden.")
            elif isinstance(rule.get("additionalProperties"), dict):
                if _PRIVATE_FIELDS.fullmatch(name):
                    _invalid(path, "Build options may contain references only.")
                _validate(item, rule["additionalProperties"], definitions, path)
    elif type(value) is list:
        if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", len(value)):
            _invalid(path)
        if rule.get("uniqueItems") and len({canonical_json(item) for item in value}) != len(value):
            _invalid(path, "Duplicate item is forbidden.")
        if "items" in rule:
            for index, item in enumerate(value):
                _validate(item, rule["items"], definitions, _pointer(path, index))
        if "contains" in rule and not any(_matches(item, rule["contains"], definitions, path) for item in value):
            _invalid(path)
    elif type(value) is str:
        if not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", len(value)):
            _invalid(path)
        if "pattern" in rule and re.fullmatch(rule["pattern"], value) is None:
            _invalid(path)
        value.encode("utf-8")
    elif type(value) is int:
        if not rule.get("minimum", value) <= value <= rule.get("maximum", value) or value % rule.get("multipleOf", 1):
            _invalid(path)
    for subrule in rule.get("allOf", ()):
        _validate(value, subrule, definitions, path)
    for mode in ("anyOf", "oneOf"):
        if mode in rule:
            count = sum(_matches(value, subrule, definitions, path) for subrule in rule[mode])
            if count == 0 or (mode == "oneOf" and count != 1):
                _invalid(path)
    if "not" in rule and _matches(value, rule["not"], definitions, path):
        _invalid(path)
    if "if" in rule:
        branch = "then" if _matches(value, rule["if"], definitions, path) else "else"
        _validate(value, rule.get(branch, {}), definitions, path)


def pack_policy_valid(policy):
    return (type(policy.format) is int and policy.format == 1 and policy.compression in {"zstd", "lz4"}
            and all(type(n) is int and 65536 <= n <= 8388608 and n % 65536 == 0
                    for n in (policy.small_file_max_bytes, policy.chunk_bytes)))


def resource_pattern(value):
    relative_name(value)
    return not any(ch in value for ch in "[]\x00\n\r") and any(ch != "*" for ch in value)


def validate_profile(data, *, capabilities=None) -> Result[GuardProfile]:
    try:
        data = _plain(data)
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        _validate(data, schema, schema["$defs"])
        canonical_json(data)  # Reject invalid Unicode and any out-of-range value before building the model.
        if data["engine"] not in ENGINES:
            raise Rejected("ADAPTER_UNAVAILABLE", "Engine has no registered adapter.", field="/engine")
        if not ENGINE_VERSION.fullmatch(data["engine_version"]):
            _invalid("/engine_version", "Use an exact engine version, not an alias or association GUID.")
        for index, rule in enumerate(data["assets"]["rules"]):
            try:
                valid = resource_pattern(rule["pattern"])
            except GuardError:
                valid = False
            if not valid:
                _invalid(f"/assets/rules/{index}/pattern", "Use a bounded project-relative resource pattern.")
        if capabilities is not None:
            _check_capabilities(data, capabilities)
        obf, assets, build, verify = (data[k] for k in ("obfuscate", "assets", "build", "verify"))
        return Result.success(GuardProfile(
            data["schema"], data["project_id"], data["engine"], data["engine_version"], data["strength"],
            ObfuscatePolicy(obf["enabled"], obf["seed"], obf["scope_pct"], tuple(obf["include"]),
                            tuple(Exclusion(**x) for x in obf["exclude"]), obf["baseline_mapping_ref"]),
            AssetsPolicy(assets["mode"], tuple(AssetRule(x["pattern"], x["class"], x["type"]) for x in assets["rules"]),
                         PackPolicy(**assets["grgpack"]) if "grgpack" in assets else None),
            KeysPolicy(**data["keys"]), BuildPolicy(build["target"], build["adapter_version"], _freeze(build["options"])),
            VerifyPolicy(verify["max_build_size_growth_pct"], verify["max_cold_start_growth_pct"],
                         tuple(verify["required_runtime_checks"])),
        ))
    except Rejected as exc:
        return exc.result("configuration")
    except (TypeError, ValueError, OSError, KeyError, AttributeError):
        return Result.failure("PROFILE_INVALID", "Invalid GuardProfile document or schema.", "configuration")


def _check_capabilities(data, capabilities):
    build = data["build"]
    for supported, pointer in (
        (data["engine"] == capabilities.engine, "/engine"),
        (build["adapter_version"] == capabilities.adapter_version, "/build/adapter_version"),
        (data["engine_version"] in capabilities.targets, "/engine_version"),
        (build["target"] in capabilities.targets.get(data["engine_version"], ()), "/build/target"),
        (data["strength"] in capabilities.strengths, "/strength"),
        (data["assets"]["mode"] in capabilities.asset_modes, "/assets/mode"),
    ):
        if not supported:
            raise Rejected("ADAPTER_UNAVAILABLE", "The selected adapter has no matching capability.", field=pointer)
    rule = capabilities.options_schema
    if rule.get("type") != "object" or rule.get("additionalProperties") is not False:
        raise Rejected("ADAPTER_UNAVAILABLE", "The adapter must declare a closed build-options schema.", field="/build/options")
    _validate(build["options"], rule, rule.get("$defs", {}), "/build/options")


def load_profile(path, *, capabilities=None) -> Result[GuardProfile]:
    try:
        text = read_bounded(path, PROFILE_BYTES).decode("utf-8")
        bounded_json_depth(text, PROFILE_DEPTH)
        # Exercise the strict JSON grammar first. PyYAML resolves YAML 1.1 plain
        # scalars differently, so JSON defines scalar semantics, including escapes.
        data = json.loads(text, object_pairs_hook=_pairs, parse_float=_reject_numeric, parse_constant=_reject_numeric)
    except (GuardError, TypeError, ValueError, RecursionError):
        return Result.failure("PROFILE_INVALID", "Expected one bounded UTF-8 YAML document in the JSON subset.", "configuration")
    try:
        import yaml
        if yaml.__version__ != PYYAML_VERSION:
            raise ImportError
    except (ImportError, AttributeError, OSError):
        return Result.failure("NOT_VERIFIED", f"GuardProfile requires local PyYAML {PYYAML_VERSION}.", "configuration")
    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if getattr(event, "anchor", None) or getattr(event, "tag", None):
                _invalid(message="YAML anchors, aliases and tags are forbidden.")
    except Rejected as exc:
        return exc.result("configuration")
    except (yaml.YAMLError, UnicodeError, RecursionError):
        return Result.failure("PROFILE_INVALID", "Invalid YAML document in the JSON subset.", "configuration")
    return validate_profile(data, capabilities=capabilities)


def _at(document, pointer):
    if not pointer.startswith("/"):
        raise KeyError
    for part in pointer[1:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                raise KeyError
            document = document[int(key)]
        else:
            document = document[key]
    return document


def _difference(left, right, path=""):
    if type(left) is not type(right):
        return path, "type"
    if isinstance(left, dict):
        for key in sorted(left.keys() | right.keys(), key=lambda k: k.encode("utf-16be")):
            child = _pointer(path, key)
            if key not in left or key not in right:
                return child, "missing"
            if (change := _difference(left[key], right[key], child)) is not None:
                return change
    elif isinstance(left, list):
        for index, (a, b) in enumerate(zip(left, right)):
            if (change := _difference(a, b, _pointer(path, index))) is not None:
                return change
        if len(left) != len(right):
            return _pointer(path, min(len(left), len(right))), "missing"
    elif left != right:
        return path, "value"
    return None


def compare_effective(request) -> Result[str]:
    """Return the shared effective fingerprint or the first JSON Pointer difference."""
    cap, preset = request.capabilities, request.safe_preset
    for profile in (request.profile, request.plugin_profile):
        result = validate_profile(profile, capabilities=cap)
        if not result.ok:
            return result
    if preset.adapter_version != cap.adapter_version or not preset.fields:
        return Result.failure("PROFILE_MISMATCH", "Safe preset adapter or fields are missing.", "configuration",
                              field="/build/adapter_version")
    source = profile_document(request.profile)
    for pointer, preset_value in preset.fields.items():
        try:
            allowed = cap.safe_values[pointer]
            value = _at(source, pointer)
            valid = any(_same(preset_value, candidate) for candidate in allowed) and _same(preset_value, value)
        except (IndexError, KeyError, ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            return Result.failure("PROFILE_MISMATCH", "Safe preset field is outside the active plugin domain.",
                                  "configuration", field=pointer if pointer in cap.safe_values else None)
    if request.skill_effective is None or request.plugin_effective is None:
        return Result.failure("NOT_VERIFIED", "Both lines must provide effective settings.", "configuration")
    documents = []
    for effective in (request.skill_effective, request.plugin_effective):
        result = validate_profile(effective, capabilities=cap)
        if not result.ok:
            return result
        documents.append(profile_document(result.value))
    plugin_source = profile_document(request.plugin_profile)
    for left, right in ((documents[0], documents[1]), (source, documents[0]), (plugin_source, documents[1])):
        if (difference := _difference(left, right)) is not None:
            pointer, category = difference
            return Result.failure("PROFILE_MISMATCH", f"Effective settings differ ({category}).", "configuration", field=pointer)
    return Result.success(digest(canonical_json(documents[0])))
