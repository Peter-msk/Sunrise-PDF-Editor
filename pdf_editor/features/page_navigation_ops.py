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

class PageNavigationOpsMixin:
    def _sync_zoom_percent_control(self, doc: PdfWorkDocument | None = None) -> None:
        """Synchronize the user-editable zoom percent field with the active document."""
        spin = getattr(self, "zoom_percent_spin", None)
        button = getattr(self, "zoom_percent_button", None)
        if spin is None:
            return
        try:
            spin.blockSignals(True)
            if doc is None:
                spin.setRange(float(PDF_MIN_ZOOM_PERCENT), float(PDF_MAX_ZOOM_PERCENT))
                spin.setValue(max(float(PDF_MIN_ZOOM_PERCENT), min(float(PDF_MAX_ZOOM_PERCENT), DEFAULT_ZOOM * 100.0)))
                spin.setEnabled(False)
                if button is not None:
                    button.setEnabled(False)
                return
            spin.setRange(float(PDF_MIN_ZOOM_PERCENT), float(PDF_MAX_ZOOM_PERCENT))
            current_percent = max(float(PDF_MIN_ZOOM_PERCENT), min(float(PDF_MAX_ZOOM_PERCENT), float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM) * 100.0))
            spin.setValue(round(current_percent, 1))
            spin.setEnabled(True)
            if button is not None:
                button.setEnabled(True)
        except Exception:
            pass
        finally:
            try:
                spin.blockSignals(False)
            except Exception:
                pass

    def zoom_percent_dialog(self) -> None:
        """Prompt for an exact zoom percentage such as 75, 125, 175.5, or 300."""
        doc = self.active_doc()
        if doc is None:
            return
        current = max(float(PDF_MIN_ZOOM_PERCENT), min(float(PDF_MAX_ZOOM_PERCENT), float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM) * 100.0))
        value, ok = QInputDialog.getDouble(
            self,
            "배율 입력",
            f"확대율을 직접 입력하세요.\n범위: {float(PDF_MIN_ZOOM_PERCENT):.0f}% ~ {float(PDF_MAX_ZOOM_PERCENT):.0f}%",
            value=float(round(current, 1)),
            minValue=float(PDF_MIN_ZOOM_PERCENT),
            maxValue=float(PDF_MAX_ZOOM_PERCENT),
            decimals=1,
        )
        if not ok:
            return
        self.set_zoom_percent(float(value), source="dialog")

    def set_zoom_percent_from_left_panel(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        spin = getattr(self, "zoom_percent_spin", None)
        if spin is None or not spin.isEnabled():
            return
        try:
            self.set_zoom_percent(float(spin.value()), source="left_panel")
        except Exception:
            pass

    def set_zoom_percent(self, percent: float, source: str = "manual") -> None:
        """Apply an exact user-supplied zoom percent while preserving smooth map zoom."""
        doc = self.active_doc()
        if doc is None:
            return
        try:
            target_percent = max(float(PDF_MIN_ZOOM_PERCENT), min(float(PDF_MAX_ZOOM_PERCENT), float(percent)))
            target_zoom = max(0.1, min(8.0, target_percent / 100.0))
            old_zoom = max(0.1, min(8.0, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM)))
            was_auto_fit = bool(getattr(doc, "fit_width", False) or getattr(doc, "fit_page", False))
            if (abs(target_zoom - old_zoom) < 0.0005
                    and not bool(getattr(doc, "continuous_zoom_active", False))
                    and not was_auto_fit):
                self._sync_zoom_percent_control(doc)
                return

            # A manual percent always exits auto-fit, even when today's
            # viewport happens to calculate the exact same numeric zoom.
            doc.fit_width = False
            doc.fit_page = False
            manual_layer = bool(is_onmap_or_heavy_confirmed(doc))

            # If a continuous zoom is already running, retarget from the current
            # visual scale.  Otherwise use the current document zoom as the start.
            current_visual = old_zoom
            if manual_layer and bool(getattr(doc, "continuous_zoom_active", False)):
                current_visual = max(0.1, min(8.0, float(getattr(doc, "continuous_zoom_visual", old_zoom) or old_zoom)))

            self._sync_zoom_percent_control(doc)
            diag_event("custom_zoom_apply", doc=getattr(doc, "file_name", None), percent=float(target_percent), zoom=float(target_zoom), source=str(source))

            if manual_layer and self._start_continuous_zoom(doc, current_visual, target_zoom):
                self._sync_zoom_percent_control(doc)
                return

            try:
                if hasattr(self, "_continuous_zoom_timer"):
                    self._continuous_zoom_timer.stop()
            except Exception:
                pass
            doc.zoom = float(target_zoom)
            doc.continuous_zoom_visual = float(target_zoom)
            doc.continuous_zoom_active = False
            doc.smooth_zoom_last_target = float(target_zoom)
            self._sync_zoom_percent_control(doc)
            self.statusBar().showMessage(f"배율 {target_percent:.1f}% 적용")
            self.render_current_page(immediate=False)
        except Exception as exc:
            logging.exception("set exact zoom failed: %s", exc)
            QMessageBox.warning(self, "배율 적용 실패", str(exc))

    def go_to_page_dialog(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        page_no, ok = QInputDialog.getInt(
            self,
            "페이지 이동",
            f"이동할 페이지 번호를 입력하세요. (1-{doc.page_count})",
            value=doc.current_page + 1,
            minValue=1,
            maxValue=max(1, doc.page_count),
        )
        if not ok:
            return
        doc.current_page = page_no - 1
        self._sync_navigated_page_selection(doc.current_page)
        self.render_current_page(immediate=True)


    def go_to_page_from_left_panel(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        page_no = int(self.page_jump_spin.value())
        doc.current_page = max(0, min(page_no - 1, doc.page_count - 1))
        self._sync_navigated_page_selection(doc.current_page)
        self.render_current_page(immediate=True)


    def on_thumbnail_clicked(self, row: int) -> None:
        """Synchronize the active document page when the thumbnail list changes.

        The left page list is created in the split main-window layout module,
        while page navigation behavior belongs to this mixin.  Keeping this
        method here preserves the original signal connection and avoids a
        runtime AttributeError during MainWindow layout creation.
        """
        doc = self.active_doc()
        if doc is None:
            return
        try:
            page_index = int(row)
        except Exception:
            return
        if page_index < 0:
            return
        page_index = max(0, min(page_index, doc.page_count - 1))
        if page_index == doc.current_page:
            return
        doc.current_page = page_index
        try:
            if hasattr(self, "page_jump_spin"):
                self.page_jump_spin.blockSignals(True)
                self.page_jump_spin.setValue(page_index + 1)
                self.page_jump_spin.blockSignals(False)
        except Exception:
            try:
                self.page_jump_spin.blockSignals(False)
            except Exception:
                pass
        self.render_current_page(immediate=True)


    def _sync_navigated_page_selection(self, page_index: int) -> None:
        """Clear stale thumbnail multi-selection on explicit page navigation.

        Ordinary rerenders do not call this helper: this preserves deliberate
        multi-selection for editing and only changes selection on navigation.
        """
        page_list = getattr(self, "page_list", None)
        if page_list is None:
            return
        previous = page_list.blockSignals(True)
        try:
            page_list.clearSelection()
            page_list.setCurrentRow(
                int(page_index), QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        finally:
            page_list.blockSignals(previous)

    def go_page(self, step: int) -> None:
        """Move by an exact page count for explicit previous/next commands."""
        doc = self.active_doc()
        if doc is None:
            return
        new_page = max(0, min(doc.current_page + step, doc.page_count - 1))
        if new_page != doc.current_page:
            doc.current_page = new_page
            self._sync_navigated_page_selection(new_page)
            self.render_current_page(immediate=True)


    def _wheel_page_group_stride(self, doc: PdfWorkDocument) -> int:
        """Return the stable N-up block size used by boundary wheel turns."""
        try:
            return max(1, int(getattr(doc, "pages_per_view", 1) or 1))
        except Exception:
            return 1


    def _restore_scroll_after_page_group_turn(self, direction: int) -> None:
        """Place the new group at its natural entry edge after a wheel turn."""
        try:
            vbar = self.viewer.scroll.verticalScrollBar()
            vbar.setValue(vbar.minimum() if direction > 0 else vbar.maximum())
        except Exception:
            pass


    def go_page_by_wheel(self, direction: int) -> None:
        """Turn one complete visible page group when the wheel crosses a boundary.

        In adaptive N-up mode, a one-page increment creates overlapping views
        such as 1-2 -> 2-3.  Wheel navigation therefore advances by the current
        group capacity: 1-2 -> 3-4, 1-3 -> 4-6, and so on.  Explicit page
        commands keep their traditional one-page behavior through ``go_page``.
        """
        doc = self.active_doc()
        if doc is None or doc.page_count <= 0:
            return
        direction = 1 if int(direction) > 0 else -1 if int(direction) < 0 else 0
        if direction == 0:
            return

        stride = self._wheel_page_group_stride(doc)
        last_page_index = max(0, int(doc.page_count) - 1)
        # The last group begins at a stride boundary, even when it contains fewer
        # pages than a full group.  This keeps reverse navigation symmetric.
        last_group_start = (last_page_index // stride) * stride
        current = max(0, min(int(getattr(doc, "current_page", 0) or 0), last_page_index))
        # Thumbnail/number navigation can enter the middle of a page group.
        # Snap to the same stable group boundary as sequential wheel turns.
        group_start = (current // stride) * stride
        if direction > 0:
            new_page = min(group_start + stride, last_group_start)
        else:
            new_page = max(0, group_start - stride)

        if new_page == current:
            return
        doc.current_page = new_page
        self._sync_navigated_page_selection(new_page)
        try:
            diag_event(
                "wheel_page_group_turn",
                doc=getattr(doc, "file_name", None),
                direction=int(direction),
                stride=int(stride),
                from_page=int(current) + 1,
                to_page=int(new_page) + 1,
            )
        except Exception:
            pass
        self.render_current_page(immediate=True)
        self._restore_scroll_after_page_group_turn(direction)


    def zoom(self, direction: int) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        doc.fit_width = False
        doc.fit_page = False
        manual_layer = bool(is_onmap_or_heavy_confirmed(doc))

        # During continuous zoom, accumulate new wheel ticks against the target
        # zoom instead of the last intermediate frame. This prevents the visible
        # scale from sticking or stepping notch-by-notch under rapid wheel input.
        if manual_layer and bool(getattr(doc, "continuous_zoom_active", False)):
            old_zoom = max(0.1, min(8.0, float(getattr(doc, "smooth_zoom_last_target", getattr(doc, "zoom", DEFAULT_ZOOM)) or DEFAULT_ZOOM)))
            current_visual = max(0.1, min(8.0, float(getattr(doc, "continuous_zoom_visual", old_zoom) or old_zoom)))
        else:
            old_zoom = max(0.1, min(8.0, float(getattr(doc, "zoom", DEFAULT_ZOOM) or DEFAULT_ZOOM)))
            current_visual = old_zoom

        base_factor = max(1.01, min(1.18, float(PDF_SMOOTH_ZOOM_FACTOR if (manual_layer and PDF_SMOOTH_ZOOM_ENABLED) else 1.12)))
        factor = base_factor if direction > 0 else 1.0 / base_factor
        new_zoom = max(0.1, min(8.0, old_zoom * factor))
        if abs(new_zoom - old_zoom) < 0.0001:
            return

        if manual_layer and self._start_continuous_zoom(doc, current_visual, new_zoom):
            self._sync_zoom_percent_control(doc)
            return

        doc.zoom = new_zoom
        self._sync_zoom_percent_control(doc)
        if manual_layer and not bool(getattr(doc, "onmap_preview_dirty", False) or getattr(doc, "layer_preview_dirty", False)):
            self._render_timer.stop()
            # Keep high-resolution tile rendering idle-delayed while the user is
            # still rolling the wheel.  This prevents notch-by-notch raster stalls.
            self._render_timer.start(max(120, int(PDF_SMOOTH_ZOOM_RENDER_DELAY_MS)))
            return

        if self._apply_standard_zoom_placeholder(doc, new_zoom):
            self._render_timer.stop()
            self._render_timer.start(max(120, int(PDF_SMOOTH_ZOOM_RENDER_DELAY_MS)))
            return

        self.render_current_page(immediate=False) # 휠 줌은 무조건 Debounce 적용


    def fit_width(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        doc.fit_width = True
        doc.fit_page = False
        doc.pages_per_view = 1
        doc.auto_grid_columns = 1
        doc.auto_grid_rows = 1
        self.render_current_page(immediate=True)


    def fit_page(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        doc.pages_per_view = 1
        doc.auto_grid_columns = 1
        doc.auto_grid_rows = 1
        doc.fit_width = False
        doc.fit_page = True
        self.render_current_page(immediate=True)


    def single_page_view(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        doc.pages_per_view = 1
        doc.auto_grid_columns = 1
        doc.auto_grid_rows = 1
        doc.fit_width = True
        doc.fit_page = False
        self.render_current_page(immediate=True)




    # ------------------------------------------------------------------
    # Page editing
    # ------------------------------------------------------------------



    def delete_current_page(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        if doc.page_count <= 1:
            QMessageBox.warning(self, "삭제 불가", "마지막 페이지는 삭제할 수 없습니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("페이지 삭제")
        box.setText(f"현재 작업본에서 페이지 {doc.current_page + 1}쪽을 삭제할까요?")
        box.setInformativeText("원본 PDF 파일은 훼손되지 않으며, 변경 내용은 현재 작업본에만 반영됩니다.")
        delete_button = box.addButton("삭제", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        if box.clickedButton() is not delete_button:
            return
        self.save_snapshot()
        try:
            doc.doc.delete_page(doc.current_page)
            doc.current_page = min(doc.current_page, doc.page_count - 1)
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
        except Exception as exc:
            QMessageBox.critical(self, "삭제 실패", str(exc))



    def selected_page_indices(self) -> list[int]:
        rows = sorted({self.page_list.row(item) for item in self.page_list.selectedItems()})
        if rows:
            return rows
        doc = self.active_doc()
        return [doc.current_page] if doc is not None else []

