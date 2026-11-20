from __future__ import annotations

from ._imports import *


class ReviewDocumentTransformMixin:
    def extract_text(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "텍스트 추출", f"{doc.path.stem}.txt", "텍스트 파일 (*.txt)")
        if not out:
            return
        try:
            from .output_integrity import write_new_report
            parts = []
            for i in range(doc.page_count):
                parts.append(f"\n\n===== Page {i + 1} =====\n")
                parts.append(doc.doc.load_page(i).get_text("text"))
            write_new_report(Path(out), "".join(parts))
            QMessageBox.information(self, "텍스트 추출 완료", out)
        except Exception as exc:
            QMessageBox.critical(self, "텍스트 추출 실패", str(exc))

    def normalize_pdf(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "PDF 정규화 저장", f"{doc.path.stem}_normalized.pdf", "PDF 파일 (*.pdf)")
        if not out:
            return
        out_path = self._derived_pdf_output_path(out, doc.path, "PDF 정규화 저장")
        if out_path is None:
            return
        try:
            if doc.doc.needs_pass:
                raise RuntimeError("암호화된 원본을 암호 없는 PDF로 정규화할 수 없습니다. 암호 저장 기능을 사용하세요.")
            self._save_pdf_atomic_copy(doc.doc, out_path, garbage=4, deflate=True, clean=True)
            QMessageBox.information(self, "정규화 완료", str(out_path))
        except Exception as exc:
            QMessageBox.critical(self, "정규화 실패", str(exc))

    def sanitize_pdf(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "문서 정리 저장", f"{doc.path.stem}_sanitized.pdf", "PDF 파일 (*.pdf)")
        if not out:
            return
        out_path = self._derived_pdf_output_path(out, doc.path, "문서 정리 저장")
        if out_path is None:
            return
        clone = None
        try:
            if doc.doc.needs_pass:
                raise RuntimeError("암호화된 원본을 암호 없는 PDF로 정리할 수 없습니다. 암호 저장 기능을 사용하세요.")
            # Never mutate the active document, even temporarily: a failed
            # restore could silently contaminate later user saves.
            clone = fitz.open(stream=doc.doc.tobytes(garbage=4, deflate=True), filetype="pdf")
            clone.set_metadata({})
            self._save_pdf_atomic_copy(clone, out_path, garbage=4, deflate=True, clean=True)
            QMessageBox.information(self, "문서 정리 완료", str(out_path))
        except Exception as exc:
            QMessageBox.critical(self, "문서 정리 실패", str(exc))
        finally:
            if clone is not None:
                clone.close()

    def save_encrypted(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        password, ok = QInputDialog.getText(self, "암호 저장", "새 PDF 암호", QLineEdit.Password)
        if not ok or not password:
            return
        out, _ = QFileDialog.getSaveFileName(self, "암호 PDF 저장", f"{doc.path.stem}_encrypted.pdf", "PDF 파일 (*.pdf)")
        if not out:
            return
        out_path = self._derived_pdf_output_path(out, doc.path, "암호 PDF 저장")
        if out_path is None:
            return
        try:
            self._save_pdf_atomic_copy(
                doc.doc, out_path, encryption=fitz.PDF_ENCRYPT_AES_256,
                owner_pw=password, user_pw=password, permissions=fitz.PDF_PERM_ACCESSIBILITY,
            )
            QMessageBox.information(self, "암호 저장 완료", str(out_path))
        except Exception as exc:
            QMessageBox.critical(self, "암호 저장 실패", str(exc))
