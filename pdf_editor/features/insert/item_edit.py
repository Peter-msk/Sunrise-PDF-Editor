from __future__ import annotations

from ...common import *
from ...dialogs import InsertItemManageDialog


class InsertItemEditMixin:
    """Unified edit command and direct double-click routing."""

    _EDITABLE_INSERT_KINDS = {"Text", "Note", "Stamp", "Watermark", "Table"}

    def _edit_insert_item_by_xref(
        self,
        xref: int,
        page_index: int | None = None,
    ) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        page_index = doc.current_page if page_index is None else int(page_index)
        page = doc.doc.load_page(page_index)
        annot = page.load_annot(int(xref))
        if not self._is_editor_owned_annot(annot):
            raise RuntimeError("Sunrise PDF Editor에서 삽입한 항목만 수정할 수 있습니다.")

        subject = self._annot_subject(annot)
        if self._is_table_subject(subject):
            group_rect = self._group_rect(self._annotations_for_subject(page, subject))
            self._edit_table_subject(page, subject, group_rect or annot.rect)
            return

        kind = self._insert_item_kind(annot)
        if kind not in self._EDITABLE_INSERT_KINDS:
            raise RuntimeError("이 항목 유형은 문구 수정 대상이 아닙니다.")
        self._edit_vector_item(page, annot, kind)

    def _editable_insert_items(self) -> list:
        doc = self.active_doc()
        if doc is None:
            return []
        page = doc.doc.load_page(doc.current_page)
        editable = []
        for item in self._insert_items_on_current_page():
            try:
                annot = page.load_annot(item.xref)
                subject = self._annot_subject(annot)
                kind = "Table" if self._is_table_subject(subject) else self._insert_item_kind(annot)
                if kind in self._EDITABLE_INSERT_KINDS:
                    editable.append(item)
            except Exception:
                continue
        return editable

    def edit_insert_item(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        editable = self._editable_insert_items()
        if not editable:
            QMessageBox.information(
                self,
                "삽입 항목 수정",
                "현재 페이지에 수정 가능한 텍스트/주석/스탬프/워터마크/표가 없습니다.",
            )
            return
        dialog = InsertItemManageDialog(editable, "edit", self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        xref = dialog.selected_xref()
        if xref is None:
            return
        try:
            self._edit_insert_item_by_xref(xref, doc.current_page)
        except Exception as exc:
            logging.exception("insert item edit failed: %s", exc)
            QMessageBox.critical(self, "삽입 항목 수정 실패", str(exc))


    def on_preview_mouse_double_click(self, pos) -> None:
        if self._insert_move_mode:
            return
        doc = self.active_doc()
        if doc is None:
            return
        mapped = self._canvas_to_pdf_point(pos)
        if mapped is None:
            return
        page_index, pdf_point = mapped
        try:
            page = doc.doc.load_page(page_index)
            annot = self._find_insert_annot_at(page, pdf_point)
            if annot is not None:
                self._edit_insert_item_by_xref(int(annot.xref), page_index)
        except Exception as exc:
            logging.exception("insert item double click edit failed: %s", exc)
            QMessageBox.critical(self, "삽입 항목 수정 실패", str(exc))


__all__ = ["InsertItemEditMixin"]
