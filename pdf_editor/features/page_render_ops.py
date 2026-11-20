from __future__ import annotations

# Stable modular facade for page preview/rendering internals.
from .page_native_preview_ops import PageNativePreviewOpsMixin
from .page_tile_cache_ops import PageTileCacheOpsMixin
from .page_worker_preview_ops import PageWorkerPreviewOpsMixin
from .page_viewport_render_ops import PageViewportRenderOpsMixin
from .page_smooth_zoom_ops import PageSmoothZoomOpsMixin
from .page_render_core_ops import PageRenderCoreOpsMixin


class PageRenderOpsMixin(
    PageNativePreviewOpsMixin,
    PageTileCacheOpsMixin,
    PageWorkerPreviewOpsMixin,
    PageViewportRenderOpsMixin,
    PageSmoothZoomOpsMixin,
    PageRenderCoreOpsMixin,
):
    pass
