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

class PageRenderCoreOpsMixin:
    def _schedule_onmap_idle_gc(self, delay_ms: int = 1200) -> None:
        """Run only a young-generation collection after On-Map activity is idle.

        Full ``gc.collect()`` calls on the Qt GUI thread caused visible stalls after
        layer commits and large tile replacement.  Memory reclamation is now
        coalesced and deferred; active renders, worker requests, and OCG commits
        postpone the collection automatically.
        """
        try:
            timer = getattr(self, "_onmap_idle_gc_timer", None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                setattr(self, "_onmap_idle_gc_timer", timer)

                def _collect_when_idle() -> None:
                    try:
                        docs = list(getattr(self, "work_docs", []) or [])
                        busy = bool(getattr(self, "_rendering", False)) or any(
                            bool(getattr(item, "worker_render_inflight", False))
                            or bool(getattr(item, "layer_apply_in_progress", False))
                            or bool(getattr(item, "auto_layer_preview_in_progress", False))
                            for item in docs
                        )
                        if busy:
                            timer.start(900)
                            return
                        collected = int(gc.collect(0))
                        diag_event("onmap_idle_gc", collected=collected, generation=0)
                    except Exception as exc:
                        diag_event("onmap_idle_gc_failed", error=str(exc))

                timer.timeout.connect(_collect_when_idle)
            timer.stop()
            timer.start(max(400, int(delay_ms)))
        except Exception:
            pass

    def render_current_page(self, immediate: bool = False) -> None:
        doc = self.active_doc()
        manual_layer = bool(is_onmap_or_heavy_confirmed(doc))
        if manual_layer:
            # 대용량 레이어 PDF는 레이어 조작과 실제 페이지 래스터화를 분리한다.
            if bool(getattr(doc, "onmap_preview_dirty", False) or getattr(doc, "layer_preview_dirty", False)) and not immediate:
                try:
                    label = pdf_fast_path_label(doc)
                    auto_preview = bool(hasattr(self, "_onmap_auto_preview_enabled") and self._onmap_auto_preview_enabled(doc))
                    message = (
                        f"{label} 레이어 변경됨 / 자동 반영 대기"
                        if auto_preview
                        else f"{label} 레이어 변경됨 / 미리보기 갱신 필요"
                    )
                    page_label = self.viewer.page_label
                    # Preserve the current map while a layer transaction is pending.
                    # QLabel.setText() clears its pixmap and changes the full logical
                    # page size, creating unnecessary scrollbar/render events.
                    if getattr(page_label, "_viewport_tile_pixmap", None) is not None:
                        page_label._viewport_status_text = message
                        page_label.update()
                    else:
                        current_pixmap = page_label.pixmap()
                        if current_pixmap is not None and not current_pixmap.isNull():
                            page_label.setToolTip(message)
                            page_label.update()
                        else:
                            detail = "잠시 후 자동으로 화면에 반영합니다." if auto_preview else "[미리보기 갱신]을 눌러 화면에 반영하세요."
                            page_label.setText(f"{label} 레이어 상태가 변경되었습니다.\n{detail}")
                            page_label.adjustSize()
                    self.statusBar().showMessage(message)
                except Exception:
                    pass
                return
            self._render_timer.stop()
            self._render_timer.start(ONMAP_RERENDER_DELAY_MS if immediate else ONMAP_RENDER_DELAY_MS)
            return
        if immediate:
            self._render_timer.stop()
            self._do_render_current_page()
        else:
            self._render_timer.start(150)  # 150ms 딜레이 후 렌더링

    def _adaptive_page_grid_shape(
        self, doc: PdfWorkDocument, viewport_width: int, viewport_height: int
    ) -> tuple[int, int]:
        """Derive an automatic N-up grid from zoom and available viewport size.

        The default fit-width / fit-page modes intentionally remain one page.
        Once the user manually zooms out, more pages are placed side by side and
        in rows without requiring a separate two-page or custom-N-up command.
        On-Map and heavy layered documents stay single-page for render safety.
        """
        if bool(getattr(doc, "fit_width", False) or getattr(doc, "fit_page", False)):
            return 1, 1
        if is_onmap_or_heavy_confirmed(doc) or doc.page_count <= 1:
            return 1, 1
        try:
            page = doc.doc.load_page(max(0, min(doc.current_page, doc.page_count - 1)))
            page_width = max(1.0, float(page.rect.width) * float(doc.zoom))
            page_height = max(1.0, float(page.rect.height) * float(doc.zoom))
        except Exception:
            return 1, 1
        cols = max(1, int((max(1, viewport_width) + PAGE_GAP) // (page_width + PAGE_GAP)))
        rows = max(1, int((max(1, viewport_height) + PAGE_GAP) // (page_height + PAGE_GAP)))
        # Grid capacity is a property of zoom + viewport, not of how many pages
        # happen to remain after the current page.  Basing it on the remaining
        # count shrank a two-page view to one page at the final partial group,
        # which then broke symmetric wheel navigation on the way back.
        cols = min(12, cols, max(1, doc.page_count))
        rows = min(8, rows)
        total_pages = max(1, doc.page_count)
        while cols * rows > total_pages and rows > 1:
            rows -= 1
        return max(1, cols), max(1, rows)

    def _render_page_rows(self, pages: list[fitz.Page], columns: int = 1) -> list[list[fitz.Page]]:
        cols = max(1, min(int(columns or 1), max(1, len(pages))))
        return [pages[i:i + cols] for i in range(0, len(pages), cols)]

    def _render_page_row_metrics(self, rows: list[list[fitz.Page]]) -> tuple[list[float], list[float], float, float]:
        row_widths: list[float] = []
        row_heights: list[float] = []
        for row in rows:
            if not row:
                continue
            row_width = sum(float(page.rect.width) for page in row)
            row_height = max(float(page.rect.height) for page in row)
            row_widths.append(row_width)
            row_heights.append(row_height)
        total_width = max(row_widths) if row_widths else 1.0
        total_height = sum(row_heights)
        return row_widths, row_heights, max(1.0, total_width), max(1.0, total_height)

    def _do_render_current_page(self) -> None:
        if self._rendering:
            self._render_pending = True
            diag_event("render_skip_pending", doc=getattr(self.active_doc(), "file_name", None))
            return
        self._rendering = True
        diag_event("render_begin", doc=getattr(self.active_doc(), "file_name", None), onmap=bool(getattr(self.active_doc(), "onmap_mode", False)) if self.active_doc() else False)
        doc = self.active_doc()
        if doc is None or doc.page_count == 0:
            self.viewer.set_empty()
            diag_event("render_finally", doc=getattr(doc, "file_name", None), pending=bool(self._render_pending), onmap=bool(getattr(doc, "onmap_mode", False)) if doc else False)
            self._rendering = False
            return
        if hasattr(self.viewer, "set_document_present"):
            self.viewer.set_document_present(True)
        doc.current_page = max(0, min(doc.current_page, doc.page_count - 1))
        try:
            viewport_width = max(400, self.viewer.scroll.viewport().width() - 34)
            viewport_height = max(300, self.viewer.scroll.viewport().height() - 34)
            grid_columns, grid_rows = self._adaptive_page_grid_shape(doc, viewport_width, viewport_height)
            doc.auto_grid_columns = grid_columns
            doc.auto_grid_rows = grid_rows
            doc.pages_per_view = max(1, grid_columns * grid_rows)
            page_indexes = list(range(doc.current_page, min(doc.page_count, doc.current_page + doc.pages_per_view)))
            pages = [doc.doc.load_page(i) for i in page_indexes]
            page_rows = self._render_page_rows(pages, grid_columns)
            row_widths_pt, row_heights_pt, layout_width_pt, layout_height_pt = self._render_page_row_metrics(page_rows)
            row_gap_px = [PAGE_GAP * max(0, len(row) - 1) for row in page_rows]
            width_zoom_candidates = [
                max(0.01, (viewport_width - gap_px) / max(1.0, row_width))
                for row_width, gap_px in zip(row_widths_pt, row_gap_px)
            ] or [1.0]
            height_gap_px = PAGE_GAP * max(0, len(page_rows) - 1)

            if doc.fit_page:
                width_zoom = min(width_zoom_candidates)
                height_zoom = max(0.01, (viewport_height - height_gap_px) / max(1.0, layout_height_pt))
                doc.zoom = max(0.1, min(width_zoom, height_zoom))
            elif doc.fit_width:
                doc.zoom = max(0.1, min(width_zoom_candidates))
            else:
                doc.zoom = max(0.1, min(8.0, doc.zoom))

            if self._viewport_preview_enabled(doc, pages):
                diag_event("viewport_preview_selected", doc=doc.file_name, pages=page_indexes, zoom=float(doc.zoom))
                if self._render_viewport_tile_preview(doc, pages[0], page_indexes[0]):
                    self.statusBar().showMessage("온맵 뷰포트 미리보기 완료 / 이미지 추출은 별도 고품질 렌더링")
                    self._finalize_page_status_after_render(doc, page_indexes)
                    return
                diag_event("viewport_preview_fallback_full", doc=doc.file_name, pages=page_indexes, zoom=float(doc.zoom))

            if is_onmap_or_heavy_confirmed(doc):
                # Release the previous large pixmap before the next heavy layered render.
                try:
                    if hasattr(self.viewer.page_label, "clear_viewport_tile"):
                        self.viewer.page_label.clear_viewport_tile()
                    self.viewer.page_label.clear()
                    label = pdf_fast_path_label(doc)
                    self.viewer.page_label.setText(f"{label} 미리보기를 갱신하는 중입니다...\n대용량 파일이라 몇 초 걸릴 수 있습니다.")
                    self.viewer.page_label.adjustSize()
                    self.statusBar().showMessage(f"{label} 렌더링 중...")
                    QApplication.processEvents()
                    self._rendered_pixmap = None
                    self._schedule_onmap_idle_gc()
                except Exception:
                    pass

            diag_event("render_pages_loaded", doc=doc.file_name, pages=page_indexes, zoom=float(doc.zoom), onmap=bool(getattr(doc, "onmap_mode", False)))
            rendered_items = []
            for page_index, page in zip(page_indexes, pages):
                image = self._page_to_image(page, doc.zoom, doc, page_index)
                rendered_items.append((page_index, page, image))

            rendered_rows = []
            offset = 0
            for row in page_rows:
                row_items = rendered_items[offset:offset + len(row)]
                offset += len(row)
                if row_items:
                    rendered_rows.append(row_items)
            row_widths_px = [sum(item[2].width() for item in row) + PAGE_GAP * max(0, len(row) - 1) for row in rendered_rows]
            row_heights_px = [max(item[2].height() for item in row) for row in rendered_rows]
            canvas_width = max(row_widths_px) if row_widths_px else 1
            canvas_height = sum(row_heights_px) + PAGE_GAP * max(0, len(row_heights_px) - 1)
            if getattr(doc, "onmap_mode", False):
                cap_for_canvas = max(ONMAP_MAX_PREVIEW_PIXELS, int(getattr(doc, "layer_preview_last_cap_pixels", 0) or 0))
                if canvas_width * canvas_height > cap_for_canvas * 2:
                    raise MemoryError("온맵 미리보기 이미지가 너무 큽니다. 확대율을 낮춘 뒤 다시 시도하세요.")
            if getattr(doc, "heavy_layer_mode", False):
                cap_for_canvas = max(HEAVY_LAYER_MAX_PREVIEW_PIXELS, int(getattr(doc, "layer_preview_last_cap_pixels", 0) or 0))
                if canvas_width * canvas_height > cap_for_canvas * 2:
                    raise MemoryError("대용량 레이어 PDF 미리보기 이미지가 너무 큽니다. 확대율을 낮춘 뒤 다시 시도하세요.")
            canvas = QPixmap(max(1, canvas_width), max(1, canvas_height))
            canvas.fill(QColor(255, 255, 255))
            painter = QPainter(canvas)
            try:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            except Exception:
                pass
            self._render_layout = []
            y_cursor = 0
            for row_idx, row_items in enumerate(rendered_rows):
                row_width = row_widths_px[row_idx]
                row_height = row_heights_px[row_idx]
                x_cursor = max(0, (canvas_width - row_width) // 2)
                for page_index, page, image in row_items:
                    x = int(x_cursor)
                    y = int(y_cursor + max(0, (row_height - image.height()) // 2))
                    painter.drawPixmap(x, y, QPixmap.fromImage(image))
                    effective_zoom_x = image.width() / max(1.0, float(page.rect.width))
                    effective_zoom_y = image.height() / max(1.0, float(page.rect.height))
                    effective_zoom = min(effective_zoom_x, effective_zoom_y)
                    layout_info = {
                        "page_index": page_index,
                        "x": x,
                        "y": y,
                        "width": image.width(),
                        "height": image.height(),
                        "zoom": effective_zoom,
                        "page_width": page.rect.width,
                        "page_height": page.rect.height,
                        "grid_row": row_idx,
                    }
                    self._render_layout.append(layout_info)

                    if (
                        self._selected_insert_highlight
                        and self._selected_insert_highlight.get("doc_id") == id(doc)
                        and self._selected_insert_highlight.get("page_index") == page_index
                    ):
                        rect = self._selected_insert_highlight.get("rect")
                        if rect is not None:
                            display_rect = self._page_rect_to_display_rect(page, fitz.Rect(rect))
                            zoom = max(0.0001, float(layout_info["zoom"]))
                            hx0 = x + display_rect.x0 * zoom
                            hy0 = y + display_rect.y0 * zoom
                            hx1 = x + display_rect.x1 * zoom
                            hy1 = y + display_rect.y1 * zoom
                            painter.setPen(QPen(QColor(255, 0, 0), 3))
                            painter.drawRect(int(hx0), int(hy0), max(1, int(hx1 - hx0)), max(1, int(hy1 - hy0)))

                    x_cursor += image.width() + PAGE_GAP
                y_cursor += row_height + PAGE_GAP
            painter.end()

            diag_event("render_canvas_ready", doc=doc.file_name, width=int(canvas_width), height=int(canvas_height), onmap=bool(getattr(doc, "onmap_mode", False)))
            self._rendered_pixmap = canvas
            if hasattr(self.viewer.page_label, "clear_viewport_tile"):
                self.viewer.page_label.clear_viewport_tile()
            self.viewer.page_label.setText("")
            self.viewer.page_label.setPixmap(canvas)
            try:
                if hasattr(self.viewer.page_label, "set_standard_render_zoom"):
                    self.viewer.page_label.set_standard_render_zoom(float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM))
            except Exception:
                pass
            self.viewer.page_label.adjustSize()
            self._finalize_page_status_after_render(doc, page_indexes)
        except Exception as exc:
            logging.exception("render failed: %s", exc)
            diag_event("render_exception", doc=getattr(doc, "file_name", None), error=str(exc), onmap=bool(getattr(doc, "onmap_mode", False)) if doc else False)
            if is_onmap_or_heavy_confirmed(doc):
                # 대용량 레이어 렌더링 실패는 앱 종료로 이어지지 않게 화면 안내로 복귀한다.
                label = pdf_fast_path_label(doc)
                self.viewer.page_label.setPixmap(QPixmap())
                self.viewer.page_label.setText(f"{label} 미리보기 렌더링을 완료하지 못했습니다.\n레이어를 덜 선택하거나 확대율을 낮춘 뒤 다시 시도하세요.")
                self.viewer.page_label.adjustSize()
                try:
                    doc.onmap_last_preview_error = str(exc)
                    doc.onmap_preview_dirty = True
                    doc.layer_preview_dirty = True
                    if hasattr(self, "_schedule_layer_panel_refresh"):
                        self._schedule_layer_panel_refresh(180)
                    else:
                        QTimer.singleShot(180, self.refresh_layer_panel)
                except Exception:
                    pass
                self.statusBar().showMessage("대용량 레이어 렌더링 실패: 확대율 또는 레이어 수를 줄여주세요.")
            else:
                QMessageBox.critical(self, "렌더링 실패", str(exc))
        finally:
            diag_event("render_finally", doc=getattr(doc, "file_name", None), pending=bool(self._render_pending), onmap=bool(getattr(doc, "onmap_mode", False)) if doc else False)
            self._rendering = False
            if is_onmap_or_heavy_confirmed(doc):
                try:
                    doc.layer_preview_sharp_next_render = False
                except Exception:
                    pass
                self._schedule_onmap_idle_gc()
            if self._render_pending:
                self._render_pending = False
                delay = ONMAP_RERENDER_DELAY_MS if is_onmap_or_heavy_confirmed(doc) else 50
                self._render_timer.start(delay)

    def resizeEvent(self, event):  # type: ignore[override]
        super().resizeEvent(event)
        doc = self.active_doc()
        if doc is not None and (doc.fit_width or doc.fit_page):
            if is_onmap_or_heavy_confirmed(doc):
                # Window move/resize can emit a burst of resize events.  For large
                # map PDFs, schedule one settled render instead of repeatedly
                # restarting the native tile pipeline while the OS is moving the
                # window frame.
                try:
                    self._render_timer.stop()
                    self._render_timer.start(max(250, int(ONMAP_RESIZE_RENDER_DELAY_MS)))
                    diag_event("onmap_resize_render_deferred", doc=doc.file_name, delay_ms=int(ONMAP_RESIZE_RENDER_DELAY_MS))
                    return
                except Exception:
                    pass
            self.render_current_page(immediate=False) # 리사이즈 중에도 Debounce
