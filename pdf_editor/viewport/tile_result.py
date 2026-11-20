from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ViewportTileResultSummary:
    request_id: str
    doc_token: str
    page_index: int
    zoom: float
    width: int
    height: int
    stride: int
    canvas_width: int
    canvas_height: int
    tile_rect: tuple[int, int, int, int]
    transport: str
    elapsed_ms: int | None = None
    native_tile_render_ms: int | None = None
    native_total_ms: int | None = None


def summarize_worker_result(result: dict) -> ViewportTileResultSummary:
    width = int(result.get("width", 0) or 0)
    height = int(result.get("height", 0) or 0)
    return ViewportTileResultSummary(
        request_id=str(result.get("request_id", "")),
        doc_token=str(result.get("doc_token", "")),
        page_index=int(result.get("page_index", 0) or 0),
        zoom=float(result.get("zoom", 1.0) or 1.0),
        width=width,
        height=height,
        stride=int(result.get("stride", 0) or 0),
        canvas_width=int(result.get("canvas_width", 1) or 1),
        canvas_height=int(result.get("canvas_height", 1) or 1),
        tile_rect=tuple(int(v) for v in (result.get("tile_rect") or (0, 0, width, height))),
        transport=str(result.get("transport", "") or ""),
        elapsed_ms=result.get("elapsed_ms"),
        native_tile_render_ms=result.get("native_tile_render_ms"),
        native_total_ms=result.get("native_total_ms"),
    )
