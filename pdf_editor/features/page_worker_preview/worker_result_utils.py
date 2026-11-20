from __future__ import annotations

from ._imports import *
from ...viewport.onmap_prefetch_policy import decide_prefetch, neighbor_tile_rect

class PageWorkerResultUtilsMixin:
    def _release_worker_shared_memory(self, result: dict) -> None:
        release_worker_payload(
            dict(result or {}),
            worker=getattr(self, "_onmap_render_worker", None),
            reason="stale_or_discarded_result",
        )

    def _worker_result_samples(self, result: dict) -> bytes:
        return worker_result_samples(
            dict(result or {}),
            worker=getattr(self, "_onmap_render_worker", None),
        )

    def _onmap_high_res_request_key(self, base_key: str, tile_rect: tuple[int, int, int, int]) -> str:
        return viewport_geometry.high_res_request_key(base_key, tile_rect)

    def _worker_tile_result_matches_current_view(self, doc: PdfWorkDocument, result: dict) -> bool:
        try:
            canvas_width = int(result.get("canvas_width", 1) or 1)
            canvas_height = int(result.get("canvas_height", 1) or 1)
            visible = self._current_viewport_rect_px(canvas_width, canvas_height)
            return viewport_geometry.worker_tile_result_matches_current_view(
                doc=doc,
                result=dict(result or {}),
                current_visible_rect=visible,
                discard_stale_viewport=bool(ONMAP_HIGH_RES_DISCARD_STALE_VIEWPORT),
            )
        except Exception:
            return True

    def _schedule_high_res_replacement_after_idle(self, doc: PdfWorkDocument, reason: str = "low_res_visible") -> None:
        try:
            if doc is None or not is_viewport_tile_allowed(doc):
                return
            delay = max(80, int(ONMAP_HIGH_RES_REPLACEMENT_IDLE_MS))
            self._viewport_render_timer.stop()
            self._viewport_render_timer.start(delay)
            diag_event(
                "onmap_high_res_replacement_idle_scheduled",
                doc=getattr(doc, "file_name", None),
                delay_ms=int(delay),
                reason=str(reason),
                low_res_preview=bool(getattr(doc, "low_res_preview_active", False)),
                worker_inflight=bool(getattr(doc, "worker_render_inflight", False)),
            )
        except Exception as exc:
            diag_event("onmap_high_res_replacement_schedule_failed", doc=getattr(doc, "file_name", None), error=str(exc))
    def _schedule_onmap_prefetch_after_idle(self, doc: PdfWorkDocument, canvas_width: int, canvas_height: int) -> None:
        if not bool(ONMAP_VIEWPORT_PREFETCH_ENABLED) or doc is None:
            return
        if str(getattr(doc, "onmap_prefetch_policy", "")) not in {"idle_single_direction", "idle_conservative"}:
            return
        try:
            visible = self._current_viewport_rect_px(int(canvas_width), int(canvas_height))
            center = ((visible[0] + visible[2]) // 2, (visible[1] + visible[3]) // 2)
            previous = tuple(getattr(doc, "onmap_last_view_center", (0, 0)) or (0, 0))
            if previous != (0, 0):
                doc.onmap_prefetch_delta = (int(center[0] - previous[0]), int(center[1] - previous[1]))
            doc.onmap_last_view_center = center
            doc.onmap_last_interactive_tile_ts = float(time.monotonic())
            delay = max(350, int(ONMAP_VIEWPORT_PREFETCH_DELAY_MS))
            QTimer.singleShot(delay, lambda wd=doc, cw=int(canvas_width), ch=int(canvas_height): self._run_onmap_prefetch_after_idle(wd, cw, ch))
            diag_event("onmap_prefetch_idle_scheduled", doc=doc.file_name, delay_ms=delay, delta=str(getattr(doc, "onmap_prefetch_delta", (0, 0))))
        except Exception as exc:
            diag_event("onmap_prefetch_schedule_failed", doc=getattr(doc, "file_name", None), error=str(exc))

    def _run_onmap_prefetch_after_idle(self, doc: PdfWorkDocument, canvas_width: int, canvas_height: int) -> None:
        if doc is None or self.active_doc() is not doc:
            return
        supervisor = get_render_task_supervisor(doc)
        allowed, supervisor_reason = supervisor.can_start(RenderTaskKind.PREFETCH)
        if not allowed:
            diag_event("onmap_prefetch_supervisor_idle_skip", doc=doc.file_name, reason=str(supervisor_reason))
            return
        try:
            idle_ms = int(max(0.0, time.monotonic() - float(getattr(doc, "onmap_last_interactive_tile_ts", 0.0) or 0.0)) * 1000.0)
            cache = getattr(self, "_onmap_tile_cache", None)
            memory_pressure = bool(
                cache is not None
                and int(getattr(cache, "max_bytes", 0) or 0) > 0
                and int(getattr(cache, "current_bytes", 0) or 0) >= int(getattr(cache, "max_bytes", 0) or 0) * 0.85
            )
            dx, dy = tuple(getattr(doc, "onmap_prefetch_delta", (0, 0)) or (0, 0))
            decision = decide_prefetch(
                enabled=bool(ONMAP_VIEWPORT_PREFETCH_ENABLED),
                idle_ms=idle_ms,
                current_tile_ready=bool(getattr(doc, "viewport_tile_rect", None)),
                worker_inflight=bool(getattr(doc, "worker_render_inflight", False)),
                cpu_percent=None,
                memory_pressure=memory_pressure,
                dx=int(dx),
                dy=int(dy),
            )
            if not decision.allowed:
                diag_event("onmap_prefetch_policy_skip", doc=doc.file_name, reason=decision.reason, idle_ms=idle_ms)
                return
            current_rect = tuple(int(v) for v in getattr(doc, "viewport_tile_rect", ()) or ())
            if len(current_rect) != 4:
                return
            neighbor = neighbor_tile_rect(current_rect, decision.direction, int(canvas_width), int(canvas_height), overlap_px=int(ONMAP_VIEWPORT_PREFETCH_MARGIN_PX))
            if neighbor is None:
                return
            page_index = int(getattr(doc, "current_page", 0) or 0)
            zoom = float(getattr(doc, "zoom", 1.0) or 1.0)
            base_key = self._viewport_layer_key(doc, page_index, zoom, int(canvas_width), int(canvas_height))
            cache_key = self._onmap_tile_cache_key(base_key, neighbor)
            if cache is not None and cache.get(cache_key) is not None:
                diag_event("onmap_prefetch_cache_already_ready", doc=doc.file_name, direction=decision.direction, tile=str(neighbor))
                return
            if self._submit_onmap_prefetch_neighbor(
                doc,
                page_index=page_index,
                zoom=zoom,
                canvas_width=int(canvas_width),
                canvas_height=int(canvas_height),
                tile_rect=neighbor,
                base_key=base_key,
            ):
                doc.onmap_last_prefetch_rect = neighbor
                diag_event("onmap_prefetch_submitted", doc=doc.file_name, direction=decision.direction, tile=str(neighbor), priority=int(ONMAP_PREFETCH_REQUEST_PRIORITY))
        except Exception as exc:
            try:
                doc.onmap_prefetch_inflight = False
            except Exception:
                pass
            diag_event("onmap_prefetch_run_failed", doc=getattr(doc, "file_name", None), error=str(exc))

