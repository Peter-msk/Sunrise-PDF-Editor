from __future__ import annotations

from ._imports import *


class PageCleanupWorkbenchMixin:
    def _page_blank_ratio(self, page: fitz.Page, dpi: int = 36) -> float:
        """Return approximate white-pixel ratio for a page in [0, 1]."""
        pix = page.get_pixmap(matrix=fitz.Matrix(float(dpi) / 72.0, float(dpi) / 72.0), alpha=False, colorspace=fitz.csRGB)
        data = pix.samples
        if not data:
            return 0.0
        total = len(data) // max(1, pix.n)
        if total <= 0:
            return 0.0
        white = 0
        n = int(pix.n)
        # Treat near-white pixels as blank; scanning noise remains tolerated.
        for i in range(0, len(data), n):
            if data[i] >= 248 and data[i + 1] >= 248 and data[i + 2] >= 248:
                white += 1
        return float(white) / float(total)

    def delete_blank_pages_by_dialog(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        selected = sorted(set(self.selected_page_indices()))
        selected = [i for i in selected if 0 <= i < doc.page_count]
        dialog = BlankPageCleanupDialog(doc.page_count, len(selected), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        candidates = selected if dialog.scope() == "selected" and selected else list(range(doc.page_count))
        if not candidates:
            QMessageBox.information(self, "빈 페이지 감지/삭제", "검사할 페이지가 없습니다.")
            return
        threshold = float(dialog.threshold_percent()) / 100.0
        progress = QProgressDialog("빈 페이지를 검사 중...", "취소", 0, len(candidates), self)
        progress.setWindowTitle(APP_NAME)
        progress.setMinimumDuration(500)
        blank_pages: list[int] = []
        try:
            for pos, page_index in enumerate(candidates):
                progress.setValue(pos)
                QApplication.processEvents()
                if progress.wasCanceled():
                    break
                ratio = self._page_blank_ratio(doc.doc.load_page(page_index), dialog.dpi())
                if ratio >= threshold:
                    blank_pages.append(page_index)
            progress.setValue(len(candidates))
            progress.close()
            if not blank_pages:
                QMessageBox.information(self, "빈 페이지 감지/삭제", "빈 페이지로 판단된 페이지가 없습니다.")
                return
            page_text = ", ".join(str(i + 1) for i in blank_pages[:30])
            if len(blank_pages) > 30:
                page_text += f" 외 {len(blank_pages) - 30}쪽"
            if len(blank_pages) >= doc.page_count:
                QMessageBox.warning(self, "빈 페이지 감지/삭제", "모든 페이지가 빈 페이지로 감지되어 삭제하지 않았습니다.")
                return
            if dialog.confirm_before_delete():
                result = QMessageBox.question(
                    self,
                    "빈 페이지 삭제 확인",
                    f"다음 {len(blank_pages)}개 페이지를 삭제할까요?\n\n{page_text}",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if result != QMessageBox.StandardButton.Yes:
                    return
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                raise RuntimeError("원본 보호용 Undo 스냅샷을 만들 수 없어 빈 페이지 삭제를 중단했습니다.")
            for page_index in sorted(blank_pages, reverse=True):
                doc.doc.delete_page(page_index)
            doc.current_page = max(0, min((blank_pages[0] if blank_pages else doc.current_page), doc.page_count - 1))
            self._invalidate_after_page_clipboard_paste(doc)
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "빈 페이지 감지/삭제", f"빈 페이지 {len(blank_pages)}쪽을 삭제했습니다.")
        except Exception as exc:
            if 'previous_snapshots' in locals() and len(doc.undo_stack) > previous_snapshots:
                self.restore_last_snapshot_for_safety("빈 페이지 삭제 실패 안전 복원")
            try:
                progress.close()
            except Exception:
                pass
            logging.exception("delete blank pages failed: %s", exc)
            QMessageBox.critical(self, "빈 페이지 감지/삭제 실패", str(exc))
