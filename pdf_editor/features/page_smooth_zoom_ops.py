from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *
from ..tile_cache import TileCacheEntry
from ..worker_transport import release_worker_payload, worker_result_samples
from ..viewport import geometry as viewport_geometry
from ..viewport import snapshot_manager as viewport_snapshot_manager
from ..viewport import tile_result as viewport_tile_result
from ..viewport import tile_pipeline as viewport_tile_pipeline

class PageSmoothZoomOpsMixin:
    def _schedule_continuous_zoom_anchor_restore(self, visual_zoom: float) -> None:
        """Keep only the latest scroll-anchor correction for one event turn."""
        self._continuous_zoom_anchor_restore_zoom = float(visual_zoom)
        timer = getattr(self, "_continuous_zoom_anchor_restore_timer", None)
        if timer is not None and not timer.isActive():
            timer.start(0)

    def _flush_continuous_zoom_anchor_restore(self) -> None:
        try:
            visual_zoom = float(getattr(self, "_continuous_zoom_anchor_restore_zoom", 0.0) or 0.0)
            if visual_zoom <= 0:
                return
            viewport = self.viewer.scroll.viewport()
            hbar = self.viewer.scroll.horizontalScrollBar()
            vbar = self.viewer.scroll.verticalScrollBar()
            hbar.setValue(max(0, int(round(float(getattr(self, "_continuous_zoom_anchor_doc_x", 0.0) or 0.0) * visual_zoom - float(getattr(self, "_continuous_zoom_anchor_view_x", viewport.width() / 2.0) or 0.0)))))
            vbar.setValue(max(0, int(round(float(getattr(self, "_continuous_zoom_anchor_doc_y", 0.0) or 0.0) * visual_zoom - float(getattr(self, "_continuous_zoom_anchor_view_y", viewport.height() / 2.0) or 0.0)))))
        except Exception:
            pass

    def _apply_continuous_zoom_frame(self, doc: PdfWorkDocument, visual_zoom: float, status_text: str = "") -> bool:
        """Apply a continuous viewer transform without rasterizing a new PDF tile.

        This is the proper viewer-model separation used by dedicated PDF viewers:
        the scroll canvas and the current tile are transformed continuously at UI
        frame rate, while a precise PDF tile is rendered after the interaction is
        idle.  Export is unaffected and always uses the separate high-DPI path.
        """
        try:
            if doc is None:
                return False
            if not is_onmap_or_heavy_confirmed(doc):
                return False
            label = self.viewer.page_label
            if not hasattr(label, "apply_viewport_zoom_placeholder"):
                return False
            if getattr(label, "_viewport_tile_pixmap", None) is None:
                return False
            page_index_for_size = int(getattr(doc, "current_page", 0) or 0)
            page_w, page_h = self._page_size_for_doc(doc, page_index_for_size)
            render_zoom = float(getattr(doc, "viewport_tile_zoom", 0.0) or 0.0)
            if render_zoom <= 0:
                render_zoom = max(0.05, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM))
            visual_zoom = max(0.05, min(8.0, float(visual_zoom)))
            scale = visual_zoom / max(0.0001, render_zoom)
            canvas_width = max(1, int(float(page_w) * visual_zoom))
            canvas_height = max(1, int(float(page_h) * visual_zoom))
            ok = bool(label.apply_viewport_zoom_placeholder(
                scale,
                canvas_width,
                canvas_height,
                status_text=status_text,
            ))
            if not ok:
                return False

            viewport = self.viewer.scroll.viewport()
            hbar = self.viewer.scroll.horizontalScrollBar()
            vbar = self.viewer.scroll.verticalScrollBar()
            anchor_doc_x = float(getattr(self, "_continuous_zoom_anchor_doc_x", 0.0) or 0.0)
            anchor_doc_y = float(getattr(self, "_continuous_zoom_anchor_doc_y", 0.0) or 0.0)
            anchor_view_x = float(getattr(self, "_continuous_zoom_anchor_view_x", float(viewport.width()) / 2.0) or 0.0)
            anchor_view_y = float(getattr(self, "_continuous_zoom_anchor_view_y", float(viewport.height()) / 2.0) or 0.0)

            self._schedule_continuous_zoom_anchor_restore(visual_zoom)
            doc.continuous_zoom_visual = float(visual_zoom)
            return True
        except Exception as exc:
            diag_event("continuous_zoom_frame_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            return False

    def _start_continuous_zoom(self, doc: PdfWorkDocument, current_zoom: float, target_zoom: float) -> bool:
        """Start or retarget smooth zoom animation for heavy map/layer previews."""
        try:
            if not bool(PDF_CONTINUOUS_ZOOM_ENABLED and PDF_SMOOTH_ZOOM_ENABLED):
                return False
            if not is_onmap_or_heavy_confirmed(doc):
                return False
            if bool(getattr(doc, "onmap_preview_dirty", False) or getattr(doc, "layer_preview_dirty", False)):
                return False
            label = self.viewer.page_label
            if getattr(label, "_viewport_tile_pixmap", None) is None:
                return False

            current_zoom = max(0.05, min(8.0, float(current_zoom)))
            target_zoom = max(0.05, min(8.0, float(target_zoom)))
            if abs(current_zoom - target_zoom) < 0.0001:
                return True

            viewport = self.viewer.scroll.viewport()
            hbar = self.viewer.scroll.horizontalScrollBar()
            vbar = self.viewer.scroll.verticalScrollBar()
            anchor_view_x = max(1.0, float(viewport.width())) / 2.0
            anchor_view_y = max(1.0, float(viewport.height())) / 2.0
            visual_zoom = float(getattr(doc, "continuous_zoom_visual", 0.0) or current_zoom)
            if visual_zoom <= 0:
                visual_zoom = current_zoom
            self._continuous_zoom_anchor_doc_x = (float(hbar.value()) + anchor_view_x) / max(0.0001, visual_zoom)
            self._continuous_zoom_anchor_doc_y = (float(vbar.value()) + anchor_view_y) / max(0.0001, visual_zoom)
            self._continuous_zoom_anchor_view_x = anchor_view_x
            self._continuous_zoom_anchor_view_y = anchor_view_y

            self._continuous_zoom_doc_id = id(doc)
            if bool(PDF_CONTINUOUS_ZOOM_IMMEDIATE_TARGET):
                # Responsiveness-first path: apply the target transform immediately
                # on the very first frame.  Keeping start==target prevents the
                # timer from stepping backward after an immediate target paint.
                animation_start_zoom = target_zoom
                first_visual_zoom = target_zoom
            else:
                animation_start_zoom = visual_zoom
                first_visual_zoom = visual_zoom
            self._continuous_zoom_start_zoom = float(animation_start_zoom)
            self._continuous_zoom_current_zoom = float(first_visual_zoom)
            self._continuous_zoom_target_zoom = target_zoom
            self._continuous_zoom_started_at = time.monotonic()
            doc.continuous_zoom_active = True
            doc.continuous_zoom_render_after_idle = True
            doc.smooth_zoom_placeholder_active = True
            doc.smooth_zoom_last_target = float(target_zoom)
            doc.zoom = float(target_zoom)

            # First frame is applied immediately.  With the reviewed speed path
            # enabled, this is already the target zoom, so rapid Ctrl+Wheel input
            # feels instant while exact tile rendering remains idle-debounced.
            self._apply_continuous_zoom_frame(doc, first_visual_zoom, status_text="확대/축소 전환 중 / 최종 타일 렌더링 대기")
            try:
                self._render_timer.stop()
                self._viewport_render_timer.stop()
            except Exception:
                pass
            if bool(PDF_CONTINUOUS_ZOOM_IMMEDIATE_TARGET):
                # The speed-first mode already paints the final scale above.
                # Starting a 60 FPS timer with start == target only repeated the
                # same transform and anchor callbacks until the duration ended.
                doc.continuous_zoom_active = False
                self._render_timer.start(max(40, int(PDF_SMOOTH_ZOOM_RENDER_DELAY_MS)))
                diag_event("continuous_zoom_exact_render_scheduled", doc=doc.file_name, target_zoom=float(target_zoom))
                return True
            if hasattr(self, "_continuous_zoom_timer"):
                self._continuous_zoom_timer.start(max(8, int(PDF_CONTINUOUS_ZOOM_FRAME_MS)))
            diag_event("continuous_zoom_start", doc=doc.file_name, current_zoom=float(current_zoom), visual_zoom=float(visual_zoom), target_zoom=float(target_zoom))
            return True
        except Exception as exc:
            diag_event("continuous_zoom_start_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            return False

    def _step_continuous_zoom(self) -> None:
        """Advance one smooth zoom frame and schedule exact tile render at idle."""
        doc = self.active_doc()
        try:
            if doc is None or id(doc) != int(getattr(self, "_continuous_zoom_doc_id", 0) or 0):
                if hasattr(self, "_continuous_zoom_timer"):
                    self._continuous_zoom_timer.stop()
                return
            start_zoom = float(getattr(self, "_continuous_zoom_start_zoom", 0.0) or 0.0)
            target_zoom = float(getattr(self, "_continuous_zoom_target_zoom", 0.0) or 0.0)
            if start_zoom <= 0 or target_zoom <= 0:
                self._finish_continuous_zoom(doc)
                return
            elapsed_ms = max(0.0, (time.monotonic() - float(getattr(self, "_continuous_zoom_started_at", time.monotonic()))) * 1000.0)
            duration_ms = max(40.0, float(PDF_CONTINUOUS_ZOOM_DURATION_MS))
            t = min(1.0, elapsed_ms / duration_ms)
            # Smoothstep easing: zero-ish acceleration at both ends without
            # over-shooting the target scale.
            eased = t * t * (3.0 - 2.0 * t)
            visual_zoom = start_zoom + (target_zoom - start_zoom) * eased
            self._continuous_zoom_current_zoom = float(visual_zoom)
            self._apply_continuous_zoom_frame(doc, visual_zoom, status_text="확대/축소 전환 중 / 최종 타일 렌더링 대기")
            diag_event("continuous_zoom_frame", doc=doc.file_name, visual_zoom=float(visual_zoom), target_zoom=float(target_zoom), t=float(t))
            if t >= 1.0:
                self._finish_continuous_zoom(doc)
        except Exception as exc:
            diag_event("continuous_zoom_step_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            try:
                if hasattr(self, "_continuous_zoom_timer"):
                    self._continuous_zoom_timer.stop()
            except Exception:
                pass
            if doc is not None:
                self.render_current_page(immediate=False)

    def _finish_continuous_zoom(self, doc: PdfWorkDocument) -> None:
        """Finish transform zoom and render one precise PDF tile after idle."""
        try:
            if hasattr(self, "_continuous_zoom_timer"):
                self._continuous_zoom_timer.stop()
            target_zoom = max(0.05, min(8.0, float(getattr(self, "_continuous_zoom_target_zoom", getattr(doc, "zoom", DEFAULT_ZOOM)) or DEFAULT_ZOOM)))
            doc.zoom = float(target_zoom)
            doc.continuous_zoom_visual = float(target_zoom)
            doc.continuous_zoom_active = False
            doc.smooth_zoom_placeholder_active = True
            doc.smooth_zoom_last_target = float(target_zoom)
            self._apply_continuous_zoom_frame(doc, target_zoom, status_text="최종 타일 렌더링 중...")
            try:
                self.statusBar().showMessage(f"확대/축소 {int(target_zoom * 100)}% / 최종 타일 렌더링 중...")
            except Exception:
                pass
            self._render_timer.stop()
            self._render_timer.start(max(40, int(PDF_SMOOTH_ZOOM_RENDER_DELAY_MS)))
            diag_event("continuous_zoom_finish", doc=doc.file_name, target_zoom=float(target_zoom))
        except Exception as exc:
            diag_event("continuous_zoom_finish_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            self.render_current_page(immediate=False)


    def _apply_standard_zoom_placeholder(self, doc: PdfWorkDocument, target_zoom: float) -> bool:
        """Scale the current ordinary-PDF pixmap during Ctrl+Wheel zoom.

        The expensive PyMuPDF rasterization is intentionally delayed until the
        wheel input is idle, so the UI feels continuous instead of stepping
        through full-resolution renders.  On-Map/heavy PDFs keep using the
        dedicated viewport-tile transform path.
        """
        try:
            if doc is None or is_onmap_or_heavy_confirmed(doc):
                return False
            if not bool(PDF_SMOOTH_ZOOM_ENABLED):
                return False
            label = self.viewer.page_label
            if not hasattr(label, "apply_standard_zoom_placeholder"):
                return False
            pixmap = label.pixmap() if hasattr(label, "pixmap") else None
            if pixmap is None or pixmap.isNull():
                return False
            render_zoom = 0.0
            try:
                if hasattr(label, "standard_render_zoom"):
                    render_zoom = float(label.standard_render_zoom())
            except Exception:
                render_zoom = 0.0
            if render_zoom <= 0:
                # Fall back to the previous document zoom if an older package did
                # not stamp the pixmap zoom yet.
                render_zoom = max(0.1, min(8.0, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM)))
            target_zoom = max(0.1, min(8.0, float(target_zoom)))
            scale = target_zoom / max(0.0001, render_zoom)
            canvas_width = max(1, int(round(float(pixmap.width()) * scale)))
            canvas_height = max(1, int(round(float(pixmap.height()) * scale)))

            viewport = self.viewer.scroll.viewport()
            hbar = self.viewer.scroll.horizontalScrollBar()
            vbar = self.viewer.scroll.verticalScrollBar()
            center_x = float(hbar.value()) + max(1.0, float(viewport.width())) / 2.0
            center_y = float(vbar.value()) + max(1.0, float(viewport.height())) / 2.0

            ok = bool(label.apply_standard_zoom_placeholder(
                scale,
                canvas_width,
                canvas_height,
                status_text="임시 확대/축소 미리보기 / 정밀 렌더링 대기",
            ))
            if not ok:
                return False

            def _restore_center() -> None:
                try:
                    hbar.setValue(max(0, int(round(center_x * scale - float(viewport.width()) / 2.0))))
                    vbar.setValue(max(0, int(round(center_y * scale - float(viewport.height()) / 2.0))))
                except Exception:
                    pass

            QTimer.singleShot(0, _restore_center)
            try:
                self.statusBar().showMessage(f"부드러운 확대/축소 미리보기 {int(target_zoom * 100)}% / 정밀 렌더링 대기")
            except Exception:
                pass
            diag_event(
                "standard_smooth_zoom_placeholder",
                doc=getattr(doc, "file_name", None),
                render_zoom=float(render_zoom),
                target_zoom=float(target_zoom),
                scale=float(scale),
                canvas_width=int(canvas_width),
                canvas_height=int(canvas_height),
            )
            return True
        except Exception as exc:
            diag_event("standard_smooth_zoom_placeholder_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            return False

    def _on_preview_viewport_changed(self, *_args) -> None:
        doc = self.active_doc()
        if doc is None or self._rendering:
            return
        if not self._viewport_preview_enabled(doc):
            return
        if bool(getattr(doc, "onmap_preview_dirty", False) or getattr(doc, "layer_preview_dirty", False)):
            return
        try:
            if bool(getattr(self.viewer.page_label, "_viewport_transient", False)):
                diag_event("viewport_scroll_ignored_during_smooth_zoom", doc=doc.file_name)
                return
            # In fit-page mode the rendered tile normally covers the entire logical
            # page.  Re-rendering on every scrollbar tick can make window moves or
            # page panning look like an application hang, even though the native
            # host is only doing redundant work.  Keep the current tile unless the
            # user explicitly enables fit-page pan re-rendering.
            if bool(getattr(doc, "fit_page", False)) and not bool(ONMAP_FITPAGE_PAN_RERENDER_ENABLED):
                if getattr(self.viewer.page_label, "_viewport_tile_pixmap", None) is not None:
                    diag_event("viewport_fitpage_pan_reuse", doc=doc.file_name, page_index=int(getattr(doc, "current_page", 0) or 0))
                    return
                delay = max(250, int(ONMAP_FITPAGE_PAN_RENDER_DELAY_MS))
                self._viewport_render_timer.stop()
                self._viewport_render_timer.start(delay)
                diag_event("viewport_fitpage_pan_delayed", doc=doc.file_name, delay_ms=int(delay))
                return
            if self._viewport_tile_covers_current_view(doc):
                low_res_active = bool(getattr(doc, "low_res_preview_active", False))
                worker_inflight = bool(getattr(doc, "worker_render_inflight", False))
                diag_event(
                    "viewport_scroll_reuse_skip",
                    doc=doc.file_name,
                    page_index=int(getattr(doc, "current_page", 0) or 0),
                    low_res_preview=bool(low_res_active),
                    worker_inflight=bool(worker_inflight),
                )
                if low_res_active and not worker_inflight:
                    self._schedule_high_res_replacement_after_idle(doc, reason="low_res_reuse_without_worker")
                return
            if bool(getattr(doc, "worker_render_inflight", False)):
                delay = max(250, int(ONMAP_VIEWPORT_RENDER_DELAY_MS) * 2)
                self._viewport_render_timer.stop()
                self._viewport_render_timer.start(delay)
                diag_event("viewport_scroll_delayed_worker_inflight", doc=doc.file_name, delay_ms=int(delay))
                return
            self._viewport_render_timer.stop()
            self._viewport_render_timer.start(max(120, int(ONMAP_VIEWPORT_RENDER_DELAY_MS)))
        except Exception:
            self.render_current_page(immediate=False)
