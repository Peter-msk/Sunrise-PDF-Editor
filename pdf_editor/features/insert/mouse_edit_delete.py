from __future__ import annotations

from ...common import *
from .edit_transaction import begin_insert_edit_transaction, rollback_insert_edit_transaction
from ...widgets import *
from ...ribbon import *
from ...dialogs import *

class InsertMouseEditDeleteMixin:
    """Split section for InsertOpsMixin: mouse_edit_delete."""

    def _canvas_to_pdf_point(self, canvas_pos) -> tuple[int, fitz.Point] | None:
        doc = self.active_doc()
        if doc is None:
            return None
        for layout in self._render_layout:
            x0 = layout["x"]
            y0 = layout["y"]
            x1 = x0 + layout["width"]
            y1 = y0 + layout["height"]
            if x0 <= canvas_pos.x() <= x1 and y0 <= canvas_pos.y() <= y1:
                zoom = max(0.0001, float(layout["zoom"]))
                display_x = (canvas_pos.x() - x0) / zoom
                display_y = (canvas_pos.y() - y0) / zoom
                page_index = int(layout["page_index"])
                page = doc.doc.load_page(page_index)
                page_point = self._display_point_to_page_point(page, fitz.Point(display_x, display_y))
                return page_index, page_point
        return None

    def _find_insert_annot_at(self, page: fitz.Page, point: fitz.Point):
        annot = page.first_annot
        candidates = []
        while annot is not None:
            annot_type = annot.type[1] if annot.type else ""
            subject = self._annot_subject(annot)
            is_table = self._is_table_subject(subject)
            if (is_table or (annot_type in {"FreeText", "Text", "Stamp"} and self._is_editor_owned_annot(annot))) and annot.rect.contains(point):
                candidates.append(annot)
            annot = annot.next
        if not candidates:
            return None
        candidates.sort(key=lambda a: a.rect.width * a.rect.height)
        return candidates[0]

    def on_preview_mouse_press(self, pos) -> None:
        if not self._insert_move_mode:
            return
        doc = self.active_doc()
        if doc is None:
            return
        mapped = self._canvas_to_pdf_point(pos)
        display_mapped = self._canvas_to_display_point(pos)
        if mapped is None or display_mapped is None:
            return
        page_index, pdf_point = mapped
        _, display_point = display_mapped
        try:
            page = doc.doc.load_page(page_index)
            annot = self._find_insert_annot_at(page, pdf_point)
            if annot is None:
                self.statusBar().showMessage("이동할 삽입 항목을 찾지 못했습니다. 텍스트/주석/스탬프/표 위를 클릭하세요.", 6000)
                return

            subject = self._annot_subject(annot)
            if self._is_table_subject(subject):
                table_annots = self._annotations_for_subject(page, subject)
                group_rect = self._group_rect(table_annots) or fitz.Rect(annot.rect)
                model = self._load_table_model(page, subject)
                self._drag_annot = {
                    "page_index": page_index,
                    "xref": annot.xref,
                    "group_subject": subject,
                    "start_point": fitz.Point(pdf_point),
                    "start_display_point": fitz.Point(display_point),
                    "start_table_data": self._capture_table_annotation_data(page, subject),
                    "start_rect": group_rect,
                    "start_display_rect": fitz.Rect(model["display_rect"]) if model else None,
                    "has_table_model": model is not None,
                }
                self._set_selected_insert_item(page_index, int(annot.xref), subject, group_rect)
            else:
                self._drag_annot = {
                    "page_index": page_index,
                    "xref": annot.xref,
                    "group_subject": "",
                    "start_point": fitz.Point(pdf_point),
                    "start_display_point": fitz.Point(display_point),
                    "start_rect": fitz.Rect(annot.rect),
                    "start_display_rect": self._page_rect_to_display_rect(page, fitz.Rect(annot.rect)),
                }
                self._set_selected_insert_item(page_index, int(annot.xref), subject, fitz.Rect(annot.rect))

            self.viewer.page_label.setFocus(Qt.FocusReason.OtherFocusReason)
            self.viewer.page_label.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.render_current_page(immediate=True)
            self.statusBar().showMessage("선택된 삽입 항목이 빨간 테두리로 표시됩니다. 마우스를 놓는 위치로 이동합니다.", 8000)
        except Exception as exc:
            QMessageBox.critical(self, "삽입 항목 선택 실패", str(exc))

    def on_preview_mouse_release(self, pos) -> None:
        if not self._insert_move_mode or not self._drag_annot:
            return
        doc = self.active_doc()
        if doc is None:
            return
        mapped = self._canvas_to_pdf_point(pos)
        display_mapped = self._canvas_to_display_point(pos)
        if mapped is None or display_mapped is None:
            return
        page_index, pdf_point = mapped
        _, display_point = display_mapped
        if page_index != self._drag_annot["page_index"]:
            QMessageBox.warning(self, "삽입 항목 이동", "같은 페이지 안에서만 이동할 수 있습니다.")
            self._drag_annot = None
            self.viewer.page_label.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        transaction = None
        try:
            page = doc.doc.load_page(page_index)
            before_text_signature = self._page_base_text_signature(page)
            transaction = begin_insert_edit_transaction(self)
            subject = self._drag_annot.get("group_subject") or ""

            if self._is_table_subject(subject):
                model = self._load_table_model(page, subject)
                if model and self._drag_annot.get("start_display_rect") is not None:
                    start_display_point = self._drag_annot["start_display_point"]
                    dx = display_point.x - start_display_point.x
                    dy = display_point.y - start_display_point.y
                    start_display_rect = self._drag_annot["start_display_rect"]
                    requested_display_rect = fitz.Rect(
                        start_display_rect.x0 + dx, start_display_rect.y0 + dy,
                        start_display_rect.x1 + dx, start_display_rect.y1 + dy,
                    )
                    new_display_rect = self._clamp_rect_to_page(
                        requested_display_rect, self._page_display_bounds(page)
                    )
                    model["display_rect"] = new_display_rect
                    model["doc_id"] = id(doc)
                    model["page_index"] = page_index
                    self._delete_annotations_for_subject(page, subject)
                    moved_rect = self._create_table_annotations_from_model(page, subject, model)
                else:
                    start_point = self._drag_annot["start_point"]
                    dx = pdf_point.x - start_point.x
                    dy = pdf_point.y - start_point.y
                    moved_rect = self._recreate_table_annotations(
                        page, subject, self._drag_annot.get("start_table_data") or [], dx, dy
                    )
                if moved_rect is not None:
                    moved_annots = self._annotations_for_subject(page, subject)
                    moved_xref = int(moved_annots[0].xref) if moved_annots else 0
                    self._set_selected_insert_item(page_index, moved_xref, subject, moved_rect)
            else:
                annot = page.load_annot(self._drag_annot["xref"])
                if not self._is_editor_owned_annot(annot):
                    raise RuntimeError("Sunrise PDF Editor에서 삽입한 객체만 이동할 수 있습니다. 기존 PDF 주석/텍스트는 보호됩니다.")
                start_display_point = self._drag_annot["start_display_point"]
                start_display_rect = self._drag_annot["start_display_rect"]
                dx_display = display_point.x - start_display_point.x
                dy_display = display_point.y - start_display_point.y
                requested_display_rect = fitz.Rect(
                    start_display_rect.x0 + dx_display,
                    start_display_rect.y0 + dy_display,
                    start_display_rect.x1 + dx_display,
                    start_display_rect.y1 + dy_display,
                )
                new_display_rect = self._clamp_rect_to_page(
                    requested_display_rect, self._page_display_bounds(page)
                )
                actual_dx_display = new_display_rect.x0 - start_display_rect.x0
                actual_dy_display = new_display_rect.y0 - start_display_rect.y0
                annot_type = annot.type[1] if annot.type else ""
                if annot_type == "Line":
                    annot = self._replace_line_annotation(
                        page, annot, actual_dx_display, actual_dy_display
                    )
                    new_rect = fitz.Rect(annot.rect)
                else:
                    new_rect = self._display_rect_to_page_rect(page, new_display_rect)
                    annot.set_rect(new_rect)
                    # Preserve the custom embedded-font appearance. PyMuPDF's
                    # annot.update() would rebuild FreeText with the legacy Korean
                    # CID appearance and can change `(인)` into `( 인)`.
                    if not self._is_vector_text_annot(annot):
                        annot.update()
                self._set_selected_insert_item(page_index, int(annot.xref), subject, new_rect)

            self._ensure_base_text_unchanged(page, before_text_signature, "삽입 항목 이동")
            self._set_dirty(True)
            self._drag_annot = None
            self.viewer.page_label.setCursor(Qt.CursorShape.OpenHandCursor)
            self.render_current_page(immediate=True)
            self.viewer.page_label.setFocus(Qt.FocusReason.OtherFocusReason)
            self.statusBar().showMessage(
                "삽입 항목을 이동했습니다. 계속 드래그하거나 방향키로 미세 조정할 수 있습니다.", 8000
            )
        except Exception as exc:
            if transaction is not None:
                rollback_insert_edit_transaction(self, transaction, "삽입 항목 이동 오류 복원")
            QMessageBox.critical(self, "삽입 항목 이동 실패", str(exc))
            self._drag_annot = None
            self.viewer.page_label.setCursor(Qt.CursorShape.OpenHandCursor)

    def _delete_insert_items_by_xrefs(self, page: fitz.Page, xrefs: list[int]) -> int:
        """Delete editor-owned insert items and return the logical item count.

        A table can contain many PDF annotations, but it is one user-visible item.
        """
        deleted_items = 0
        deleted_subjects: set[str] = set()
        for raw_xref in list(dict.fromkeys(int(value) for value in (xrefs or []))):
            try:
                annot = page.load_annot(int(raw_xref))
            except Exception:
                annot = None
            if annot is None:
                continue
            subject = self._annot_subject(annot)
            if self._is_table_subject(subject):
                if subject in deleted_subjects:
                    continue
                group = list(self._annotations_for_subject(page, subject))
                removed_any = False
                for group_annot in group:
                    page.delete_annot(group_annot)
                    removed_any = True
                self._table_models.pop(subject, None)
                deleted_subjects.add(subject)
                if removed_any:
                    deleted_items += 1
                continue
            if not self._is_editor_owned_annot(annot):
                continue
            page.delete_annot(annot)
            deleted_items += 1
        return deleted_items

    def _delete_selected_insert_items_from_dialog(self, dialog: InsertItemManageDialog) -> None:
        """Delete the current multi-selection and keep the dialog open."""
        doc = self.active_doc()
        if doc is None:
            return
        xrefs = dialog.selected_xrefs()
        if not xrefs:
            self.statusBar().showMessage("삭제할 삽입 항목을 하나 이상 선택하세요.", 4000)
            return
        transaction = None
        try:
            page = doc.doc.load_page(doc.current_page)
            before_content_signature = self._page_base_text_signature(page)
            transaction = begin_insert_edit_transaction(self)
            deleted_count = self._delete_insert_items_by_xrefs(page, xrefs)
            if deleted_count <= 0:
                raise RuntimeError(
                    "선택한 항목을 삭제하지 못했습니다. "
                    "Sunrise PDF Editor에서 삽입한 항목인지 확인하세요."
                )
            if hasattr(self, "_clear_selected_insert_item"):
                self._clear_selected_insert_item()
            else:
                self._selected_insert_highlight = None
            self._ensure_base_text_unchanged(page, before_content_signature, "삽입 항목 삭제")
            self._set_dirty(True)
            self.render_current_page(immediate=True)
            if hasattr(dialog, "set_items"):
                dialog.set_items(self._insert_items_on_current_page())
            self.statusBar().showMessage(
                f"삽입 항목 {deleted_count}개를 삭제했습니다. 계속 선택해 삭제할 수 있습니다.",
                7000,
            )
        except Exception as exc:
            if transaction is not None:
                rollback_insert_edit_transaction(self, transaction, "삽입 항목 삭제 오류 복원")
            QMessageBox.critical(self, "삽입 항목 삭제 실패", str(exc))
            if hasattr(dialog, "set_items"):
                dialog.set_items(self._insert_items_on_current_page())

    def delete_insert_item(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        items = self._insert_items_on_current_page()
        if not items:
            QMessageBox.information(
                self,
                "삽입 항목 삭제",
                "현재 페이지에 삭제 가능한 텍스트/주석/스탬프/워터마크/표 항목이 없습니다.",
            )
            return
        dialog = InsertItemManageDialog(items, "delete", self)
        dialog.deleteRequested.connect(
            lambda: self._delete_selected_insert_items_from_dialog(dialog)
        )
        # The delete button never accepts the dialog. The window remains open
        # so more items can be selected until [닫기] is pressed.
        dialog.exec()
