from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from .edit_transaction import (
    begin_insert_edit_transaction, rollback_insert_edit_transaction,
    discard_empty_insert_edit_transaction,
)

class InsertWatermarkRedactMixin:
    """Split section for InsertOpsMixin: watermark_redact."""

    def add_watermark(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        dialog = StyledTextDialog(
            "워터마크", "워터마크 문구", default_text="DRAFT", default_size=42,
            default_color=QColor(115, 115, 115), include_opacity=True, default_opacity=0.35,
            preview_alignment=1,
            preview_hint="문구·공백·색상·투명도·위치·회전을 한 화면에서 확인합니다.",
            include_watermark_options=True, default_position="중앙", default_rotation=0,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        watermark_text = values["text"]
        if not watermark_text.strip():
            return
        indexes = self._choose_page_indexes("워터마크 적용 범위")
        if indexes is None:
            return

        position = values.get("position")
        if position not in {"중앙", "상단", "하단"}:
            position, ok = QInputDialog.getItem(self, "워터마크 위치", "위치", ["중앙", "상단", "하단"], 0, False)
            if not ok:
                return
        rotation_value = values.get("rotation")
        if rotation_value is None:
            rotation_text, ok = QInputDialog.getItem(self, "워터마크 회전", "회전 각도", ["0", "90", "180", "270"], 0, False)
            if not ok:
                return
            rotation_value = rotation_text

        try:
            transaction = begin_insert_edit_transaction(self)
        except Exception as exc:
            QMessageBox.warning(self, "워터마크 중단", str(exc))
            return
        try:
            font_size = float(values["font_size"])
            opacity = float(values["opacity"])
            rotate = int(rotation_value or 0) % 360
            group_id = uuid.uuid4().hex
            inserted = 0
            progress = QProgressDialog("워터마크 삽입 중...", "취소", 0, len(indexes), self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            cancelled = False
            for pos, page_index in enumerate(indexes):
                progress.setValue(pos)
                QApplication.processEvents()
                if progress.wasCanceled():
                    cancelled = True
                    break
                page = doc.doc.load_page(page_index)
                display_box = self._watermark_box(
                    self._page_display_bounds(page),
                    40,
                    max(font_size * 2.2, 48),
                    str(position),
                    rotate=rotate,
                )
                box = self._display_rect_to_page_rect(page, display_box)
                annot = self._add_freetext_annotation(
                    page, box, watermark_text, font_size=font_size,
                    text_color=values["text_color"], align=1, fill_color=None,
                    opacity=opacity, font_family=values["font_family"],
                    subject=self._new_insert_subject("Watermark"), rotate=rotate,
                    metadata_extra={
                        "item_kind": "Watermark",
                        "group_id": group_id,
                        "position": str(position),
                    },
                )
                if annot is None or page.load_annot(int(annot.xref)) is None:
                    raise RuntimeError("워터마크가 PDF에 실제로 생성되지 않았습니다.")
                inserted += 1
            progress.setValue(len(indexes))
            if inserted:
                self._set_dirty(True)
                self.render_current_page(immediate=True)
            else:
                discard_empty_insert_edit_transaction(self, transaction)
            if cancelled:
                QMessageBox.information(self, "워터마크 취소", f"작업을 중단했습니다. 완료된 {inserted}개 페이지의 워터마크만 남았습니다.")
            elif inserted:
                QMessageBox.information(self, "워터마크 완료", f"{inserted}개 페이지에 워터마크를 삽입했습니다.")
        except Exception as exc:
            logging.exception("watermark failed: %s", exc)
            if not rollback_insert_edit_transaction(self, transaction, "워터마크 삽입 오류 복원"):
                logging.error("watermark rollback unavailable")
            QMessageBox.critical(self, "워터마크 실패", str(exc))

    def highlight_text(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        term, ok = QInputDialog.getText(self, "검색어 하이라이트", "하이라이트할 검색어")
        if not ok or not term.strip():
            return
        indexes = self._choose_page_indexes("하이라이트 적용 범위")
        if indexes is None:
            return
        # Search first: zero matches must not consume Undo or mark a PDF dirty.
        try:
            found = [(index, list(doc.doc.load_page(index).search_for(term.strip()))) for index in indexes]
            if not any(rects for _, rects in found):
                QMessageBox.information(self, "하이라이트", "일치하는 검색어가 없습니다. 변경하지 않았습니다.")
                return
            transaction = begin_insert_edit_transaction(self)
        except Exception as exc:
            QMessageBox.warning(self, "하이라이트 중단", str(exc))
            return
        try:
            count = 0
            for page_index, rects in found:
                page = doc.doc.load_page(page_index)
                for rect in rects:
                    annot = page.add_highlight_annot(rect)
                    if annot is None:
                        raise RuntimeError("하이라이트 주석 생성에 실패했습니다.")
                    annot.update()
                    count += 1
                if rects:
                    self._refresh_vector_text_appearances(page)
            self._set_dirty(True)
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "하이라이트 완료", f"{count}개 위치를 하이라이트했습니다.")
        except Exception as exc:
            rollback_insert_edit_transaction(self, transaction, "하이라이트 실패 안전 복원")
            QMessageBox.critical(self, "하이라이트 실패", str(exc))

    def redact_text(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        term, ok = QInputDialog.getText(self, "검색어 Redaction", "삭제할 검색어")
        if not ok or not term.strip():
            return
        result = QMessageBox.question(
            self, "Redaction 확인",
            "검색된 텍스트를 작업본에서 실제로 제거합니다. 원본 파일은 변경하지 않습니다. 계속할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        indexes = self._choose_page_indexes("Redaction 적용 범위")
        if indexes is None:
            return
        try:
            found = [(index, list(doc.doc.load_page(index).search_for(term.strip()))) for index in indexes]
            if not any(rects for _, rects in found):
                QMessageBox.information(self, "Redaction", "일치하는 검색어가 없습니다. 변경하지 않았습니다.")
                return
            transaction = begin_insert_edit_transaction(self)
        except Exception as exc:
            QMessageBox.warning(self, "Redaction 중단", str(exc))
            return
        try:
            count = 0
            for page_index, rects in found:
                if not rects:
                    continue
                page = doc.doc.load_page(page_index)
                for rect in rects:
                    annot = page.add_redact_annot(rect, fill=(0, 0, 0))
                    if annot is None:
                        raise RuntimeError("Redaction 표식 생성에 실패했습니다.")
                    count += 1
                page.apply_redactions()
                # All matched terms must be gone from PDF text extraction.
                if page.search_for(term.strip()):
                    raise RuntimeError("Redaction 후에도 검색어가 남아 있어 결과를 복구합니다.")
                self._refresh_vector_text_appearances(page)
            self._set_dirty(True)
            self.render_current_page(immediate=True)
            QMessageBox.information(
                self, "Redaction 완료",
                f"{count}개 위치를 작업본에서 삭제했습니다. 민감정보 폐기를 위해서는 새 파일로 전체 재작성 저장하고 재열기 검증이 필요합니다.",
            )
        except Exception as exc:
            rollback_insert_edit_transaction(self, transaction, "Redaction 실패 안전 복원")
            QMessageBox.critical(self, "Redaction 실패", str(exc))
