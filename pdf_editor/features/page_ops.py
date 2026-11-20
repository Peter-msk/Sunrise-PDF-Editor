from __future__ import annotations

"""Page-operation composition facade."""

from .page_panel_ops import PagePanelOpsMixin
from .page_render_ops import PageRenderOpsMixin
from .page_navigation_ops import PageNavigationOpsMixin
from .page_clipboard_ops import PageClipboardOpsMixin
from .page_export_ops import PageExportOpsMixin
from .page_workbench_ops import PageWorkbenchOpsMixin


class PageOpsMixin(
    PagePanelOpsMixin,
    PageRenderOpsMixin,
    PageNavigationOpsMixin,
    PageClipboardOpsMixin,
    PageExportOpsMixin,
    PageWorkbenchOpsMixin,
):
    pass
