from __future__ import annotations

from .page_export_parts import (
    PageExportAtomicMixin, PageDocumentExportMixin, PageExportUiMixin, PageImageExportMixin,
)


class PageExportOpsMixin(
    PageExportAtomicMixin,
    PageDocumentExportMixin,
    PageExportUiMixin,
    PageImageExportMixin,
):
    """Composition facade for responsibility-split operations."""


__all__ = ["PageExportOpsMixin"]
