from __future__ import annotations

from ._imports import *


class PageNormalizeWorkbenchMixin:
    def _fit_rect_inside_page(self, src_rect: fitz.Rect, page_w: float, page_h: float, margin_pt: float, fit_mode: str) -> fitz.Rect:
        content = fitz.Rect(margin_pt, margin_pt, page_w - margin_pt, page_h - margin_pt)
        if content.width <= 1 or content.height <= 1:
            content = fitz.Rect(0, 0, page_w, page_h)
        if fit_mode == "stretch":
            return content
        scale_x = content.width / max(1.0, float(src_rect.width))
        scale_y = content.height / max(1.0, float(src_rect.height))
        scale = max(scale_x, scale_y) if fit_mode == "cover" else min(scale_x, scale_y)
        draw_w = float(src_rect.width) * scale
        draw_h = float(src_rect.height) * scale
        x0 = content.x0 + (content.width - draw_w) / 2.0
        y0 = content.y0 + (content.height - draw_h) / 2.0
        return fitz.Rect(x0, y0, x0 + draw_w, y0 + draw_h)

    def normalize_page_size_by_dialog(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        selected = sorted(set(self.selected_page_indices()))
        selected = [i for i in selected if 0 <= i < doc.page_count]
        dialog = PageSizeNormalizeDialog(doc.page_count, len(selected), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        target_pages = selected if dialog.scope() == "selected" and selected else list(range(doc.page_count))
        if not target_pages:
            QMessageBox.information(self, "페이지 크기 통일", "적용할 페이지가 없습니다.")
            return
        result = QMessageBox.question(
            self,
            "페이지 크기 통일",
            "선택한 페이지를 새 페이지 크기에 맞춰 다시 배치합니다.\n"
            "일부 주석/양식은 평탄화될 수 있습니다. 계속할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        # show_pdf_page() creates flattened page artwork in a new document.
        # Do not silently discard document-level resources or OCG layers.
        if (bool(getattr(doc, "onmap_mode", False))
                or bool(getattr(doc.doc, "is_form_pdf", False))
                or bool(doc.doc.get_ocgs())):
            QMessageBox.warning(self, "페이지 크기 통일", "온맵/양식 PDF는 레이어 또는 양식 구조가 손상될 수 있어 이 작업을 지원하지 않습니다.")
            return
        if doc.doc.embfile_count() or doc.doc.get_toc():
            QMessageBox.warning(self, "페이지 크기 통일", "첨부파일 또는 북마크가 있는 PDF는 문서 구조 보호를 위해 크기 통일을 중단했습니다.")
            return
        if any(page.first_annot is not None or bool(page.get_links()) for page in doc.doc):
            QMessageBox.warning(self, "페이지 크기 통일", "주석 또는 링크가 있는 PDF는 정보 손실 위험으로 크기 통일을 중단했습니다.")
            return
        target_set = set(target_pages)
        page_w, page_h = self._pdf_page_size_from_mode(dialog.size_mode(), doc, doc.current_page)
        margin_pt = float(dialog.margin_mm()) * 72.0 / 25.4
        new_doc = fitz.open()
        progress = QProgressDialog("페이지 크기를 통일하는 중...", "취소", 0, doc.page_count, self)
        progress.setWindowTitle(APP_NAME)
        progress.setMinimumDuration(500)
        canceled = False
        try:
            for i in range(doc.page_count):
                progress.setValue(i)
                QApplication.processEvents()
                if progress.wasCanceled():
                    canceled = True
                    break
                if i not in target_set:
                    new_doc.insert_pdf(doc.doc, from_page=i, to_page=i)
                    continue
                src_page = doc.doc.load_page(i)
                src_rect = src_page.rect
                page = new_doc.new_page(width=page_w, height=page_h)
                target_rect = self._fit_rect_inside_page(src_rect, page_w, page_h, margin_pt, dialog.fit_mode())
                # keep_proportion=False is intentional because target_rect already
                # encodes contain/cover/stretch semantics.
                page.show_pdf_page(target_rect, doc.doc, i, keep_proportion=False)
            progress.setValue(doc.page_count)
            progress.close()
            if canceled or new_doc.page_count <= 0:
                new_doc.close()
                return
            previous_snapshots = len(doc.undo_stack)
            self.save_snapshot()
            if len(doc.undo_stack) <= previous_snapshots:
                new_doc.close()
                QMessageBox.warning(self, "페이지 크기 통일", "Undo 스냅샷을 만들 수 없어 작업을 중단했습니다.")
                return
            new_doc.set_metadata(doc.doc.metadata)
            old_doc = doc.doc
            doc.doc = new_doc
            try:
                old_doc.close()
            except Exception:
                pass
            doc.current_page = max(0, min(doc.current_page, doc.page_count - 1))
            self._invalidate_after_page_clipboard_paste(doc)
            self._set_dirty(True)
            self.refresh_left_panels()
            self.render_current_page(immediate=True)
            QMessageBox.information(self, "페이지 크기 통일", f"{len(target_pages)}개 페이지의 크기를 통일했습니다.")
        except Exception as exc:
            try:
                progress.close()
            except Exception:
                pass
            try:
                new_doc.close()
            except Exception:
                pass
            logging.exception("normalize page size failed: %s", exc)
            QMessageBox.critical(self, "페이지 크기 통일 실패", str(exc))
