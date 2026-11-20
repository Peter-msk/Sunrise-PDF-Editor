from __future__ import annotations

from ._imports import *

class PageWorkerResultHandlersMixin:
    def _handle_onmap_worker_tile_ready(self, result: dict) -> None:
        """Apply one tile returned by the isolated render process.

        Old generation results are discarded.  Only RGB bytes are accepted from
        the worker; live MuPDF objects never cross the process boundary.
        """
        doc = self.active_doc()
        if doc is None:
            self._release_worker_shared_memory(result)
            return
        try:
            if str(result.get("doc_token", "")) != str(id(doc)):
                self._release_worker_shared_memory(result)
                diag_event("worker_tile_discard_foreign_doc", request_id=str(result.get("request_id", "")))
                return
            request_id = str(result.get("request_id", ""))
            request_kind = str(result.get("request_kind", "") or "")
            is_prefetch = request_kind == "prefetch_neighbor" or request_id.startswith("prefetch-")
            supervisor = get_render_task_supervisor(doc)
            task_kind = RenderTaskKind.PREFETCH if is_prefetch else RenderTaskKind.CURRENT_VIEWPORT
            if request_id and not supervisor.is_current(task_kind, request_id):
                self._release_worker_shared_memory(result)
                current = supervisor.active_ticket(task_kind)
                diag_event(
                    "worker_tile_discard_stale",
                    doc=doc.file_name,
                    request_id=request_id,
                    current=str(current.request_id if current is not None else ""),
                    request_kind=request_kind,
                    supervisor_kind=str(task_kind.value),
                )
                return
            if not is_viewport_tile_allowed(doc):
                self._release_worker_shared_memory(result)
                supervisor.cancel(task_kind, request_id, reason="viewport_guard_blocked")
                if is_prefetch:
                    doc.onmap_prefetch_inflight = False
                    doc.onmap_prefetch_request_id = ""
                else:
                    doc.worker_render_inflight = False
                diag_event("worker_tile_discard_guard_blocked", doc=doc.file_name, request_id=request_id, profile=str(getattr(doc, "document_profile", "") or ""), standard_guard=bool(is_standard_pdf_guarded(doc)))
                return
            if not is_prefetch and not self._worker_tile_result_matches_current_view(doc, result):
                self._release_worker_shared_memory(result)
                supervisor.cancel(RenderTaskKind.CURRENT_VIEWPORT, request_id, reason="stale_viewport_geometry")
                doc.worker_render_inflight = False
                diag_event(
                    "worker_tile_discard_stale_viewport",
                    doc=doc.file_name,
                    request_id=request_id,
                    current_page=int(getattr(doc, "current_page", 0) or 0),
                    current_zoom=float(getattr(doc, "zoom", 0.0) or 0.0),
                    result_page=int(result.get("page_index", -1) or -1),
                    result_zoom=float(result.get("zoom", 0.0) or 0.0),
                    tile=str(result.get("tile_rect", "")),
                )
                self._schedule_high_res_replacement_after_idle(doc, reason="stale_high_res_result")
                return
            samples = self._worker_result_samples(result)
            summary = viewport_tile_result.summarize_worker_result(dict(result or {}))
            width = int(summary.width)
            height = int(summary.height)
            stride = int(summary.stride)
            if not samples or width <= 0 or height <= 0 or stride <= 0:
                raise ValueError("empty worker tile image")
            image = QImage(samples, width, height, stride, QImage.Format.Format_RGB888).copy()
            pixmap = QPixmap.fromImage(image)
            tile_rect = tuple(int(v) for v in summary.tile_rect)
            tx0, ty0, tx1, ty1 = tile_rect
            canvas_width = int(summary.canvas_width)
            canvas_height = int(summary.canvas_height)
            page_index = int(summary.page_index)
            zoom = float(summary.zoom)
            if is_prefetch:
                self._store_viewport_tile_cache(
                    doc,
                    str(result.get("base_key", result.get("tile_key", ""))),
                    pixmap,
                    tile_rect,
                    canvas_width,
                    canvas_height,
                    page_index,
                    zoom,
                    {"source": "process_worker_prefetch", "transport": str(result.get("transport", "")), "request_kind": request_kind},
                )
                supervisor.complete(RenderTaskKind.PREFETCH, request_id, success=True, reason="cached")
                doc.onmap_prefetch_inflight = False
                doc.onmap_prefetch_request_id = ""
                diag_event("onmap_prefetch_cached", doc=doc.file_name, request_id=request_id, tile=str(tile_rect), zoom=float(zoom))
                return
            self.viewer.page_label.set_viewport_tile(pixmap, tx0, ty0, canvas_width, canvas_height, status_text="")
            self._store_viewport_tile_cache(doc, str(result.get("base_key", result.get("tile_key", ""))), pixmap, tile_rect, canvas_width, canvas_height, page_index, zoom, {"source": "process_worker", "transport": str(result.get("transport", ""))})
            self._rendered_pixmap = None
            page_w, page_h = self._page_size_for_doc(doc, page_index)
            self._render_layout = [{
                "page_index": int(page_index),
                "x": 0,
                "y": 0,
                "width": int(canvas_width),
                "height": int(canvas_height),
                "zoom": float(zoom),
                "page_width": float(page_w),
                "page_height": float(page_h),
                "viewport_tile": True,
                "tile_rect": tile_rect,
            }]
            doc.viewport_tile_key = str(result.get("base_key", result.get("tile_key", "")))
            try:
                doc.low_res_preview_active = False
            except Exception:
                pass
            doc.viewport_tile_rect = tile_rect
            doc.viewport_tile_page_index = int(page_index)
            doc.viewport_tile_zoom = float(zoom)
            supervisor.complete(RenderTaskKind.CURRENT_VIEWPORT, request_id, success=True, reason="tile_applied")
            doc.worker_render_inflight = False
            doc.worker_render_fail_count = 0
            try:
                doc.manual_preview_fast_pending = False
            except Exception:
                pass
            try:
                doc.smooth_zoom_placeholder_active = False
                doc.smooth_zoom_last_target = 0.0
                doc.continuous_zoom_active = False
                doc.continuous_zoom_visual = float(zoom)
                doc.continuous_zoom_render_after_idle = False
                doc.layer_preview_last_effective_dpi = int(round(float(zoom) * 72.0))
                doc.layer_preview_last_cap_pixels = int(ONMAP_VIEWPORT_TILE_MAX_PIXELS)
            except Exception:
                pass
            self._finalize_page_status_after_render(doc, [page_index])
            native_tile_ms = result.get("native_tile_render_ms", result.get("tile_render_ms", None))
            native_total_ms = result.get("native_total_ms", result.get("total_ms", None))
            elapsed_ms = int(result.get("elapsed_ms", 0) or 0)
            try:
                atlas_used = bool(result.get("atlas_used", False) or result.get("atlas", False) or result.get("atlas_path", ""))
                fast_status = onmap_fast_mode_status_text(doc) if bool(is_onmap_document(doc)) else ""
                fast_prefix = "온맵 고속 모드" if atlas_used else "온맵"
                if native_tile_ms is not None:
                    self.statusBar().showMessage(f"{fast_prefix} 타일 렌더링 완료: {native_tile_ms}ms / {fast_status}", 2500)
                else:
                    self.statusBar().showMessage(f"{fast_prefix} 타일 렌더링 완료: {elapsed_ms}ms / {fast_status}", 2500)
            except Exception:
                pass
            diag_event("worker_tile_applied", doc=doc.file_name, pipeline_id=str(result.get("pipeline_id", getattr(doc, "layer_preview_pipeline_id", "") or "")), request_id=str(result.get("request_id", "")), page_index=int(page_index), width=int(width), height=int(height), elapsed_ms=elapsed_ms, native_tile_render_ms=native_tile_ms, native_total_ms=native_total_ms, transport=str(result.get("transport", "")), atlas_used=bool(result.get("atlas_used", False)))
            try:
                doc.onmap_last_transport_mode = str(result.get("transport", "") or "")
                doc.onmap_last_cache_result = "store"
                if bool(ONMAP_DIAGNOSTIC_STATUS_ENABLED):
                    cache = getattr(self, "_onmap_tile_cache", None)
                    self.statusBar().showMessage(
                        f"온맵: {'atlas' if bool(result.get('atlas_used', False)) else (doc.onmap_last_transport_mode or 'transport')} / tile {native_tile_ms or elapsed_ms}ms / cache {len(cache) if cache is not None else 0}개",
                        2200,
                    )
            except Exception:
                pass
            self._schedule_onmap_prefetch_after_idle(doc, canvas_width, canvas_height)
            # If the user panned again while this tile was rendering, immediately
            # check whether a newer visible tile is required.
            QTimer.singleShot(0, self._on_preview_viewport_changed)
        except Exception as exc:
            try:
                self._release_worker_shared_memory(result)
            except Exception:
                pass
            try:
                request_id = str(result.get("request_id", ""))
                request_kind = str(result.get("request_kind", "") or "")
                is_prefetch = request_kind == "prefetch_neighbor" or request_id.startswith("prefetch-")
                supervisor = get_render_task_supervisor(doc)
                supervisor.cancel(RenderTaskKind.PREFETCH if is_prefetch else RenderTaskKind.CURRENT_VIEWPORT, request_id, reason="tile_apply_failed")
                if is_prefetch:
                    doc.onmap_prefetch_inflight = False
                    doc.onmap_prefetch_request_id = ""
                else:
                    doc.worker_render_inflight = False
            except Exception:
                pass
            diag_event("worker_tile_apply_failed", doc=getattr(doc, "file_name", None), error=str(exc))

    def _handle_onmap_worker_tile_failed(self, result: dict) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        try:
            if str(result.get("doc_token", "")) and str(result.get("doc_token", "")) != str(id(doc)):
                return
            request_id = str(result.get("request_id", "") or "")
            request_kind = str(result.get("request_kind", "") or "")
            is_prefetch = request_kind == "prefetch_neighbor" or request_id.startswith("prefetch-")
            task_kind = RenderTaskKind.PREFETCH if is_prefetch else RenderTaskKind.CURRENT_VIEWPORT
            supervisor = get_render_task_supervisor(doc)
            if request_id and not supervisor.is_current(task_kind, request_id):
                diag_event(
                    "worker_tile_failure_discard_stale",
                    doc=doc.file_name,
                    request_id=request_id,
                    request_kind=request_kind,
                    supervisor_kind=str(task_kind.value),
                )
                return
            err = str(result.get("error", ""))
            if is_prefetch:
                supervisor.note_failure(
                    RenderTaskKind.PREFETCH,
                    request_id,
                    terminal_after=1,
                    base_delay_ms=0,
                    max_delay_ms=0,
                    reason=err,
                )
                doc.onmap_prefetch_inflight = False
                doc.onmap_prefetch_request_id = ""
                diag_event("onmap_prefetch_failed", doc=doc.file_name, request_id=request_id, error=err)
                return

            retry = supervisor.note_failure(
                RenderTaskKind.CURRENT_VIEWPORT,
                request_id,
                terminal_after=3,
                base_delay_ms=500,
                max_delay_ms=2000,
                reason=err,
            )
            doc.worker_render_inflight = False
            count = int(retry.attempt)
            doc.worker_render_fail_count = count
            diag_event(
                "worker_tile_failed",
                doc=doc.file_name,
                request_id=request_id,
                failures=int(count),
                error=err,
                retry_delay_ms=int(retry.delay_ms),
                supervisor_current=bool(retry.current),
            )

            # Native rendering is mandatory for On-Map by default. Any native
            # failure must remain fail-closed: retries may occur, but the UI must
            # never disable viewport mode and fall into synchronous PyMuPDF raster.
            native_required = bool(is_onmap_document(doc) and ONMAP_NATIVE_HOST_RUNTIME_REQUIRED and not ONMAP_ALLOW_SLOW_PYTHON_ONMAP_FALLBACK)
            if native_required:
                terminal = bool(retry.terminal or "native render host" in err.lower() or "native host" in err.lower())
                if terminal:
                    doc._worker_render_failed = True
                doc.onmap_preview_dirty = True
                doc.layer_preview_dirty = True
                doc.onmap_last_preview_error = err or "Native viewport render failed"
                msg = (
                    "온맵 Native 렌더러가 응답하지 않아 현재 타일을 유지합니다.\n\n"
                    "대용량 온맵에서 프로그램 멈춤을 유발하는 동기식 Python fallback은 차단되어 있습니다."
                )
                try:
                    label = self.viewer.page_label
                    if getattr(label, "_viewport_tile_pixmap", None) is None:
                        label.setText(msg)
                        label.adjustSize()
                    else:
                        label._viewport_status_text = "Native 렌더 실패 / 기존 타일 유지"
                        label.update()
                    self.statusBar().showMessage("온맵 Native 렌더 실패 / 동기식 fallback 차단", 5000)
                except Exception:
                    pass
                diag_event(
                    "onmap_native_required_preview_blocked",
                    doc=doc.file_name,
                    error=err,
                    failures=int(count),
                    terminal=bool(terminal),
                    retry_delay_ms=int(retry.delay_ms),
                )
                if not terminal and retry.current:
                    QTimer.singleShot(max(100, int(retry.delay_ms)), lambda wd=doc: self.render_current_page(immediate=True) if self.active_doc() is wd else None)
                return

            if retry.terminal:
                doc._worker_render_failed = True
                diag_event("worker_renderer_disabled_for_doc", doc=doc.file_name, failures=int(count))
            elif retry.current:
                QTimer.singleShot(max(100, int(retry.delay_ms)), lambda wd=doc: self.render_current_page(immediate=True) if self.active_doc() is wd else None)
        except Exception as exc:
            diag_event("worker_tile_failure_handler_exception", doc=getattr(doc, "file_name", None), error=str(exc))
