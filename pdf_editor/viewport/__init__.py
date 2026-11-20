"""Viewport rendering package.

The package separates geometry, request transport, snapshots, document policy,
validated layer atlas, and bounded prefetch decisions.  Policy modules are pure
Python so they can be tested without a Qt runtime.
"""

from .tile_request import ViewportTileRequest
from .tile_result import ViewportTileResultSummary, summarize_worker_result
from .onmap_render_plan import OnMapRenderPlan, build_onmap_render_plan, nearest_zoom_bucket

__all__ = [
    "ViewportTileRequest",
    "ViewportTileResultSummary",
    "summarize_worker_result",
    "OnMapRenderPlan",
    "build_onmap_render_plan",
    "nearest_zoom_bucket",
]

from .onmap_compositor_policy import CompositorDecision, decide_compositor
