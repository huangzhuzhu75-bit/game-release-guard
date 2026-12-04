"""Windows AES-CFB128 primitive for the private Godot PCK observation."""
from __future__ import annotations

import ctypes as c
from contextlib import contextmanager

from .._io import Rejected


@contextmanager
def pck_decryptor(material):
    try:
        bcrypt = c.WinDLL("bcrypt.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    except (OSError, AttributeError):
        raise Rejected("NOT_VERIFIED", "Godot AES inspection requires Windows CNG.") from None

    def bind(name, *types):
        function = getattr(bcrypt, "BCrypt" + name)
        function.argtypes = types
        function.restype = c.c_long
        return function

    handle, count = c.c_void_p, c.c_ulong
    ptr = c.POINTER(handle)
    open_algorithm = bind("OpenAlgorithmProvider", ptr, c.c_wchar_p, c.c_wchar_p, count)
    close_algorithm = bind("CloseAlgorithmProvider", handle, count)
    set_property = bind("SetProperty", handle, c.c_wchar_p, c.c_void_p, count, count)
    generate_key = bind("GenerateSymmetricKey", handle, ptr, c.c_void_p, count, c.c_void_p, count, count)
    destroy_key = bind("DestroyKey", handle)
    decrypt = bind("Decrypt", handle, c.c_void_p, count, c.c_void_p, c.c_void_p, count, c.c_void_p,
                   count, c.POINTER(count), count)

    def require(status):
        if status != 0:
            raise Rejected("NOT_VERIFIED", "Windows CNG could not complete the Godot AES-CFB128 check.")

    algorithm, key = handle(), handle()
    require(open_algorithm(c.byref(algorithm), "AES", "Microsoft Primitive Provider", 0))
    try:
        mode = c.create_unicode_buffer("ChainingModeCFB")
        require(set_property(algorithm, "ChainingMode", mode, c.sizeof(mode), 0))
        secret = (c.c_ubyte * 32).from_buffer_copy(material)
        try:
            require(generate_key(algorithm, c.byref(key), None, 0, secret, c.sizeof(secret), 0))
        finally:
            c.memset(secret, 0, c.sizeof(secret))
        block_length = count(16)
        require(set_property(key, "MessageBlockLength", c.byref(block_length), c.sizeof(block_length), 0))

        def decode(ciphertext, iv):
            feedback = c.create_string_buffer(iv, 16)
            plain, size = c.create_string_buffer(len(ciphertext)), count()
            require(decrypt(key, ciphertext, len(ciphertext), None, feedback, len(iv), plain,
                            len(plain), c.byref(size), 0))
            if size.value != len(ciphertext):
                raise Rejected("PCK_INVALID", "Godot AES payload returned an unexpected length.")
            return plain.raw

        yield decode
    finally:
        if key:
            destroy_key(key)
        close_algorithm(algorithm, 0)
