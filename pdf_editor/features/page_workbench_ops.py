from __future__ import annotations

from .page_workbench_parts import (
    PageWorkbenchHelperMixin, PageImageCreateMixin, PageInsertWorkbenchMixin, PageExtractWorkbenchMixin, PageCleanupWorkbenchMixin, PageNormalizeWorkbenchMixin,
)


class PageWorkbenchOpsMixin(
    PageWorkbenchHelperMixin,
    PageImageCreateMixin,
    PageInsertWorkbenchMixin,
    PageExtractWorkbenchMixin,
    PageCleanupWorkbenchMixin,
    PageNormalizeWorkbenchMixin,
):
    """Composition facade for responsibility-split operations."""


__all__ = ["PageWorkbenchOpsMixin"]
