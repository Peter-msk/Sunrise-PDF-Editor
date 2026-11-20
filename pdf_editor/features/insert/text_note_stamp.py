from __future__ import annotations

from ...common import *
from ...dialogs import StyledTextDialog
from .edit_transaction import begin_insert_edit_transaction, rollback_insert_edit_transaction


class InsertTextNoteStampMixin:
    """Insert editable text, note, and stamp vector annotations."""

    _STYLED_INSERT_SPECS = {
        "Text": {
            "title": "텍스트 삽입", "label": "삽입할 텍스트", "size": 12,
            "color": QColor(0, 0, 0), "align": 0, "max_width": 360,
            "hint": "일반 텍스트의 실제 글꼴·크기·색상과 입력 공백을 확인합니다.",
        },
        "Note": {
            "title": "주석 삽입", "label": "주석 내용", "size": 11,
            "color": QColor(0, 0, 0), "align": 0, "max_width": 360,
            "hint": "주석 문구의 공백·줄바꿈과 표시 형태를 삽입 전에 확인합니다.",
        },
        "Stamp": {
            "title": "스탬프", "label": "스탬프 문구", "size": 22,
            "color": QColor(220, 0, 0), "align": 1, "max_width": 320,
            "hint": "스탬프는 가운데 정렬됩니다. 입력한 공백과 괄호 위치를 확인하세요.",
            "default_text": "검토",
        },
    }

    def _insert_styled_text_item(self, kind: str) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        spec = self._STYLED_INSERT_SPECS[kind]
        dialog = StyledTextDialog(
            spec["title"], spec["label"], default_text=spec.get("default_text", ""),
            default_size=spec["size"], default_color=spec["color"],
            preview_alignment=spec["align"], preview_hint=spec["hint"], parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        text = values["text"]
        if not text.strip():
            return
        try:
            transaction = begin_insert_edit_transaction(self)
        except Exception as exc:
            QMessageBox.warning(self, f"{spec['title']} 중단", str(exc))
            return
        try:
            page = doc.doc.load_page(doc.current_page)
            font_size = float(values["font_size"])
            display_rect = self._estimate_text_rect(
                72, 72, text, font_size, max_width=spec["max_width"],
                font_family=values["font_family"],
            )
            rect = self._display_rect_to_page_rect(page, display_rect)
            inserted = self._add_freetext_annotation(
                page, rect, text, font_size=font_size,
                text_color=values["text_color"], align=spec["align"],
                fill_color=None, opacity=1, font_family=values["font_family"],
                subject=self._new_insert_subject(kind),
                metadata_extra={"item_kind": kind},
            )
            if inserted is None or page.load_annot(int(inserted.xref)) is None:
                raise RuntimeError("삽입 항목이 PDF에 실제로 생성되지 않았습니다.")
            self._set_dirty(True)
            self.render_current_page(immediate=True)
            self.statusBar().showMessage(
                f"{spec['title']} 완료: PDF에 실제 항목이 생성됐습니다.", 5000
            )
        except Exception as exc:
            if not rollback_insert_edit_transaction(self, transaction, f"{spec['title']} 오류 복원"):
                logging.error("styled insert rollback unavailable; manual recovery required")
            QMessageBox.critical(self, f"{spec['title']} 실패", str(exc))

    def insert_text(self) -> None:
        self._insert_styled_text_item("Text")

    def insert_note(self) -> None:
        self._insert_styled_text_item("Note")

    def insert_stamp(self) -> None:
        self._insert_styled_text_item("Stamp")
