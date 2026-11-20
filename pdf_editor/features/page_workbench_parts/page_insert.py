from __future__ import annotations

from ...secure_io import close_document_source, open_secure_pdf
from ._imports import *


class PageInsertWorkbenchMixin:
    def insert_blank_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        dialog = BlankPageInsertDialog(doc.page_count, doc.current_page, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 빈 페이지 삽입을 중단했습니다.")
            pos = self._insert_position_from_location(doc, dialog.location())
            width, height = self._pdf_page_size_from_mode(dialog.size_mode(), doc, doc.current_page)
            for offset in range(dialog.count()):
                doc.doc.new_page(pno=pos + offset, width=width, height=height)
            doc.current_page = min(pos, doc.page_count - 1)
            self._reset_doc_render_state_after_page_edit(doc)
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "빈 페이지 삽입", f"빈 페이지 {dialog.count()}장을 삽입했습니다.")
        except Exception as exc:
            logging.exception("insert blank pages failed: %s", exc)
            if 'previous_snapshots' in locals() and len(doc.undo_stack) > previous_snapshots:
                self.restore_last_snapshot_for_safety("빈 페이지 삽입 실패 안전 복원")
            QMessageBox.critical(self, "빈 페이지 삽입 실패", str(exc))

    def duplicate_selected_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        indices = sorted(set(self.selected_page_indices()))
        if not indices:
            QMessageBox.information(self, "페이지 복제", "복제할 페이지를 선택하세요.")
            return
        try:
            temp_doc = fitz.open()
            try:
                for page_index in indices:
                    temp_doc.insert_pdf(doc.doc, from_page=page_index, to_page=page_index)
                pdf_bytes = temp_doc.tobytes(garbage=4, deflate=True)
            finally:
                temp_doc.close()
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 페이지 복제를 중단했습니다.")
            insert_at = max(indices) + 1
            src = fitz.open(stream=pdf_bytes, filetype="pdf")
            try:
                doc.doc.insert_pdf(src, start_at=insert_at)
            finally:
                src.close()
            doc.current_page = insert_at
            self._reset_doc_render_state_after_page_edit(doc)
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "페이지 복제", f"{len(indices)}개 페이지를 선택 범위 뒤에 복제했습니다.")
        except Exception as exc:
            logging.exception("duplicate selected pages failed: %s", exc)
            if 'previous_snapshots' in locals() and len(doc.undo_stack) > previous_snapshots:
                self.restore_last_snapshot_for_safety("페이지 복제 실패 안전 복원")
            QMessageBox.critical(self, "페이지 복제 실패", str(exc))

    def cut_selected_pages_to_clipboard(self) -> None:
        """Cut selected pages into the program-local page clipboard.

        This is the page-panel Ctrl+X path.  It first creates the same independent
        PDF byte clipboard used by Ctrl+C, then removes the selected source pages
        from the current document under one undo snapshot.
        """
        doc = self.active_doc()
        if doc is None:
            return
        indices = sorted(set(int(i) for i in self.selected_page_indices() if 0 <= int(i) < int(doc.page_count)))
        if not indices:
            QMessageBox.information(self, "페이지 잘라내기", "잘라낼 페이지를 선택하세요.")
            return
        if len(indices) >= int(doc.page_count):
            QMessageBox.warning(self, "페이지 잘라내기", "문서의 모든 페이지를 잘라낼 수는 없습니다. 최소 1쪽은 남아야 합니다.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("페이지 잘라내기")
        box.setText(f"선택한 {len(indices)}개 페이지를 내부 클립보드로 복사한 뒤 현재 작업본에서 제거할까요?")
        box.setInformativeText("원본 PDF 파일은 훼손되지 않으며, 변경 내용은 현재 편집 세션에만 반영됩니다.")
        cut_button = box.addButton("작업본에서 제거", QMessageBox.ButtonRole.AcceptRole)
        cancel_button = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        if box.clickedButton() is not cut_button:
            return
        if not self.copy_selected_pages_to_clipboard():
            return
        try:
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 잘라내기를 중단했습니다.")
            for page_index in sorted(indices, reverse=True):
                doc.doc.delete_page(page_index)
            doc.current_page = max(0, min(min(indices), doc.page_count - 1))
            self._invalidate_after_page_clipboard_paste(doc)
            self._set_dirty(True)
            self.refresh_left_panels()
            try:
                self.page_list.setCurrentRow(doc.current_page)
            except Exception:
                pass
            self.render_current_page(immediate=True)
            self.statusBar().showMessage(f"페이지 잘라내기 완료: {len(indices)}개", 5000)
        except Exception as exc:
            logging.exception("cut selected pages failed: %s", exc)
            if 'previous_snapshots' in locals() and len(doc.undo_stack) > previous_snapshots:
                self.restore_last_snapshot_for_safety("페이지 잘라내기 실패 안전 복원")
            QMessageBox.critical(self, "페이지 잘라내기 실패", str(exc))

    def insert_pages_from_pdf_by_dialog(self) -> None:
        """Insert a page range from another PDF into the active document."""
        target = self.active_doc()
        if target is None:
            return
        dialog = PageRangeInsertDialog(target.page_count, target.current_page, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        raw_source = str(dialog.source_path() or "").strip()
        if not raw_source:
            QMessageBox.warning(self, "다른 PDF 페이지 삽입", "원본 PDF 파일을 선택하세요.")
            return
        source_path = Path(raw_source)
        src = None
        secure_source = None
        try:
            try:
                src = fitz.open(raw_source)
            except Exception as first_exc:
                res = open_secure_pdf(raw_source, normal_error=first_exc)
                src = res.document
                secure_source = res.source
            indices = parse_page_ranges(dialog.page_range(), src.page_count)
            if not indices:
                QMessageBox.warning(self, "다른 PDF 페이지 삽입", "삽입할 페이지가 없습니다.")
                return
            insert_at = self._insert_position_from_location(target, dialog.location())
            start_at = -1 if insert_at >= target.page_count else max(0, insert_at)
            previous_snapshots = len(target.undo_stack)
            self.save_snapshot()
            if len(target.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 페이지 삽입을 중단했습니다.")
            try:
                for offset, page_index in enumerate(indices):
                    pos = -1 if start_at < 0 else start_at + offset
                    # Do not retry with links=False/annots=False. This silently
                    # discards real user data when copying an annotated page.
                    target.doc.insert_pdf(src, from_page=page_index, to_page=page_index, start_at=pos)
                target.current_page = max(0, min(insert_at, target.page_count - 1))
                self._invalidate_after_page_clipboard_paste(target)
                self._set_dirty(True)
                self.refresh_left_panels()
                try:
                    self.page_list.setCurrentRow(target.current_page)
                except Exception:
                    pass
                self.render_current_page(immediate=True)
                QMessageBox.information(self, "다른 PDF 페이지 삽입", f"{source_path.name}에서 {len(indices)}개 페이지를 삽입했습니다.")
            except Exception:
                if not self.restore_last_snapshot_for_safety("다른 PDF 페이지 삽입 실패 안전 복원"):
                    logging.critical("insert pages rollback unavailable; live document may be partially modified")
                raise
        except Exception as exc:
            logging.exception("insert pages from pdf failed: %s", exc)
            QMessageBox.critical(self, "다른 PDF 페이지 삽입 실패", str(exc))
        finally:
            if src is not None:
                try:
                    src.close()
                except Exception:
                    pass
            close_document_source(secure_source)
