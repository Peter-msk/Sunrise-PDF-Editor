from __future__ import annotations

import ctypes
import os
import uuid
from typing import Any

class _Win32:
    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x00000001
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    PAGE_READONLY = 0x02
    PAGE_READWRITE = 0x04
    FILE_MAP_WRITE = 0x0002
    FILE_MAP_READ = 0x0004
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    def __init__(self) -> None:
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k = self.kernel32
        k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        k.CreateFileW.restype = ctypes.c_void_p
        k.GetFileSizeEx.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_longlong)]
        k.GetFileSizeEx.restype = ctypes.c_int
        k.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
        k.ReadFile.restype = ctypes.c_int
        k.CreateFileMappingW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_wchar_p]
        k.CreateFileMappingW.restype = ctypes.c_void_p
        k.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        k.OpenFileMappingW.restype = ctypes.c_void_p
        k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        k.MapViewOfFile.restype = ctypes.c_void_p
        k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k.UnmapViewOfFile.restype = ctypes.c_int
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_int

    @staticmethod
    def error_text(code: int) -> str:
        try:
            return ctypes.FormatError(int(code)).strip()
        except Exception:
            return f"Win32 error {int(code)}"

_WIN32: _Win32 | None = None

def _win32() -> _Win32:
    global _WIN32
    if _WIN32 is None:
        _WIN32 = _Win32()
    return _WIN32

def secure_path_key(path: str | os.PathLike[str]) -> str:
    """Path identity without canonical-path or symlink traversal."""
    text = os.fspath(path)
    try:
        normalized = os.path.normpath(text)
    except Exception:
        normalized = text
    return os.path.normcase(normalized).casefold()

def _mapping_name(prefix: str = "Doc") -> str:
    token = uuid.uuid4().hex
    if os.name == "nt":
        return f"Local\\SunrisePDFEditor{prefix}_{os.getpid()}_{token}"
    return f"sunrise_pdf_editor_{prefix.lower()}_{os.getpid()}_{token}"

def _memoryview_from_address(address: int, size: int) -> tuple[Any, memoryview]:
    array_type = ctypes.c_ubyte * int(size)
    array = array_type.from_address(int(address))
    view = memoryview(array).cast("B")
    return array, view
