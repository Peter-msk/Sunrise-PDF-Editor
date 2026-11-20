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


class PagePanelOpsMixin:
    def _render_thumbnail_into_item(self, doc: PdfWorkDocument, page_index: int, item: QListWidgetItem, *, skip_render: bool) -> None:
        item.setText(str(page_index + 1))
        item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
        item.setSizeHint(self.page_list.gridSize())
        item.setData(Qt.ItemDataRole.UserRole, page_index)
        item.setToolTip("")
        if skip_render:
            item.setIcon(QIcon())
            item.setToolTip("대용량 레이어 안전모드: 성능 보호를 위해 썸네일 렌더링을 생략합니다.")
            return
        page = doc.doc.load_page(page_index)
        zoom = THUMBNAIL_WIDTH / max(1, page.rect.width)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        item.setIcon(QPixmap.fromImage(image))

    def refresh_left_panels(self) -> None:
        doc = self.active_doc()
        self.page_list.blockSignals(True)
        # Suppress per-item Qt repaints while rebuilding hundreds of entries.
        # Rendering still happens normally and cancellation remains available.
        self.page_list.setUpdatesEnabled(False)
        self.page_list.clear()
        if doc is None:
            self.page_list.setUpdatesEnabled(True)
            self.page_list.blockSignals(False)
            self.page_jump_spin.setRange(1, 1)
            self.page_jump_spin.setEnabled(False)
            self.page_jump_button.setEnabled(False)
            self._sync_zoom_percent_control(None)
            self.layer_panel.update_for_doc(None)
            if hasattr(self, "left_layer_panel"):
                self.left_layer_panel.update_for_doc(None)
            if hasattr(self, "refresh_navigation_panels"):
                self.refresh_navigation_panels()
            return

        progress = None
        if doc.page_count >= 200:
            progress = QProgressDialog("썸네일 생성 중...", "취소", 0, doc.page_count, self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)

        skip_thumbnail_render = bool(is_onmap_or_heavy_confirmed(doc))
        try:
            self._populate_thumbnail_list(doc, progress, skip_thumbnail_render)
        except BaseException:
            # Do not leave the list signal-blocked if a Qt item operation fails.
            self.page_list.blockSignals(False)
            raise
        finally:
            self.page_list.setUpdatesEnabled(True)
        if progress is not None:
            progress.setValue(doc.page_count)

        self.page_list.setCurrentRow(doc.current_page)
        self.page_jump_spin.setRange(1, max(1, doc.page_count))
        self.page_jump_spin.setValue(doc.current_page + 1)
        self.page_jump_spin.setEnabled(True)
        self.page_jump_button.setEnabled(True)
        self._sync_zoom_percent_control(doc)
        self.page_list.blockSignals(False)
        self.layer_panel.update_for_doc(doc)
        if hasattr(self, "left_layer_panel"):
            self.left_layer_panel.update_for_doc(doc)
        if hasattr(self, "refresh_navigation_panels"):
            self.refresh_navigation_panels()
        self.update_info_panel()

    def _populate_thumbnail_list(self, doc: PdfWorkDocument, progress, skip_thumbnail_render: bool) -> None:
        for i in range(doc.page_count):
            if progress is not None:
                progress.setValue(i)
                if i % 16 == 0:
                    QApplication.processEvents()
                    if progress.wasCanceled():
                        break
            item = QListWidgetItem(str(i + 1))
            try:
                self._render_thumbnail_into_item(doc, i, item, skip_render=skip_thumbnail_render)
            except Exception as exc:
                logging.exception("thumbnail render failed page %s: %s", i + 1, exc)
            self.page_list.addItem(item)

    def _refresh_page_list_after_delete(self, doc: PdfWorkDocument, deleted_indices: list[int]) -> None:
        """Update page thumbnails after deletion without re-rendering survivors."""
        if self.page_list.count() < len(deleted_indices):
            self.refresh_left_panels()
            return
        self.page_list.blockSignals(True)
        try:
            for page_index in sorted(set(deleted_indices), reverse=True):
                if 0 <= page_index < self.page_list.count():
                    self.page_list.takeItem(page_index)
            for row in range(self.page_list.count()):
                item = self.page_list.item(row)
                if item is not None:
                    item.setText(str(row + 1))
                    item.setData(Qt.ItemDataRole.UserRole, row)
            self.page_list.setCurrentRow(doc.current_page)
            self.page_jump_spin.setRange(1, max(1, doc.page_count))
            self.page_jump_spin.setValue(doc.current_page + 1)
            self._sync_zoom_percent_control(doc)
        finally:
            self.page_list.blockSignals(False)
        self.update_info_panel()
        if hasattr(self, "refresh_navigation_panels"):
            self.refresh_navigation_panels()

    def _refresh_selected_thumbnail_icons(self, doc: PdfWorkDocument, indices: list[int]) -> None:
        skip_render = bool(is_onmap_or_heavy_confirmed(doc))
        for page_index in sorted(set(indices)):
            if not (0 <= page_index < self.page_list.count()):
                continue
            item = self.page_list.item(page_index)
            if item is None:
                continue
            try:
                self._render_thumbnail_into_item(doc, page_index, item, skip_render=skip_render)
            except Exception as exc:
                logging.exception("thumbnail refresh failed page %s: %s", page_index + 1, exc)

    def update_info_panel(self) -> None:
        doc = self.active_doc()
        if doc is None:
            if self.info_panel.toPlainText() != "열려 있는 PDF가 없습니다.":
                self.info_panel.setPlainText("열려 있는 PDF가 없습니다.")
            bar = getattr(self, "workspace_command_bar", None)
            if bar is not None and hasattr(bar, "set_document"):
                bar.set_document()
            strip = getattr(self, "render_status_strip", None)
            if strip is not None and hasattr(strip, "set_document"):
                strip.set_document(None)
            return
        bar = getattr(self, "workspace_command_bar", None)
        if bar is not None and hasattr(bar, "set_document"):
            try:
                bar.set_document(
                    doc.file_name,
                    page_count=doc.page_count,
                    dirty=bool(doc.dirty),
                    secure=bool(getattr(doc, "is_secure_direct", False)),
                )
            except Exception:
                pass
        strip = getattr(self, "render_status_strip", None)
        if strip is not None and hasattr(strip, "set_document"):
            try:
                strip.set_document(doc)
            except Exception:
                pass
        meta = doc.doc.metadata or {}
        cols = max(1, int(getattr(doc, "auto_grid_columns", 1) or 1))
        rows = max(1, int(getattr(doc, "auto_grid_rows", 1) or 1))
        view_name = "한쪽 보기" if cols == 1 and rows == 1 else f"자동 모아보기 {cols}열 × {rows}행"
        fit_name = "쪽맞춤" if doc.fit_page else "폭맞춤" if doc.fit_width else "사용자 배율"
        lines = [
            "[문서]",
            f"파일명: {doc.file_name}",
            f"경로: {doc.path}",
            f"페이지 수: {doc.page_count}",
            f"현재 페이지: {doc.current_page + 1}",
            f"보기 방식: {view_name}",
            f"맞춤 방식: {fit_name}",
            f"확대율: {int(doc.zoom * 100)}%",
            f"암호화 여부: {'예' if doc.doc.is_encrypted else '아니오'}",
            f"변경사항: {'있음' if doc.dirty else '없음'}",
            f"문서 프로파일: {getattr(doc, 'document_profile', 'standard') or 'standard'}",
            f"일반 PDF 보호: {'예' if getattr(doc, 'standard_pdf_guard', False) else '아니오'}",
            f"온맵 최적화: {'예' if getattr(doc, 'onmap_mode', False) else '아니오'}",
            f"대용량 레이어 안전모드: {'예' if getattr(doc, 'heavy_layer_mode', False) else '아니오'}",
            f"레이어 미리보기: {'갱신 필요' if (getattr(doc, 'onmap_preview_dirty', False) or getattr(doc, 'layer_preview_dirty', False)) else '최신'}",
            f"레이어 상태: {getattr(doc, 'layer_state_hash', '') or '-'}",
            "",
            "[메타데이터]",
        ]
        for key, value in meta.items():
            if value:
                lines.append(f"{key}: {value}")
        next_info_text = "\n".join(lines)
        if self.info_panel.toPlainText() != next_info_text:
            self.info_panel.setPlainText(next_info_text)

    def _selected_pages_label(self) -> str:
        indices = self.selected_page_indices()
        if not indices:
            return "선택 페이지 없음"
        numbers = [str(i + 1) for i in indices]
        if len(numbers) > 8:
            return f"{len(numbers)}개 페이지 선택"
        return "선택: " + ", ".join(numbers) + "쪽"

    def show_page_context_menu(self, pos) -> None:
        doc = self.active_doc()
        if doc is None:
            return

        item = self.page_list.itemAt(pos)
        if item is not None and not self.page_list.selectedItems():
            item.setSelected(True)
            self.page_list.setCurrentItem(item)

        menu = QMenu(self)

        title = QAction(self._selected_pages_label(), menu)
        title.setEnabled(False)
        menu.addAction(title)
        menu.addSeparator()

        file_menu = menu.addMenu("파일")
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.close_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addSeparator()
        file_menu.addAction(self.merge_action)
        file_menu.addAction(self.save_encrypted_action)

        page_menu = menu.addMenu("페이지")
        move_menu = page_menu.addMenu("이동")
        move_menu.addAction(self.prev_page_action)
        move_menu.addAction(self.next_page_action)
        move_menu.addAction(self.goto_page_action)

        edit_menu = page_menu.addMenu("편집")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.insert_blank_page_action)
        edit_menu.addAction(self.insert_pages_from_pdf_action)
        edit_menu.addAction(self.extract_pages_action)
        edit_menu.addAction(self.split_pages_action)
        edit_menu.addAction(self.reorder_pages_action)
        edit_menu.addAction(self.crop_page_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.delete_blank_pages_action)
        edit_menu.addAction(self.normalize_page_size_action)

        selected_menu = page_menu.addMenu("선택 작업")
        selected_menu.addAction(self.extract_selected_direct_action)
        selected_menu.addAction(self.extract_odd_even_action)
        selected_menu.addAction(self.duplicate_pages_action)
        selected_menu.addAction(self.copy_pages_action)
        selected_menu.addAction(self.cut_pages_action)
        selected_menu.addAction(self.delete_selected_pages_action)

        paste_menu = page_menu.addMenu("문서 간 붙여넣기")
        paste_title = QAction(self._copied_pages_label(), menu)
        paste_title.setEnabled(False)
        paste_menu.addAction(paste_title)
        paste_menu.addSeparator()
        paste_menu.addAction(self.paste_pages_choose_action)
        paste_menu.addSeparator()
        paste_menu.addAction(self.paste_pages_start_action)
        paste_menu.addAction(self.paste_pages_before_action)
        paste_menu.addAction(self.paste_pages_after_action)
        paste_menu.addAction(self.paste_pages_end_action)

        rotate_menu = page_menu.addMenu("회전")
        rotate_menu.addAction(self.rotate_cw_action)
        rotate_menu.addAction(self.rotate_ccw_action)

        view_menu = menu.addMenu("보기")
        view_menu.addAction(self.zoom_in_action)
        view_menu.addAction(self.zoom_out_action)
        view_menu.addAction(self.zoom_percent_action)
        view_menu.addSeparator()
        view_menu.addAction(self.fit_width_action)
        view_menu.addAction(self.fit_page_action)
        view_menu.addSeparator()
        view_menu.addAction(self.single_page_action)

        insert_menu = menu.addMenu("삽입/주석")
        insert_menu.addAction(self.insert_text_action)
        insert_menu.addAction(self.note_action)
        insert_menu.addAction(self.stamp_action)
        insert_menu.addAction(self.watermark_action)
        insert_menu.addAction(self.insert_table_action)
        insert_menu.addSeparator()
        insert_menu.addAction(self.move_insert_item_action)
        insert_menu.addAction(self.delete_insert_item_action)
        insert_menu.addAction(self.edit_insert_item_action)
        insert_menu.addSeparator()
        insert_menu.addAction(self.highlight_action)
        insert_menu.addAction(self.redact_action)

        tool_menu = menu.addMenu("도구")
        image_menu = tool_menu.addMenu("이미지/PDF")
        image_menu.addAction(self.image_to_pdf_action)
        image_menu.addAction(self.export_image_action)
        image_menu.addAction(self.export_pages_images_action)
        image_menu.addAction(self.extract_images_action)

        clean_menu = tool_menu.addMenu("정리")
        clean_menu.addAction(self.extract_text_action)
        clean_menu.addAction(self.normalize_action)
        clean_menu.addAction(self.sanitize_action)

        output_menu = tool_menu.addMenu("출력")
        output_menu.addAction(self.print_action)

        help_menu = menu.addMenu("설명")
        help_menu.addAction(self.help_action)
        help_menu.addAction(self.about_action)

        menu.exec(self.page_list.viewport().mapToGlobal(pos))

    def rotate_selected_pages(self, angle: int) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        indices = self.selected_page_indices()
        if not indices:
            return
        previous_snapshots = len(doc.undo_stack)
        self.save_snapshot()
        if len(doc.undo_stack) <= previous_snapshots:
            QMessageBox.warning(self, "선택 페이지 회전", "Undo 스냅샷을 만들 수 없어 작업을 중단했습니다.")
            return
        try:
            for page_index in indices:
                page = doc.doc.load_page(page_index)
                page.set_rotation((page.rotation + angle) % 360)
            self._set_dirty(True)
            self._refresh_selected_thumbnail_icons(doc, indices)
            self.update_info_panel()
            self.render_current_page(immediate=True)
        except Exception as exc:
            self.restore_last_snapshot_for_safety("페이지 회전 실패 안전 복원")
            QMessageBox.critical(self, "선택 페이지 회전 실패", str(exc))

    def _confirm_page_delete(self, indices: list[int]) -> bool:
        numbers = [str(i + 1) for i in sorted(indices)]
        label = ", ".join(numbers) if len(numbers) <= 12 else f"{len(numbers)}개 페이지"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("페이지 삭제")
        box.setText(f"선택한 {label}를 삭제하시겠습니까?")
        box.setInformativeText(
            "선택 페이지는 현재 작업본에서만 삭제됩니다.\n"
            "원본 PDF는 변경되지 않으며, 결과는 다른 이름의 PDF로 저장해야 합니다."
        )
        delete_button = box.addButton("삭제", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        return box.clickedButton() is delete_button

    def delete_selected_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        indices = sorted(set(self.selected_page_indices()), reverse=True)
        if not indices and 0 <= doc.current_page < doc.page_count:
            indices = [int(doc.current_page)]
        if not indices:
            return
        if len(indices) >= doc.page_count:
            QMessageBox.warning(self, "삭제 불가", "모든 페이지를 삭제할 수는 없습니다.")
            return
        if not self._confirm_page_delete(indices):
            return
        previous_snapshots = len(doc.undo_stack)
        self.save_snapshot()
        if len(doc.undo_stack) <= previous_snapshots:
            QMessageBox.warning(self, "선택 페이지 삭제", "Undo 스냅샷을 만들 수 없어 작업을 중단했습니다.")
            return
        try:
            for page_index in indices:
                doc.doc.delete_page(page_index)
            doc.current_page = min(doc.current_page, doc.page_count - 1)
            self._set_dirty(True)
            self._refresh_page_list_after_delete(doc, indices)
            self.render_current_page(immediate=True)
        except Exception as exc:
            self.restore_last_snapshot_for_safety("페이지 삭제 실패 안전 복원")
            QMessageBox.critical(self, "선택 페이지 삭제 실패", str(exc))
