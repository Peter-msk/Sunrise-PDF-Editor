from __future__ import annotations

import ctypes
import hashlib
import mmap
import os
import time

from .constants import PDF_HEADER_SCAN_BYTES
from .diagnostics import SecureAccessDiagnostic, SecureOpenError
from .helpers import _mapping_name, _memoryview_from_address, _win32, secure_path_key


class MappingOpenMixin:
    @classmethod
    def _open_windows_readfile_fallback(
        cls,
        raw_path: str,
        size: int,
        diagnostic: SecureAccessDiagnostic,
    ) -> "NamedDocumentMapping":
        """Read an approved original handle into a pagefile-backed named map.

        Some DLP/minifilter products allow ordinary read-only ReadFile calls but
        reject a file-backed CreateFileMappingW request.  This fallback keeps
        the same security boundary: the signed main process performs the only
        original-file read, no PDF is written to TEMP/AppData, and helpers open
        only the resulting read-only named mapping.
        """
        api = _win32()
        mapping = cls()
        mapping.raw_path = str(raw_path)
        mapping.name = _mapping_name("DocBuffer")
        mapping.size = int(size)
        started = time.monotonic()
        high = (mapping.size >> 32) & 0xFFFFFFFF
        low = mapping.size & 0xFFFFFFFF
        hmap = api.kernel32.CreateFileMappingW(
            ctypes.c_void_p(api.INVALID_HANDLE_VALUE),
            None,
            api.PAGE_READWRITE,
            high,
            low,
            mapping.name,
        )
        if not hmap:
            code = ctypes.get_last_error()
            diagnostic.add(
                "CreateFileMappingW(pagefile)",
                False,
                started=started,
                detail=api.error_text(code),
                error_code=code,
            )
            raise SecureOpenError(f"CreateFileMappingW(pagefile) failed: {api.error_text(code)}", diagnostic)
        mapping._mapping_handle = hmap
        address = api.kernel32.MapViewOfFile(
            hmap,
            api.FILE_MAP_WRITE | api.FILE_MAP_READ,
            0,
            0,
            mapping.size,
        )
        if not address:
            code = ctypes.get_last_error()
            diagnostic.add(
                "MapViewOfFile(pagefile)",
                False,
                started=started,
                detail=api.error_text(code),
                error_code=code,
            )
            mapping.close()
            raise SecureOpenError(f"MapViewOfFile(pagefile) failed: {api.error_text(code)}", diagnostic)
        mapping._view_address = int(address)
        diagnostic.mapping_name = mapping.name
        diagnostic.add(
            "CreateFileMappingW(pagefile)",
            True,
            started=started,
            detail=mapping.name,
        )

        started = time.monotonic()
        handle = api.kernel32.CreateFileW(
            str(raw_path),
            api.GENERIC_READ,
            api.FILE_SHARE_READ,
            None,
            api.OPEN_EXISTING,
            api.FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if not handle or handle == api.INVALID_HANDLE_VALUE:
            code = ctypes.get_last_error()
            diagnostic.add("CreateFileW(fallback)", False, started=started, detail=api.error_text(code), error_code=code)
            mapping.close()
            raise SecureOpenError(f"CreateFileW(fallback) failed: {api.error_text(code)}", diagnostic)
        mapping._file_handle = handle

        offset = 0
        chunk_limit = 16 * 1024 * 1024
        while offset < mapping.size:
            chunk = min(chunk_limit, mapping.size - offset)
            read = ctypes.c_uint32(0)
            ok = api.kernel32.ReadFile(
                handle,
                ctypes.c_void_p(mapping._view_address + offset),
                int(chunk),
                ctypes.byref(read),
                None,
            )
            if not ok:
                code = ctypes.get_last_error()
                diagnostic.add("ReadFileBufferFallback", False, started=started, detail=api.error_text(code), error_code=code)
                mapping.close()
                raise SecureOpenError(f"ReadFileBufferFallback failed: {api.error_text(code)}", diagnostic)
            if int(read.value) <= 0:
                diagnostic.add("ReadFileBufferFallback", False, started=started, detail=f"unexpected EOF at {offset}")
                mapping.close()
                raise SecureOpenError(f"ReadFileBufferFallback unexpected EOF at {offset}", diagnostic)
            offset += int(read.value)

        mapping._ctypes_array, mapping._view = _memoryview_from_address(mapping._view_address, mapping.size)
        diagnostic.add("ReadFileBufferFallback", True, started=started, detail=f"{offset} bytes / no disk copy")
        mapping.identity = hashlib.sha256(
            f"{secure_path_key(raw_path)}|{mapping.size}|{mapping.name}|readfile".encode("utf-8", errors="ignore")
        ).hexdigest()
        return mapping

    @classmethod
    def open_original(cls, raw_path: str, diagnostic: SecureAccessDiagnostic | None = None) -> "NamedDocumentMapping":
        diagnostic = diagnostic or SecureAccessDiagnostic(raw_path=str(raw_path))
        mapping = cls()
        mapping.raw_path = str(raw_path)
        mapping.name = _mapping_name("Doc")

        if os.name == "nt":
            api = _win32()
            started = time.monotonic()
            handle = api.kernel32.CreateFileW(
                str(raw_path),
                api.GENERIC_READ,
                api.FILE_SHARE_READ,
                None,
                api.OPEN_EXISTING,
                api.FILE_ATTRIBUTE_NORMAL,
                None,
            )
            if not handle or handle == api.INVALID_HANDLE_VALUE:
                code = ctypes.get_last_error()
                diagnostic.add("CreateFileW", False, started=started, detail=api.error_text(code), error_code=code)
                raise SecureOpenError(f"CreateFileW failed: {api.error_text(code)}", diagnostic)
            mapping._file_handle = handle
            diagnostic.add("CreateFileW", True, started=started, detail="GENERIC_READ / FILE_SHARE_READ / OPEN_EXISTING")

            started = time.monotonic()
            size = ctypes.c_longlong(0)
            if not api.kernel32.GetFileSizeEx(handle, ctypes.byref(size)) or size.value <= 0:
                code = ctypes.get_last_error()
                diagnostic.add("GetFileSizeEx", False, started=started, detail=api.error_text(code), error_code=code)
                mapping.close()
                raise SecureOpenError(f"GetFileSizeEx failed: {api.error_text(code)}", diagnostic)
            mapping.size = int(size.value)
            diagnostic.file_size = mapping.size
            diagnostic.add("GetFileSizeEx", True, started=started, detail=f"{mapping.size} bytes")

            started = time.monotonic()
            header_size = min(PDF_HEADER_SCAN_BYTES, mapping.size)
            header = (ctypes.c_ubyte * header_size)()
            read = ctypes.c_uint32(0)
            if not api.kernel32.ReadFile(handle, header, header_size, ctypes.byref(read), None):
                code = ctypes.get_last_error()
                diagnostic.add("ReadFile", False, started=started, detail=api.error_text(code), error_code=code)
                mapping.close()
                raise SecureOpenError(f"ReadFile failed: {api.error_text(code)}", diagnostic)
            header_bytes = bytes(header[: int(read.value)])
            diagnostic.pdf_header_offset = header_bytes.find(b"%PDF-")
            diagnostic.add("ReadFile", True, started=started, detail=f"header_offset={diagnostic.pdf_header_offset}")

            started = time.monotonic()
            hmap = api.kernel32.CreateFileMappingW(handle, None, api.PAGE_READONLY, 0, 0, mapping.name)
            if not hmap:
                code = ctypes.get_last_error()
                diagnostic.add("CreateFileMappingW(file)", False, started=started, detail=api.error_text(code), error_code=code)
                mapping.close()
                return cls._open_windows_readfile_fallback(str(raw_path), int(diagnostic.file_size), diagnostic)
            mapping._mapping_handle = hmap
            diagnostic.mapping_name = mapping.name
            diagnostic.add("CreateFileMappingW(file)", True, started=started, detail=mapping.name)

            started = time.monotonic()
            address = api.kernel32.MapViewOfFile(hmap, api.FILE_MAP_READ, 0, 0, 0)
            if not address:
                code = ctypes.get_last_error()
                diagnostic.add("MapViewOfFile(file)", False, started=started, detail=api.error_text(code), error_code=code)
                mapping.close()
                return cls._open_windows_readfile_fallback(str(raw_path), int(diagnostic.file_size), diagnostic)
            mapping._view_address = int(address)
            mapping._ctypes_array, mapping._view = _memoryview_from_address(mapping._view_address, mapping.size)
            diagnostic.add("MapViewOfFile(file)", True, started=started, detail="FILE_MAP_READ")
        else:
            started = time.monotonic()
            try:
                mapping._fd = os.open(str(raw_path), os.O_RDONLY)
                mapping.size = int(os.fstat(mapping._fd).st_size)
                mapping._mmap = mmap.mmap(mapping._fd, 0, access=mmap.ACCESS_READ)
                mapping._view = memoryview(mapping._mmap)
                header = bytes(mapping._view[: min(PDF_HEADER_SCAN_BYTES, mapping.size)])
                diagnostic.pdf_header_offset = header.find(b"%PDF-")
                diagnostic.file_size = mapping.size
                # POSIX validation builds cannot expose a file-backed mapping by name,
                # so create a named shared-memory mirror for worker protocol tests.
                from multiprocessing.shared_memory import SharedMemory

                shm = SharedMemory(name=mapping.name, create=True, size=mapping.size)
                shm.buf[: mapping.size] = mapping._view[: mapping.size]
                mapping._shared_memory = shm
                mapping._owns_shared_memory = True
                diagnostic.mapping_name = mapping.name
                diagnostic.add("posix_direct_map", True, started=started, detail=f"{mapping.size} bytes")
            except Exception as exc:
                diagnostic.add("posix_direct_map", False, started=started, detail=str(exc))
                mapping.close()
                raise SecureOpenError(str(exc), diagnostic) from exc

        mapping.identity = hashlib.sha256(
            f"{secure_path_key(raw_path)}|{mapping.size}|{mapping.name}".encode("utf-8", errors="ignore")
        ).hexdigest()
        return mapping
