from __future__ import annotations

from ._imports import *


class PageExtractWorkbenchMixin:
    def extract_odd_even_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        default = f"{doc.path.stem}_odd_pages.pdf"
        dialog = OddEvenExtractDialog(doc.page_count, default, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            mode = dialog.mode()
            indices = [i for i in range(doc.page_count) if ((i + 1) % 2 == 1 if mode == "odd" else (i + 1) % 2 == 0)]
            if not indices:
                QMessageBox.warning(self, "홀수/짝수 페이지 추출", "추출할 페이지가 없습니다.")
                return
            saved_path = self._save_page_indices_to_pdf(indices, dialog.output_path())
            if saved_path is None:
                return
            QMessageBox.information(self, "홀수/짝수 페이지 추출 완료", f"{len(indices)}개 페이지를 저장했습니다.\n\n{saved_path}")
        except Exception as exc:
            logging.exception("extract odd even pages failed: %s", exc)
            QMessageBox.critical(self, "홀수/짝수 페이지 추출 실패", str(exc))
