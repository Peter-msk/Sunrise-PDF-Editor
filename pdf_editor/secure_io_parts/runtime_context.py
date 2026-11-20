from __future__ import annotations

"""Metadata-only Windows runtime context for secure-drive diagnostics.

No document contents, credentials, access tokens, or full source paths are
recorded.  The data is intended to distinguish x86/WOW64, elevation/session
separation, and drive visibility failures from PDF-parser failures.
"""

import ctypes
import os
import struct
import sys
from pathlib import PureWindowsPath
from typing import Any


class _SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", ctypes.c_uint32)]


class _TOKEN_MANDATORY_LABEL(ctypes.Structure):
    _fields_ = [("Label", _SID_AND_ATTRIBUTES)]


def _drive_context(raw_path: str) -> dict[str, Any]:
    text = str(raw_path or "")
    result: dict[str, Any] = {
        "path_kind": "other",
        "drive": "",
        "drive_visible": None,
        "drive_type": "",
    }
    if text.startswith("\\\\"):
        result["path_kind"] = "unc"
        return result
    try:
        drive = PureWindowsPath(text).drive
    except Exception:
        drive = ""
    if not drive or len(drive) < 2 or drive[1] != ":":
        return result
    drive = drive[:2].upper()
    result["path_kind"] = "drive"
    result["drive"] = drive
    if os.name != "nt":
        return result
    root = drive + "\\"
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
        kernel32.GetDriveTypeW.restype = ctypes.c_uint32
        value = int(kernel32.GetDriveTypeW(root))
        names = {
            0: "UNKNOWN",
            1: "NO_ROOT",
            2: "REMOVABLE",
            3: "FIXED",
            4: "REMOTE",
            5: "CDROM",
            6: "RAMDISK",
        }
        result["drive_type"] = names.get(value, str(value))
        result["drive_visible"] = value not in {0, 1}
    except Exception:
        result["drive_visible"] = None
    return result


def _token_context() -> dict[str, Any]:
    result: dict[str, Any] = {
        "process_elevated": None,
        "integrity_level": "unknown",
        "session_id": None,
    }
    if os.name != "nt":
        return result

    token = ctypes.c_void_p()
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

        TOKEN_QUERY = 0x0008
        TokenElevation = 20
        TokenIntegrityLevel = 25

        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.GetCurrentProcessId.argtypes = []
        kernel32.GetCurrentProcessId.restype = ctypes.c_uint32
        kernel32.ProcessIdToSessionId.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        kernel32.ProcessIdToSessionId.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        advapi32.OpenProcessToken.restype = ctypes.c_int
        advapi32.GetTokenInformation.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        advapi32.GetTokenInformation.restype = ctypes.c_int
        advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
        advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
        advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        advapi32.GetSidSubAuthority.restype = ctypes.POINTER(ctypes.c_uint32)

        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
            return result

        elevation = ctypes.c_uint32(0)
        returned = ctypes.c_uint32(0)
        if advapi32.GetTokenInformation(
            token,
            TokenElevation,
            ctypes.byref(elevation),
            ctypes.sizeof(elevation),
            ctypes.byref(returned),
        ):
            result["process_elevated"] = bool(elevation.value)

        needed = ctypes.c_uint32(0)
        advapi32.GetTokenInformation(token, TokenIntegrityLevel, None, 0, ctypes.byref(needed))
        if needed.value:
            buf = ctypes.create_string_buffer(int(needed.value))
            if advapi32.GetTokenInformation(
                token,
                TokenIntegrityLevel,
                ctypes.cast(buf, ctypes.c_void_p),
                needed.value,
                ctypes.byref(returned),
            ):
                label = ctypes.cast(buf, ctypes.POINTER(_TOKEN_MANDATORY_LABEL)).contents
                sid = label.Label.Sid
                if sid:
                    count_ptr = advapi32.GetSidSubAuthorityCount(sid)
                    if count_ptr:
                        count = int(count_ptr.contents.value)
                        if count > 0:
                            rid_ptr = advapi32.GetSidSubAuthority(sid, count - 1)
                            rid = int(rid_ptr.contents.value) if rid_ptr else 0
                            if rid >= 0x4000:
                                result["integrity_level"] = "system"
                            elif rid >= 0x3000:
                                result["integrity_level"] = "high"
                            elif rid >= 0x2000:
                                result["integrity_level"] = "medium"
                            elif rid >= 0x1000:
                                result["integrity_level"] = "low"
                            else:
                                result["integrity_level"] = f"rid_{rid}"

        session = ctypes.c_uint32(0)
        if kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(session)):
            result["session_id"] = int(session.value)
    except Exception:
        pass
    finally:
        if token.value:
            try:
                ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(token)
            except Exception:
                pass
    return result


def secure_runtime_context(raw_path: str) -> dict[str, Any]:
    context: dict[str, Any] = {
        "platform": sys.platform,
        "python_bits": int(struct.calcsize("P") * 8),
        "process_architecture": "x64" if struct.calcsize("P") == 8 else "x86",
        "frozen": bool(getattr(sys, "frozen", False)),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
    }
    context.update(_token_context())
    context.update(_drive_context(raw_path))
    return context
