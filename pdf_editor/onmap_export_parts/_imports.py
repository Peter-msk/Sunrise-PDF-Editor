from __future__ import annotations

from ..common import *
from ..widgets import *
from ..export.path_builder import build_unique_export_path as _build_unique_export_path
from ..secure_io import (
    DOCUMENT_TRANSPORT_PATH,
    DOCUMENT_TRANSPORT_SHARED_MEMORY,
    open_fitz_from_descriptor,
)
