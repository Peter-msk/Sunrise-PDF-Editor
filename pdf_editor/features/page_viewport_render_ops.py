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

class PageViewportRenderOpsMixin:
    def _viewport_preview_enabled(self, doc: PdfWorkDocument | None, pages: list[fitz.Page] | None = None) -> bool:
        if doc is None:
            return False
        if not is_viewport_tile_allowed(doc):
            return False
        if not bool(ONMAP_VIEWPORT_RENDER_ENABLED):
            return False
        # The viewport renderer is designed around one large map/page.  Multi-page
        # spread preview still uses the baseline canvas path.
        if int(getattr(doc, "pages_per_view", 1) or 1) != 1:
            return False
        try:
            if pages and len(pages) != 1:
                return False
        except Exception:
            pass
        # For very small fit-page previews a full low-resolution render is fine
        # and gives the user a complete overview.
        try:
            if float(getattr(doc, "zoom", 0.0) or 0.0) < float(ONMAP_VIEWPORT_RENDER_MIN_ZOOM):
                return False
        except Exception:
            pass
        return True

    def _current_viewport_rect_px(self, canvas_width: int, canvas_height: int) -> tuple[int, int, int, int]:
        viewport = self.viewer.scroll.viewport()
        hbar = self.viewer.scroll.horizontalScrollBar()
        vbar = self.viewer.scroll.verticalScrollBar()
        return viewport_geometry.current_viewport_rect_from_scroll(
            h_value=int(hbar.value()),
            v_value=int(vbar.value()),
            viewport_width=int(viewport.width()),
            viewport_height=int(viewport.height()),
            canvas_width=int(canvas_width),
            canvas_height=int(canvas_height),
        )

    def _expanded_tile_rect_px(self, visible_rect: tuple[int, int, int, int], canvas_width: int, canvas_height: int, doc: PdfWorkDocument | None = None) -> tuple[int, int, int, int]:
        interactive_cap = None
        try:
            interactive_cap = int(ONMAP_NATIVE_INTERACTIVE_TILE_MAX_PIXELS)
        except Exception:
            interactive_cap = None
        return viewport_geometry.expanded_tile_rect_px(
            visible_rect,
            canvas_width,
            canvas_height,
            margin_px=int(ONMAP_VIEWPORT_TILE_MARGIN_PX),
            max_pixels=int(ONMAP_VIEWPORT_TILE_MAX_PIXELS),
            native_render_profile=str(ONMAP_NATIVE_RENDER_PROFILE),
            interactive_max_pixels=interactive_cap,
            tile_pyramid_enabled=bool(ONMAP_TILE_PYRAMID_ENABLED and (str(ONMAP_TILE_PYRAMID_MODE) not in {"auto", "safe"} or bool(getattr(doc, "onmap_vector_ocg_heavy", False)))),
            tile_pyramid_grid_px=int(ONMAP_TILE_PYRAMID_TILE_PX),
            diag_callback=diag_event,
        )

    def _rect_contains(self, outer: tuple[int, int, int, int] | None, inner: tuple[int, int, int, int]) -> bool:
        return viewport_geometry.rect_contains(outer, inner)

    def _viewport_reuse_scope(self, doc: PdfWorkDocument, page_index: int) -> str:
        layer_hash = getattr(doc, "layer_state_hash", "") or f"g{getattr(doc, 'render_generation', 0)}"
        return viewport_geometry.viewport_reuse_scope(
            doc_key=self._onmap_document_cache_key(doc),
            page_index=int(page_index),
            layer_hash=str(layer_hash),
        )

    def _viewport_layer_key(self, doc: PdfWorkDocument, page_index: int, zoom: float, canvas_width: int, canvas_height: int) -> str:
        layer_hash = getattr(doc, "layer_state_hash", "") or f"g{getattr(doc, 'render_generation', 0)}"
        return viewport_geometry.viewport_layer_key(
            doc_key=self._onmap_document_cache_key(doc),
            page_index=page_index,
            zoom=zoom,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            layer_hash=str(layer_hash),
        )

    def _render_viewport_tile_preview(self, doc: PdfWorkDocument, page: fitz.Page, page_index: int) -> bool:
        """Render only the visible On-Map viewport plus a guard margin.

        This is not the high-quality export path.  It is a preview-only path that
        makes panning/zooming more like a dedicated PDF viewer: the QLabel keeps
        the full logical page size for scrollbars, while only a viewport tile is
        rasterized and painted at its page offset.
        """
        try:
            if not is_viewport_tile_allowed(doc):
                diag_event("viewport_tile_preview_guard_blocked", doc=getattr(doc, "file_name", None), profile=str(getattr(doc, "document_profile", "") or ""), standard_guard=bool(is_standard_pdf_guarded(doc)))
                return False
            zoom = max(0.05, min(8.0, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM)))
            canvas_width = max(1, int(float(page.rect.width) * zoom))
            canvas_height = max(1, int(float(page.rect.height) * zoom))
            visible = self._current_viewport_rect_px(canvas_width, canvas_height)
            tile_rect = self._expanded_tile_rect_px(visible, canvas_width, canvas_height, doc)
            base_key = self._viewport_layer_key(doc, page_index, zoom, canvas_width, canvas_height)

            label = self.viewer.page_label
            existing_key = str(getattr(doc, "viewport_tile_key", "") or "")
            existing_rect = getattr(doc, "viewport_tile_rect", None)
            existing_pixmap = getattr(label, "_viewport_tile_pixmap", None)
            if existing_key == base_key and existing_pixmap is not None and self._rect_contains(existing_rect, visible):
                diag_event("viewport_tile_reuse", doc=doc.file_name, page_index=int(page_index), visible=str(visible), tile=str(existing_rect), zoom=float(zoom))
                return True

            low_res_existing = bool(
                ONMAP_LOW_RES_PREVIEW_REUSE_ENABLED
                and existing_key == f"{base_key}|lowres"
                and existing_pixmap is not None
                and self._rect_contains(existing_rect, visible)
                and bool(getattr(doc, "low_res_preview_active", False))
            )

            if self._try_apply_cached_viewport_tile(doc, page_index, zoom, canvas_width, canvas_height, tile_rect, base_key):
                return True

            near_zoom_applied = self._try_apply_near_zoom_viewport_placeholder(
                doc, page_index, zoom, canvas_width, canvas_height, visible, base_key
            )

            if low_res_existing:
                low_res_applied = True
                diag_event("onmap_low_res_preview_reuse_for_highres", doc=doc.file_name, page_index=int(page_index), visible=str(visible), tile=str(existing_rect), zoom=float(zoom))
            elif near_zoom_applied:
                low_res_applied = True
            else:
                low_res_applied = self._try_apply_low_res_viewport_preview(doc, page, page_index, zoom, canvas_width, canvas_height, tile_rect, base_key)

            if self._submit_worker_viewport_tile(doc, page_index, zoom, canvas_width, canvas_height, visible, tile_rect, base_key):
                diag_event("viewport_tile_worker_path", doc=doc.file_name, page_index=int(page_index), visible=str(visible), tile=str(tile_rect), zoom=float(zoom), low_res_preview=bool(low_res_applied))
                return True

            if low_res_applied:
                diag_event("onmap_low_res_preview_waiting_without_worker", doc=doc.file_name, page_index=int(page_index), zoom=float(zoom))
                return True

            native_required = bool(
                is_onmap_document(doc)
                and ONMAP_NATIVE_HOST_RUNTIME_REQUIRED
                and not ONMAP_ALLOW_SLOW_PYTHON_ONMAP_FALLBACK
            )
            if native_required:
                # Fail closed: a missing/failed native path must never fall through
                # to PyMuPDF get_pixmap() on the Qt GUI thread.  That synchronous
                # raster was the direct cause of slow zoom, stale layer previews,
                # and Windows "응답 없음" on large On-Map pages.
                try:
                    doc.worker_render_inflight = False
                    doc.onmap_preview_dirty = True
                    doc.layer_preview_dirty = True
                    doc.onmap_last_preview_error = "Native viewport renderer unavailable; synchronous Python fallback blocked"
                    doc.layer_preview_reason = "Native 렌더러 복구 대기"
                except Exception:
                    pass
                try:
                    if getattr(label, "_viewport_tile_pixmap", None) is None:
                        label.setText(
                            "온맵 Native 렌더러를 준비하지 못했습니다.\n"
                            "느린 동기식 Python 렌더링은 응답없음 방지를 위해 차단했습니다."
                        )
                        label.setMinimumSize(int(canvas_width), int(canvas_height))
                        label.adjustSize()
                    else:
                        label._viewport_status_text = "Native 렌더러 복구 대기 / 기존 타일 유지"
                        label.update()
                    self.statusBar().showMessage("온맵 Native 렌더러 복구 대기 / 동기식 fallback 차단", 5000)
                except Exception:
                    pass
                diag_event(
                    "onmap_sync_fallback_blocked",
                    doc=doc.file_name,
                    page_index=int(page_index),
                    zoom=float(zoom),
                    tile=str(tile_rect),
                    worker_failed=bool(getattr(doc, "_worker_render_failed", False)),
                )
                self._schedule_onmap_native_retry(doc)
                return True

            tx0, ty0, tx1, ty1 = tile_rect
            clip = fitz.Rect(float(tx0) / zoom, float(ty0) / zoom, float(tx1) / zoom, float(ty1) / zoom)
            diag_event(
                "viewport_tile_render_begin",
                doc=doc.file_name,
                page_index=int(page_index),
                zoom=float(zoom),
                canvas_width=int(canvas_width),
                canvas_height=int(canvas_height),
                visible=str(visible),
                tile=str(tile_rect),
                clip=str(clip),
            )
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, alpha=False)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            try:
                del pix
            except Exception:
                pass
            pixmap = QPixmap.fromImage(image)
            label.set_viewport_tile(
                pixmap,
                tx0,
                ty0,
                canvas_width,
                canvas_height,
                status_text="",
            )
            self._store_viewport_tile_cache(doc, base_key, pixmap, tile_rect, canvas_width, canvas_height, page_index, zoom, {"source": "sync_fallback"})
            self._rendered_pixmap = None
            self._render_layout = [{
                "page_index": int(page_index),
                "x": 0,
                "y": 0,
                "width": int(canvas_width),
                "height": int(canvas_height),
                "zoom": float(zoom),
                "page_width": float(page.rect.width),
                "page_height": float(page.rect.height),
                "viewport_tile": True,
                "tile_rect": tile_rect,
            }]
            doc.viewport_tile_key = base_key
            try:
                doc.low_res_preview_active = False
            except Exception:
                pass
            doc.viewport_tile_rect = tile_rect
            doc.viewport_tile_page_index = int(page_index)
            doc.viewport_tile_zoom = float(zoom)
            try:
                doc.smooth_zoom_placeholder_active = False
                doc.smooth_zoom_last_target = 0.0
                doc.continuous_zoom_active = False
                doc.continuous_zoom_visual = float(zoom)
                doc.continuous_zoom_render_after_idle = False
            except Exception:
                pass
            try:
                doc.layer_preview_last_effective_dpi = int(round(float(zoom) * 72.0))
                doc.layer_preview_last_cap_pixels = int(ONMAP_VIEWPORT_TILE_MAX_PIXELS)
            except Exception:
                pass
            diag_event(
                "viewport_tile_render_done",
                doc=doc.file_name,
                page_index=int(page_index),
                width=int(image.width()),
                height=int(image.height()),
                tile_pixels=int(image.width() * image.height()),
                effective_dpi=int(round(float(zoom) * 72.0)),
            )
            return True
        except Exception as exc:
            logging.exception("viewport tile render failed: %s", exc)
            diag_event("viewport_tile_render_failed", doc=getattr(doc, "file_name", None), page_index=int(page_index), error=str(exc))
            return False

    def _schedule_onmap_native_retry(self, doc: PdfWorkDocument, delay_ms: int = 700) -> None:
        """Coalesce one native renderer recovery attempt without a retry storm."""
        try:
            now = time.monotonic()
            last = float(getattr(doc, "native_retry_last_scheduled", 0.0) or 0.0)
            if bool(getattr(doc, "native_retry_pending", False)) or now - last < 1.5:
                return
            doc.native_retry_pending = True
            doc.native_retry_last_scheduled = now

            def _retry(wd=doc) -> None:
                try:
                    wd.native_retry_pending = False
                    if self.active_doc() is not wd:
                        return
                    if bool(getattr(wd, "worker_render_inflight", False)):
                        return
                    if bool(getattr(wd, "_worker_render_failed", False)):
                        return
                    ensure = getattr(self, "_ensure_onmap_render_worker", None)
                    if callable(ensure) and bool(ensure()):
                        diag_event("onmap_native_retry", doc=wd.file_name)
                        self.render_current_page(immediate=True)
                except Exception as exc:
                    diag_event("onmap_native_retry_failed", doc=getattr(wd, "file_name", None), error=str(exc))

            QTimer.singleShot(max(300, int(delay_ms)), _retry)
        except Exception:
            pass

    def _finalize_page_status_after_render(self, doc: PdfWorkDocument, page_indexes: list[int]) -> None:
        end_page = page_indexes[-1] + 1
        if len(page_indexes) > 1:
            page_text = f"현재 페이지: {doc.current_page + 1}-{end_page} / 전체 페이지: {doc.page_count}"
        else:
            page_text = f"현재 페이지: {doc.current_page + 1} / 전체 페이지: {doc.page_count}"
        self.page_status.setText(page_text)
        self.page_jump_spin.blockSignals(True)
        try:
            self.page_jump_spin.setRange(1, max(1, doc.page_count))
            self.page_jump_spin.setValue(doc.current_page + 1)
            self.page_jump_spin.setEnabled(True)
            self.page_jump_button.setEnabled(True)
        finally:
            self.page_jump_spin.blockSignals(False)
        self._sync_zoom_percent_control(doc)
        self.page_list.blockSignals(True)
        try:
            current_index = self.page_list.model().index(doc.current_page, 0)
            self.page_list.selectionModel().setCurrentIndex(
                current_index,
                QItemSelectionModel.SelectionFlag.NoUpdate,
            )
        finally:
            self.page_list.blockSignals(False)
        if is_onmap_or_heavy_confirmed(doc):
            try:
                doc.onmap_preview_dirty = False
                doc.layer_preview_dirty = False
                doc.layer_preview_reason = ""
                doc.onmap_last_preview_error = ""
                if hasattr(self, "_schedule_layer_panel_refresh"):
                    self._schedule_layer_panel_refresh(180)
                else:
                    QTimer.singleShot(180, self.refresh_layer_panel)
            except Exception:
                pass
        self.update_info_panel()

    def _viewport_tile_covers_current_view(self, doc: PdfWorkDocument) -> bool:
        """Return True when the already-painted tile fully covers the viewport.

        This avoids entering the full render pipeline on every scrollbar tick.
        Dedicated viewers feel smooth mainly because they reuse the visible tile
        while the user is still inside the guard rectangle.
        """
        try:
            if doc is None or int(getattr(doc, "pages_per_view", 1) or 1) != 1:
                return False
            label = self.viewer.page_label
            if bool(getattr(label, "_viewport_transient", False)):
                return False
            if getattr(label, "_viewport_tile_pixmap", None) is None:
                return False
            page_index = int(getattr(doc, "current_page", 0) or 0)
            page_w, page_h = self._page_size_for_doc(doc, page_index)
            zoom = max(0.05, min(8.0, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM)))
            canvas_width = max(1, int(float(page_w) * zoom))
            canvas_height = max(1, int(float(page_h) * zoom))
            visible = self._current_viewport_rect_px(canvas_width, canvas_height)
            base_key = self._viewport_layer_key(doc, page_index, zoom, canvas_width, canvas_height)
            current_key = str(getattr(doc, "viewport_tile_key", "") or "")
            if current_key != base_key:
                low_res_ok = bool(ONMAP_LOW_RES_PREVIEW_REUSE_ENABLED and getattr(doc, "low_res_preview_active", False) and current_key == f"{base_key}|lowres")
                if not low_res_ok:
                    return False
            return self._rect_contains(getattr(doc, "viewport_tile_rect", None), visible)
        except Exception:
            return False
