from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Callable, Iterable


def document_cache_key(doc: object) -> str:
    """Stable document identity key used by On-Map tile/snapshot caches."""
    if bool(getattr(doc, "is_secure_direct", False)):
        raw = "|".join([
            str(getattr(doc, "source_identity", "") or ""),
            str(int(getattr(doc, "source_size_bytes", 0) or 0)),
            str(getattr(doc, "raw_source_path", "") or getattr(doc, "path", "")),
            "secure-direct-read-v1",
        ])
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:20]
    try:
        p = Path(getattr(doc, "path"))
        st = p.stat()
        raw = "|".join([
            str(p.resolve()),
            str(int(st.st_size)),
            str(int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000)))),
        ])
    except Exception:
        raw = str(getattr(doc, "path", ""))
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:20]


def current_viewport_rect_from_scroll(
    *,
    h_value: int,
    v_value: int,
    viewport_width: int,
    viewport_height: int,
    canvas_width: int,
    canvas_height: int,
) -> tuple[int, int, int, int]:
    """Return the visible canvas rectangle in image pixels."""
    vw = max(1, int(viewport_width))
    vh = max(1, int(viewport_height))
    cw = max(1, int(canvas_width))
    ch = max(1, int(canvas_height))
    x0 = max(0, min(int(h_value), max(0, cw - 1)))
    y0 = max(0, min(int(v_value), max(0, ch - 1)))
    x1 = min(cw, x0 + vw)
    y1 = min(ch, y0 + vh)
    if x1 <= x0:
        x1 = min(cw, x0 + 1)
    if y1 <= y0:
        y1 = min(ch, y0 + 1)
    return int(x0), int(y0), int(x1), int(y1)


def expanded_tile_rect_px(
    visible_rect: tuple[int, int, int, int],
    canvas_width: int,
    canvas_height: int,
    *,
    margin_px: int,
    max_pixels: int,
    native_render_profile: str = "",
    interactive_max_pixels: int | None = None,
    tile_pyramid_enabled: bool = False,
    tile_pyramid_grid_px: int = 512,
    diag_callback: Callable[..., None] | None = None,
) -> tuple[int, int, int, int]:
    """Expand a viewport rectangle into a bounded render tile rectangle."""
    x0, y0, x1, y1 = tuple(int(v) for v in visible_rect)
    cw = max(1, int(canvas_width))
    ch = max(1, int(canvas_height))
    margin = max(0, int(margin_px))
    tx0 = max(0, x0 - margin)
    ty0 = max(0, y0 - margin)
    tx1 = min(cw, x1 + margin)
    ty1 = min(ch, y1 + margin)

    cap = max(400_000, int(max_pixels))
    try:
        if str(native_render_profile).strip().lower() in {"interactive", "fast", "preview"} and interactive_max_pixels is not None:
            cap = min(cap, max(400_000, int(interactive_max_pixels)))
    except Exception:
        pass

    if bool(tile_pyramid_enabled):
        try:
            grid = max(256, int(tile_pyramid_grid_px))
            atx0 = max(0, (int(tx0) // grid) * grid)
            aty0 = max(0, (int(ty0) // grid) * grid)
            atx1 = min(cw, ((int(tx1) + grid - 1) // grid) * grid)
            aty1 = min(ch, ((int(ty1) + grid - 1) // grid) * grid)
            if atx1 > atx0 and aty1 > aty0 and (atx1 - atx0) * (aty1 - aty0) <= cap:
                tx0, ty0, tx1, ty1 = atx0, aty0, atx1, aty1
                if diag_callback is not None:
                    diag_callback("onmap_tile_pyramid_aligned", visible=str(visible_rect), tile=str((tx0, ty0, tx1, ty1)), grid=int(grid))
        except Exception as align_exc:
            if diag_callback is not None:
                diag_callback("onmap_tile_pyramid_align_failed", error=str(align_exc))

    tw = max(1, tx1 - tx0)
    th = max(1, ty1 - ty0)
    if tw * th > cap:
        scale = math.sqrt(float(cap) / float(max(1, tw * th)))
        center_x = (x0 + x1) // 2
        center_y = (y0 + y1) // 2
        half_w = max(1, int(tw * scale / 2))
        half_h = max(1, int(th * scale / 2))
        tx0 = max(0, center_x - half_w)
        tx1 = min(cw, center_x + half_w)
        ty0 = max(0, center_y - half_h)
        ty1 = min(ch, center_y + half_h)
    return int(tx0), int(ty0), int(max(tx0 + 1, tx1)), int(max(ty0 + 1, ty1))


def rect_contains(outer: tuple[int, int, int, int] | None, inner: tuple[int, int, int, int]) -> bool:
    if not outer:
        return False
    ox0, oy0, ox1, oy1 = tuple(int(v) for v in outer)
    ix0, iy0, ix1, iy1 = tuple(int(v) for v in inner)
    return ox0 <= ix0 and oy0 <= iy0 and ox1 >= ix1 and oy1 >= iy1


def viewport_layer_key(
    *,
    doc_key: str,
    page_index: int,
    zoom: float,
    canvas_width: int,
    canvas_height: int,
    layer_hash: str,
) -> str:
    """Stable cache key for a logical viewport render surface."""
    return f"d{doc_key}|p{int(page_index)}|z{float(zoom):.5f}|l{layer_hash}|cw{int(canvas_width)}|ch{int(canvas_height)}"


def viewport_reuse_scope(*, doc_key: str, page_index: int, layer_hash: str) -> str:
    """Identity shared by exact and nearby-zoom tiles.

    Zoom and canvas dimensions are deliberately excluded so a rendered tile can
    be used only as a temporary visual placeholder at a nearby zoom.  Document,
    page and committed OCG state remain strict correctness boundaries.
    """
    return f"d{doc_key}|p{int(page_index)}|l{str(layer_hash)}"


def tile_cache_key(base_key: str, tile_rect: tuple[int, int, int, int]) -> str:
    tx0, ty0, tx1, ty1 = tuple(int(v) for v in tile_rect)
    return f"{base_key}|tile:{tx0},{ty0},{tx1},{ty1}"


def high_res_request_key(base_key: str, tile_rect: tuple[int, int, int, int]) -> str:
    try:
        tx0, ty0, tx1, ty1 = tuple(int(v) for v in tile_rect)
        return f"{str(base_key)}|hires|{tx0},{ty0},{tx1},{ty1}"
    except Exception:
        return f"{str(base_key)}|hires"


def worker_tile_result_matches_current_view(
    *,
    doc: object,
    result: dict,
    current_visible_rect: tuple[int, int, int, int],
    discard_stale_viewport: bool,
    zoom_tolerance: float = 0.0005,
) -> bool:
    """Pure stale-result guard for completed high-res viewport tiles."""
    try:
        if not bool(discard_stale_viewport):
            return True
        page_index = int(result.get("page_index", getattr(doc, "current_page", 0)) or 0)
        if page_index != int(getattr(doc, "current_page", 0) or 0):
            return False
        zoom = float(result.get("zoom", getattr(doc, "zoom", 1.0)) or 1.0)
        if abs(zoom - float(getattr(doc, "zoom", zoom) or zoom)) > float(zoom_tolerance):
            return False
        canvas_width = int(result.get("canvas_width", 1) or 1)
        canvas_height = int(result.get("canvas_height", 1) or 1)
        tile_rect = tuple(int(v) for v in (result.get("tile_rect") or (0, 0, canvas_width, canvas_height)))
        return rect_contains(tile_rect, current_visible_rect)
    except Exception:
        return True
