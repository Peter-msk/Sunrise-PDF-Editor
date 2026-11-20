from __future__ import annotations

import mmap
from typing import Any

from .constants import DOCUMENT_TRANSPORT_SHARED_MEMORY
from .mapping_factory import MappingFactoryMixin
from .mapping_lifecycle import MappingLifecycleMixin
from .mapping_open import MappingOpenMixin


class NamedDocumentMapping(MappingLifecycleMixin, MappingOpenMixin, MappingFactoryMixin):
    """Lifetime owner for a named read-only document mapping."""

    def __init__(self) -> None:
        self.raw_path = ""
        self.name = ""
        self.size = 0
        self.identity = ""
        self.transport = DOCUMENT_TRANSPORT_SHARED_MEMORY
        self.generation = 0
        self._file_handle: Any = None
        self._mapping_handle: Any = None
        self._view_address: int = 0
        self._ctypes_array: Any = None
        self._view: memoryview | None = None
        self._mmap: mmap.mmap | None = None
        self._fd: int | None = None
        self._shared_memory: Any = None
        self._owns_shared_memory = False
        self.closed = False
