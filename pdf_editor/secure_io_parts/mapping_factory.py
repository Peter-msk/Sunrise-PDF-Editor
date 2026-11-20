from __future__ import annotations

import ctypes
import hashlib
import os

from .helpers import _mapping_name, _memoryview_from_address, _win32


class MappingFactoryMixin:
    @classmethod
    def from_bytes(cls, data: bytes | bytearray | memoryview, *, identity_seed: str = "", generation: int = 0) -> "NamedDocumentMapping":
        payload = memoryview(data).cast("B")
        if len(payload) <= 0:
            raise ValueError("document snapshot buffer is empty")
        mapping = cls()
        mapping.name = _mapping_name("Snapshot")
        mapping.size = len(payload)
        mapping.generation = int(generation)
        mapping.identity = hashlib.sha256(
            f"{identity_seed}|{generation}|{mapping.size}|{mapping.name}".encode("utf-8", errors="ignore")
        ).hexdigest()
        if os.name == "nt":
            api = _win32()
            high = (mapping.size >> 32) & 0xFFFFFFFF
            low = mapping.size & 0xFFFFFFFF
            hmap = api.kernel32.CreateFileMappingW(
                ctypes.c_void_p(api.INVALID_HANDLE_VALUE), None, api.PAGE_READWRITE, high, low, mapping.name
            )
            if not hmap:
                code = ctypes.get_last_error()
                raise RuntimeError(f"CreateFileMappingW(snapshot) failed: {api.error_text(code)}")
            mapping._mapping_handle = hmap
            address = api.kernel32.MapViewOfFile(hmap, api.FILE_MAP_WRITE | api.FILE_MAP_READ, 0, 0, mapping.size)
            if not address:
                code = ctypes.get_last_error()
                mapping.close()
                raise RuntimeError(f"MapViewOfFile(snapshot) failed: {api.error_text(code)}")
            mapping._view_address = int(address)
            ctypes.memmove(mapping._view_address, payload.tobytes(), mapping.size)
            mapping._ctypes_array, mapping._view = _memoryview_from_address(mapping._view_address, mapping.size)
        else:
            from multiprocessing.shared_memory import SharedMemory

            shm = SharedMemory(name=mapping.name, create=True, size=mapping.size)
            shm.buf[: mapping.size] = payload
            mapping._shared_memory = shm
            mapping._owns_shared_memory = True
            mapping._view = shm.buf
        return mapping

    @classmethod
    def open_named(cls, name: str, size: int, *, identity: str = "") -> "NamedDocumentMapping":
        mapping = cls()
        mapping.name = str(name)
        mapping.size = int(size)
        mapping.identity = str(identity or name)
        if not mapping.name or mapping.size <= 0:
            raise ValueError("invalid named document mapping descriptor")
        if os.name == "nt":
            api = _win32()
            hmap = api.kernel32.OpenFileMappingW(api.FILE_MAP_READ, False, mapping.name)
            if not hmap:
                code = ctypes.get_last_error()
                raise RuntimeError(f"OpenFileMappingW failed: {api.error_text(code)}")
            mapping._mapping_handle = hmap
            address = api.kernel32.MapViewOfFile(hmap, api.FILE_MAP_READ, 0, 0, mapping.size)
            if not address:
                code = ctypes.get_last_error()
                mapping.close()
                raise RuntimeError(f"MapViewOfFile(read-only) failed: {api.error_text(code)}")
            mapping._view_address = int(address)
            mapping._ctypes_array, mapping._view = _memoryview_from_address(mapping._view_address, mapping.size)
        else:
            from multiprocessing.shared_memory import SharedMemory

            shm = SharedMemory(name=mapping.name, create=False)
            mapping._shared_memory = shm
            mapping._owns_shared_memory = False
            mapping._view = shm.buf[: mapping.size]
        return mapping
