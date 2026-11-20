from __future__ import annotations

from ...common import *
from ...dialogs import StyledTextDialog
from .edit_transaction import (
    begin_insert_edit_transaction,
    rollback_insert_edit_transaction,
)


class InsertVectorItemEditMixin:
    """Coordinate dialogs, scope selection, and transactions for vector items."""

    _EDIT_LABELS = {
        "Text": "텍스트",
        "Note": "주석",
        "Stamp": "스탬프",
        "Watermark": "워터마크",
        "Table": "표",
    }

    def _watermark_group_records(self, group_id: str) -> list[tuple[int, int]]:
        doc = self.active_doc()
        if doc is None or not group_id:
            return []
        records: list[tuple[int, int]] = []
        for page_index in range(doc.page_count):
            page = doc.doc.load_page(page_index)
            annot = page.first_annot
            while annot is not None:
                if self._insert_item_kind(annot) == "Watermark":
                    defaults = self._vector_edit_defaults(annot, "Watermark")
                    if defaults["group_id"] == group_id:
                        records.append((page_index, int(annot.xref)))
                annot = annot.next
        return records

    def _choose_watermark_edit_records(
        self,
        page: fitz.Page,
        annot,
        defaults: dict,
    ) -> list[tuple[int, int]] | None:
        records = [(int(page.number), int(annot.xref))]
        group_id = str(defaults.get("group_id") or "")
        if not group_id:
            return records
        grouped = self._watermark_group_records(group_id)
        if len(grouped) <= 1:
            return records
        scope, ok = QInputDialog.getItem(
            self,
            "워터마크 수정 범위",
            "수정 범위",
            ["현재 페이지 항목만", "같은 작업으로 삽입한 모든 워터마크"],
            0,
            False,
        )
        if not ok:
            return None
        return grouped if scope.startswith("같은 작업") else records

    def _styled_item_edit_dialog(self, kind: str, defaults: dict):
        label = self._EDIT_LABELS.get(kind, "삽입 항목")
        return StyledTextDialog(
            f"{label} 수정",
            f"{label} 문구",
            default_text=defaults["text"],
            default_size=defaults["font_size"],
            default_color=pdf_rgb_to_qcolor(defaults["text_color"]),
            default_font=defaults["font_family"],
            include_opacity=kind == "Watermark",
            default_opacity=defaults["opacity"],
            preview_alignment=1 if kind in {"Stamp", "Watermark"} else defaults["align"],
            preview_hint="기존 항목의 문구와 서식을 불러왔습니다. 수정 결과와 공백을 확인하세요.",
            include_watermark_options=kind == "Watermark",
            default_position=defaults["position"],
            default_rotation=defaults["rotation"],
            confirm_text="수정 적용",
            parent=self,
        )

    def _edit_vector_item(self, page: fitz.Page, annot, kind: str) -> None:
        defaults = self._vector_edit_defaults(annot, kind)
        label = self._EDIT_LABELS.get(kind, "삽입 항목")
        dialog = self._styled_item_edit_dialog(kind, defaults)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()

        records = [(int(page.number), int(annot.xref))]
        if kind == "Watermark":
            records = self._choose_watermark_edit_records(page, annot, defaults)
            if records is None:
                return

        doc = self.active_doc()
        signatures = {
            page_index: self._page_base_text_signature(doc.doc.load_page(page_index))
            for page_index, _ in records
        }
        transaction = begin_insert_edit_transaction(self)
        selected_rect = None
        try:
            for page_index, xref in records:
                target_page = doc.doc.load_page(page_index)
                target = target_page.load_annot(xref)
                new_rect = self._update_vector_insert_annotation(
                    target_page,
                    target,
                    values,
                    kind,
                )
                self._ensure_base_text_unchanged(
                    target_page,
                    signatures[page_index],
                    f"{label} 수정",
                )
                if page_index == doc.current_page:
                    selected_rect = new_rect
        except Exception:
            rollback_insert_edit_transaction(
                self,
                transaction,
                f"{label} 수정 실패 안전 복원",
            )
            raise

        self._selected_insert_highlight = {
            "doc_id": id(doc),
            "page_index": doc.current_page,
            "rect": selected_rect or fitz.Rect(annot.rect),
        }
        self._set_dirty(True)
        self.render_current_page(immediate=True)
        self.statusBar().showMessage(f"{label} 항목을 수정했습니다.", 6000)


__all__ = ["InsertVectorItemEditMixin"]
