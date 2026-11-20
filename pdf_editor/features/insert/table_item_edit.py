from __future__ import annotations

from ...common import *
from ...dialogs import TableInsertDialog
from .edit_transaction import (
    begin_insert_edit_transaction,
    rollback_insert_edit_transaction,
)


class InsertTableItemEditMixin:
    """Edit a persisted table as one logical insert item."""

    def _table_edit_rect(
        self,
        page: fitz.Page,
        old_rect: fitz.Rect,
        values: dict,
    ) -> fitz.Rect:
        width = max(
            30.0,
            min(float(values.get("width") or old_rect.width), page.rect.width - 20.0),
        )
        height = max(
            30.0,
            min(float(values.get("height") or old_rect.height), page.rect.height - 20.0),
        )
        display = fitz.Rect(
            old_rect.x0,
            old_rect.y0,
            old_rect.x0 + width,
            old_rect.y0 + height,
        )
        return self._clamp_rect_to_page(display, page.rect)

    def _edit_table_subject(
        self,
        page: fitz.Page,
        subject: str,
        item_rect: fitz.Rect,
    ) -> None:
        doc = self.active_doc()
        model = self._load_table_model(page, subject)
        if not model:
            raise RuntimeError("표 구조 정보를 복원하지 못했습니다. 이전 버전에서 만든 표일 수 있습니다.")
        dialog = TableInsertDialog(self, model=model, title="표 수정")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        before_signature = self._page_base_text_signature(page)
        transaction = begin_insert_edit_transaction(self)
        values = dialog.values()
        old_display = fitz.Rect(model.get("display_rect") or item_rect)
        try:
            values["display_rect"] = self._table_edit_rect(page, old_display, values)
            values["doc_id"] = id(doc)
            values["page_index"] = int(page.number)
            self._cache_table_model(doc, int(page.number), subject, values)
            self._delete_annotations_for_subject(page, subject)
            new_rect = self._create_table_annotations_from_model(page, subject, values)
            self._ensure_base_text_unchanged(page, before_signature, "표 수정")
        except Exception:
            rollback_insert_edit_transaction(
                self,
                transaction,
                "표 수정 실패 안전 복원",
            )
            raise

        self._selected_insert_highlight = {
            "doc_id": id(doc),
            "page_index": int(page.number),
            "rect": new_rect or old_display,
        }
        self._set_dirty(True)
        self.render_current_page(immediate=True)
        self.statusBar().showMessage("표 내용과 서식을 수정했습니다.", 6000)


__all__ = ["InsertTableItemEditMixin"]
