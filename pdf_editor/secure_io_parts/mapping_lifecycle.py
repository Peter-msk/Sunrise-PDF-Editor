from __future__ import annotations

import ctypes
import os
from typing import Any

import fitz

from .helpers import _win32


class MappingLifecycleMixin:
    @property
    def buffer(self) -> memoryview:
        if self.closed or self._view is None:
            raise RuntimeError("document mapping is closed")
        return self._view

    def descriptor(self) -> dict[str, Any]:
        return {
            "document_transport": self.transport,
            "document_shm_name": self.name,
            "document_shm_size": int(self.size),
            "document_identity": self.identity,
            "document_generation": int(self.generation),
        }

    def open_fitz(self) -> fitz.Document:
        return fitz.open(stream=self.buffer, filetype="pdf")

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self._view is not None:
                self._view.release()
        except Exception:
            pass
        self._view = None
        self._ctypes_array = None
        if os.name == "nt":
            try:
                api = _win32()
                if self._view_address:
                    api.kernel32.UnmapViewOfFile(ctypes.c_void_p(self._view_address))
            except Exception:
                pass
            self._view_address = 0
            try:
                if self._mapping_handle:
                    _win32().kernel32.CloseHandle(self._mapping_handle)
            except Exception:
                pass
            self._mapping_handle = None
            try:
                if self._file_handle and self._file_handle != _win32().INVALID_HANDLE_VALUE:
                    _win32().kernel32.CloseHandle(self._file_handle)
            except Exception:
                pass
            self._file_handle = None
        else:
            try:
                if self._mmap is not None:
                    self._mmap.close()
            except Exception:
                pass
            self._mmap = None
            try:
                if self._fd is not None:
                    os.close(self._fd)
            except Exception:
                pass
            self._fd = None
            shm = self._shared_memory
            self._shared_memory = None
            if shm is not None:
                try:
                    shm.close()
                except Exception:
                    pass
                if self._owns_shared_memory:
                    try:
                        shm.unlink()
                    except FileNotFoundError:
                        pass
                    except Exception:
                        pass

    def __enter__(self) -> "NamedDocumentMapping":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
