"""Run the local Godot pairing probe on a private Windows desktop."""
from __future__ import annotations

import ctypes as c
import os
import subprocess
from ctypes import wintypes as w
from time import monotonic
from uuid import uuid4

from .._io import Rejected

_DIRECTORY_ERROR = b"Can't open encrypted pack directory"
_CREATE_UNICODE_ENVIRONMENT = 0x0400
_STARTF_USESHOWWINDOW = 0x0001
_STARTF_USESTDHANDLES = 0x0100
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258


class _StartupInfo(c.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                ("lpReserved2", c.POINTER(w.BYTE)), ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE),
                ("hStdError", w.HANDLE)]


class _ProcessInfo(c.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]


def run_pairing_process(command, cwd, output, env, *, operation, timeout=20, on_start=None, on_output=None):
    import msvcrt

    def bind(library, name, result, *args):
        api = getattr(library, name)
        api.argtypes = args
        api.restype = result
        return api

    user32 = c.WinDLL("user32.dll", winmode=0x800, use_last_error=True)
    kernel = c.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    create_desktop = bind(user32, "CreateDesktopW", w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID)
    close_desktop = bind(user32, "CloseDesktop", w.BOOL, w.HANDLE)
    enum_windows = bind(user32, "EnumDesktopWindows", w.BOOL, w.HANDLE, callback, w.LPARAM)
    get_owner = bind(user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
    get_class = bind(user32, "GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
    get_title = bind(user32, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
    post = bind(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    create_process = bind(kernel, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL,
                          w.DWORD, w.LPVOID, w.LPCWSTR, c.POINTER(_StartupInfo), c.POINTER(_ProcessInfo))
    wait = bind(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    status = bind(kernel, "GetExitCodeProcess", w.BOOL, w.HANDLE, c.POINTER(w.DWORD))
    terminate = bind(kernel, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    close = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)

    operation.check_cancel()
    desktop_name = "GRG_Pairing_" + uuid4().hex
    desktop = create_desktop(desktop_name, None, None, 0, 0x01FF, None)
    if not desktop:
        raise Rejected("TEMPLATE_PAIRING_FAILED", "A private desktop could not be created for the Godot template probe.")
    process = _ProcessInfo()
    alerts = 0

    @callback
    def close_own_alert(window, _):
        nonlocal alerts
        pid = w.DWORD()
        get_owner(window, c.byref(pid))
        if pid.value == process.dwProcessId:
            kind, title = c.create_unicode_buffer(32), c.create_unicode_buffer(32)
            get_class(window, kind, len(kind))
            get_title(window, title, len(title))
            if kind.value == "#32770" and title.value == "ALERT!" and post(window, 0x0010, 0, 0):
                alerts += 1
                return False
        return True

    try:
        with output.open("xb") as log, open(os.devnull, "rb") as stdin:
            h_in, h_out = (msvcrt.get_osfhandle(file.fileno()) for file in (stdin, log))
            os.set_handle_inheritable(h_in, True)
            os.set_handle_inheritable(h_out, True)
            start = _StartupInfo(cb=c.sizeof(_StartupInfo), lpDesktop=desktop_name,
                                 dwFlags=_STARTF_USESHOWWINDOW | _STARTF_USESTDHANDLES,
                                 wShowWindow=0, hStdInput=h_in, hStdOutput=h_out, hStdError=h_out)
            args = c.create_unicode_buffer(subprocess.list2cmdline(command))
            block = c.create_unicode_buffer("\0".join(f"{name}={value}" for name, value in sorted(env.items())) + "\0")
            flags = _CREATE_UNICODE_ENVIRONMENT | subprocess.CREATE_NO_WINDOW
            if not create_process(command[0], args, None, None, True, flags, block, cwd, c.byref(start), c.byref(process)):
                raise Rejected("TEMPLATE_PAIRING_FAILED", "The Godot template probe could not start on its private desktop.")
            if on_start is not None:
                on_start(process.dwProcessId)
            deadline = monotonic() + timeout
            while True:
                result = wait(process.hProcess, 10 if on_output is not None else 100)
                if on_output is not None or (result == _WAIT_TIMEOUT and not alerts):
                    with output.open("rb") as reader:
                        data = reader.read(1024**2 + 1)
                    if len(data) > 1024**2:
                        raise Rejected("PROBE_FAILED", "Godot probe output exceeded the bounded capture size.")
                    if on_output is not None:
                        on_output(data)
                    if result == _WAIT_TIMEOUT and not alerts and _DIRECTORY_ERROR in data:
                        enum_windows(desktop, close_own_alert, 0)
                if result != _WAIT_TIMEOUT:
                    break
                operation.check_cancel()
                if monotonic() >= deadline:
                    raise Rejected("TEMPLATE_PAIRING_FAILED", "The Godot template probe did not return on its private desktop.")
            code = w.DWORD()
            if result != _WAIT_OBJECT_0 or not status(process.hProcess, c.byref(code)):
                raise Rejected("TEMPLATE_PAIRING_FAILED", "The Godot template probe exit could not be verified.")
        return code.value, output.read_bytes(), alerts
    finally:
        if process.hProcess:
            if wait(process.hProcess, 0) == _WAIT_TIMEOUT:
                terminate(process.hProcess, 124)
                wait(process.hProcess, 3000)
            close(process.hProcess)
        if process.hThread:
            close(process.hThread)
        close_desktop(desktop)
