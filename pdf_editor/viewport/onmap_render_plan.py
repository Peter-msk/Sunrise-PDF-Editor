from __future__ import annotations

"""Pure On-Map rendering policy.

This module deliberately has no Qt or PyMuPDF imports.  It owns only decisions
that must remain deterministic across the GUI process, worker process, tests,
and release audits:

* identify vector/OCG-heavy On-Map documents;
* select stable zoom-cache buckets without changing the user's exact zoom;
* decide whether an already-rendered tile may be used as a temporary scaled
  placeholder while one precise native tile is rendered after input settles.

The exact PDF render always uses the user's requested zoom.  Quantized zooms are
cache/navigation hints only, never export or final-raster quality settings.
"""

from dataclasses import asdict, dataclass
from typing import Iterable


DEFAULT_ZOOM_STEPS: tuple[float, ...] = (
    0.50,
    0.67,
    0.75,
    1.00,
    1.25,
    1.50,
    2.00,
    2.50,
    3.00,
    4.00,
    6.00,
    8.00,
)


@dataclass(frozen=True)
class OnMapRenderPlan:
    profile: str
    confirmed_onmap: bool
    vector_ocg_heavy: bool
    page_count: int
    layer_count: int
    size_bytes: int
    large_canvas: bool
    exact_render_latest_wins: bool
    scaled_cache_placeholder: bool
    tile_pyramid: bool
    atlas_mode: str
    prefetch_mode: str
    reasons: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


def build_onmap_render_plan(
    *,
    confirmed_onmap: bool,
    page_count: int,
    layer_count: int,
    size_bytes: int,
    large_canvas: bool,
    secure_direct: bool = False,
) -> OnMapRenderPlan:
    """Return a conservative plan for one document.

    The supplied NGII On-Map sample is a one-page, 11-OCG, ~88 MB document.
    That shape is classified as ``vector_ocg_heavy``.  For this class, duplicate
    low/high PDF renders and aggressive prefetch are counterproductive because
    vector stream parsing dominates raster resolution.
    """

    pages = max(0, int(page_count or 0))
    layers = max(0, int(layer_count or 0))
    size = max(0, int(size_bytes or 0))
    confirmed = bool(confirmed_onmap)
    large = bool(large_canvas)
    reasons: list[str] = []
    if confirmed:
        reasons.append("confirmed_onmap")
    if pages and pages <= 3:
        reasons.append("few_large_pages")
    if layers >= 8:
        reasons.append("many_ocg_layers")
    if size >= 40 * 1024 * 1024:
        reasons.append("large_source")
    if large:
        reasons.append("large_canvas")
    if secure_direct:
        reasons.append("secure_memory_only")

    vector_heavy = bool(
        confirmed
        and pages in {1, 2, 3}
        and layers >= 8
        and size >= 40 * 1024 * 1024
        and large
    )
    if vector_heavy:
        reasons.append("vector_ocg_heavy")

    atlas_mode = "disabled_secure" if secure_direct else ("visible_region_auto" if vector_heavy else "validated_auto")
    prefetch_mode = "idle_single_direction" if vector_heavy else "idle_conservative"
    return OnMapRenderPlan(
        profile="vector_ocg_heavy_onmap" if vector_heavy else ("onmap" if confirmed else "standard"),
        confirmed_onmap=confirmed,
        vector_ocg_heavy=vector_heavy,
        page_count=pages,
        layer_count=layers,
        size_bytes=size,
        large_canvas=large,
        exact_render_latest_wins=confirmed,
        scaled_cache_placeholder=confirmed,
        tile_pyramid=confirmed,
        atlas_mode=atlas_mode,
        prefetch_mode=prefetch_mode,
        reasons=tuple(reasons),
    )


def normalize_zoom_steps(steps: Iterable[float] | None = None) -> tuple[float, ...]:
    values = sorted({max(0.05, min(8.0, float(v))) for v in (steps or DEFAULT_ZOOM_STEPS)})
    return tuple(values or DEFAULT_ZOOM_STEPS)


def nearest_zoom_bucket(zoom: float, steps: Iterable[float] | None = None) -> float:
    """Return the nearest cache-navigation zoom step.

    This value is metadata only.  The precise native request still uses
    ``zoom`` unchanged.
    """

    target = max(0.05, min(8.0, float(zoom or 1.0)))
    candidates = normalize_zoom_steps(steps)
    return min(candidates, key=lambda value: (abs(value - target), value))


def zoom_reuse_scale(source_zoom: float, target_zoom: float, *, min_scale: float = 0.70, max_scale: float = 1.40) -> float | None:
    source = float(source_zoom or 0.0)
    target = float(target_zoom or 0.0)
    if source <= 0 or target <= 0:
        return None
    scale = target / source
    if scale < float(min_scale) or scale > float(max_scale):
        return None
    return scale


def map_rect_for_zoom(rect: tuple[int, int, int, int], source_zoom: float, target_zoom: float) -> tuple[int, int, int, int]:
    scale = float(target_zoom) / max(0.000001, float(source_zoom))
    x0, y0, x1, y1 = (int(v) for v in rect)
    return (
        int(round(x0 * scale)),
        int(round(y0 * scale)),
        int(round(x1 * scale)),
        int(round(y1 * scale)),
    )


def rect_contains(outer: tuple[int, int, int, int], inner: tuple[int, int, int, int]) -> bool:
    ox0, oy0, ox1, oy1 = (int(v) for v in outer)
    ix0, iy0, ix1, iy1 = (int(v) for v in inner)
    return ox0 <= ix0 and oy0 <= iy0 and ox1 >= ix1 and oy1 >= iy1


def reusable_zoom_tile(
    *,
    source_zoom: float,
    target_zoom: float,
    source_tile_rect: tuple[int, int, int, int],
    target_visible_rect: tuple[int, int, int, int],
    min_scale: float = 0.70,
    max_scale: float = 1.40,
) -> tuple[float, tuple[int, int, int, int]] | None:
    scale = zoom_reuse_scale(source_zoom, target_zoom, min_scale=min_scale, max_scale=max_scale)
    if scale is None:
        return None
    mapped = map_rect_for_zoom(source_tile_rect, source_zoom, target_zoom)
    if not rect_contains(mapped, target_visible_rect):
        return None
    return scale, mapped
