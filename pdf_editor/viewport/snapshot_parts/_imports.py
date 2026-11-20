from __future__ import annotations

from ...common import *
from ...secure_io import (
    DOCUMENT_TRANSPORT_SHARED_MEMORY,
    NamedDocumentMapping,
    document_descriptor,
    open_fitz_from_descriptor,
)
