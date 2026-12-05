"""Apply the split key loader to a digest-pinned Godot source tree (4.6.3 or 4.7.2)."""
from __future__ import annotations

from secrets import token_bytes

from ... import core
from .._io import Rejected
from ..profile import canonical_json

_STOCK_GENERATOR = '''# Generate AES256 script encryption key
encryption_key = os.environ.get("SCRIPT_AES256_ENCRYPTION_KEY")
if encryption_key:
    print(
        "\\n*** IMPORTANT: Compiling Godot with custom `SCRIPT_AES256_ENCRYPTION_KEY` set as environment variable."
        "\\n*** Make sure to use templates compiled with this key when exporting a project with encryption.\\n"
    )
gen_encrypt = env.CommandNoCache(
    "script_encryption_key.gen.cpp",
    env.Value(encryption_key),
    env.Run(core_builders.encryption_key_builder),
)
env.add_source_files(env.core_sources, gen_encrypt)'''
_STOCK_LOAD = '''\t\tfor (int i = 0; i < key.size(); i++) {
\t\t\tkey.write[i] = script_encryption_key[i];
\t\t}'''
_STOCK_LOAD_472 = "\t\t\tmemcpy(key.ptrw(), script_encryption_key, 32);"
_PATCHES = (
    ("core/SCsub", "941d624251ac8d02f26e41b392647b39dcc7334d8dd3d22d39c57f588976852e", _STOCK_GENERATOR,
     '''# Load the PCK key on demand from private build-generated C++ fragments.
env.add_source_files(env.core_sources, "grg_pck_mask.cpp")
env.add_source_files(env.core_sources, "grg_pck_material.cpp")''', 1),
    ("core/object/script_language.h", "2f6b8914fc460647e71913ce1e3c701a3b8ce02d098c94305675291e50e69bf2",
     "extern uint8_t script_encryption_key[32];", "void load_script_encryption_key(uint8_t *p_out);", 1),
    ("core/io/file_access_pack.cpp",
     "bd950795fee2c0aa144c165d0e8931aa44d8cc81a45b4eb3ec43e0ba06edcbd1",
     _STOCK_LOAD, "\t\tload_script_encryption_key(key.ptrw());", 2),
)
_PATCHES_472 = (
    ("core/SCsub", "941d624251ac8d02f26e41b392647b39dcc7334d8dd3d22d39c57f588976852e", _STOCK_GENERATOR,
     '''# Load the PCK key on demand from private build-generated C++ fragments.
env.add_source_files(env.core_sources, "grg_pck_mask.cpp")
env.add_source_files(env.core_sources, "grg_pck_material.cpp")''', 1),
    ("core/object/script_language.h", "675c5ff6e55beaf7bf9434ae9c86c1a57740f41f5c8bd011ecc1439d6f2f4693",
     "extern uint8_t script_encryption_key[32];", "void load_script_encryption_key(uint8_t *p_out);", 1),
    ("core/io/file_access_pack.cpp",
     "a181af89f4131480b0db009ea840e002f54a6f41b0b64102346c7ccbccff0e6b",
     _STOCK_LOAD_472, "\t\t\tload_script_encryption_key(key.ptrw());", 2),
)
_PATCHES_BY_ENGINE = {
    "4.6.3": _PATCHES,
    "4.7.2": _PATCHES_472,
}
_MASK_SOURCE = '''#include <cstdint>

namespace {{
const volatile uint8_t pck_mask_even[16] = {{ {even} }};
const volatile uint8_t pck_mask_odd[16] = {{ {odd} }};
}}

uint8_t grg_pck_mask(unsigned int p_index) {{
    return (p_index & 1U) ? pck_mask_odd[p_index / 2] : pck_mask_even[p_index / 2];
}}
'''
_LOADER_SOURCE = '''#include "core/object/script_language.h"

uint8_t grg_pck_mask(unsigned int p_index);

namespace {{
const volatile uint8_t pck_share_even[16] = {{ {even} }};
const volatile uint8_t pck_share_odd[16] = {{ {odd} }};
}}

void load_script_encryption_key(uint8_t *p_out) {{
    for (unsigned int i = 0; i < 16; i++) {{
        p_out[2 * i] = pck_share_even[i] ^ grg_pck_mask(2 * i);
        p_out[2 * i + 1] = pck_share_odd[i] ^ grg_pck_mask(2 * i + 1);
    }}
}}
'''
SOURCE_PATCH_SHA256 = core.digest(canonical_json((_PATCHES, _MASK_SOURCE, _LOADER_SOURCE)))
SOURCE_PATCH_SHA256_BY_ENGINE = {
    "4.6.3": SOURCE_PATCH_SHA256,
    "4.7.2": core.digest(canonical_json((_PATCHES_472, _MASK_SOURCE, _LOADER_SOURCE))),
}


def source_patch_sha256(engine="4.6.3"):
    if engine not in SOURCE_PATCH_SHA256_BY_ENGINE:
        raise Rejected("UNSUPPORTED_PROJECT", f"Unsupported Godot template source engine: {engine}")
    return SOURCE_PATCH_SHA256_BY_ENGINE[engine]


def prepare_split_source(root, material, *, operation, engine="4.6.3"):
    if engine not in _PATCHES_BY_ENGINE:
        raise Rejected("UNSUPPORTED_PROJECT", f"Unsupported Godot template source engine: {engine}")
    updates = []
    for relative, expected, before, after, count in _PATCHES_BY_ENGINE[engine]:
        operation.check_cancel()
        path = core.local_path(root, relative)
        data = path.read_bytes()
        if core.digest(data) != expected or data.count(before.encode()) != count:
            raise Rejected("DEPENDENCY_MISMATCH", f"The Godot {engine} source patch does not match its input.", path=relative)
        updates.append((path, data.replace(before.encode(), after.encode())))

    # Separate random mask and masked shares across translation units. Volatile
    # reads leave reconstruction in the loader rather than in constant data.
    mask = token_bytes(32)
    masked = bytes(value ^ mask[index] for index, value in enumerate(material))
    for name, source, share in (("core/grg_pck_mask.cpp", _MASK_SOURCE, mask),
                                ("core/grg_pck_material.cpp", _LOADER_SOURCE, masked)):
        path = core.local_path(root, name)
        if path.exists():
            raise Rejected("DEPENDENCY_MISMATCH", "The clean Godot source already contains a generated key loader.")
        fragments = [", ".join(map(str, share[start::2])) for start in (0, 1)]
        updates.append((path, source.format(even=fragments[0], odd=fragments[1]).encode("ascii")))
    for path, content in updates:
        operation.check_cancel()
        core.atomic_write(path, content)
