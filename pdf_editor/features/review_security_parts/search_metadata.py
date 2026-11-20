from __future__ import annotations

from ._imports import *


class ReviewSearchMetadataMixin:
    def search_text_report(self) -> None:
        """Non-destructive text search. Unlike highlight, this does not modify the PDF."""
        doc = self.active_doc()
        if doc is None:
            return
        term, ok = QInputDialog.getText(self, "문서 검색", "검색할 텍스트")
        term = term.strip()
        if not ok or not term:
            return
        indexes = self._choose_page_indexes("검색 페이지 범위", default=f"1-{doc.page_count}")
        if indexes is None:
            return
        try:
            lines = [f"검색어: {term}", f"문서: {doc.file_name}", ""]
            panel_results: list[dict] = []
            total = 0
            first_page = None
            progress = QProgressDialog("문서 검색 중...", "취소", 0, len(indexes), self)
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
                rects = page.search_for(term)
                if rects:
                    total += len(rects)
                    first_page = page_index if first_page is None else first_page
                    snippet = self._safe_page_text(doc.doc, page_index).replace("\r", " ").replace("\n", " ")
                    hit_at = snippet.lower().find(term.lower())
                    if hit_at >= 0:
                        snippet = snippet[max(0, hit_at - 50): hit_at + len(term) + 80]
                    else:
                        snippet = "텍스트 위치는 찾았으나 미리보기 문장을 만들지 못했습니다."
                    lines.append(f"{page_index + 1}쪽: {len(rects)}건")
                    lines.append(f"  {snippet[:220]}")
                    panel_results.append({"page_index": page_index, "count": len(rects), "snippet": snippet[:500], "term": term})
            if not cancelled:
                progress.setValue(len(indexes))
            if hasattr(self, "search_results_panel"):
                self.search_results_panel.set_results(term, panel_results)
            if panel_results and hasattr(self, "show_left_panel"):
                self.show_left_panel("search")
            lines.insert(2, f"검색 결과: {total}건" + (" (취소됨: 처리한 페이지의 부분 결과)" if cancelled else ""))
            if first_page is not None:
                doc.current_page = first_page
                self.render_current_page(immediate=True)
            from ...ui.theme import apply_dialog_light_palette
            view = QDialog(self)
            view.setWindowTitle("문서 검색 결과")
            view.resize(760, 560)
            apply_dialog_light_palette(view)
            edit = QPlainTextEdit()
            edit.setReadOnly(True)
            edit.setPlainText("\n".join(lines))
            close_btn = QPushButton("닫기")
            close_btn.setProperty("dialogPrimary", "1")
            close_btn.clicked.connect(view.accept)
            layout = QVBoxLayout(view)
            layout.addWidget(edit, 1)
            layout.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignRight)
            view.exec()
        except Exception as exc:
            logging.exception("search text failed: %s", exc)
            QMessageBox.critical(self, "문서 검색 실패", str(exc))

    def compress_pdf(self) -> None:
        """Attachment-size PDF compression; writes a separate, verified copy."""
        from ...dialog_pdf_compress import PdfCompressionDialog
        from ...pdf_compression import compress_pdf_copy, CompressionSafetyError, CompressionNotBeneficial

        doc = self.active_doc()
        if doc is None:
            return
        try:
            before = doc.path.stat().st_size if doc.path.exists() else 0
        except OSError:
            before = 0
        suggested = doc.path.with_name(f"{doc.path.stem}_compressed.pdf")
        dialog = PdfCompressionDialog(doc.file_name, before, str(suggested), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        out_path = self._derived_pdf_output_path(dialog.output_path(), doc.path, "PDF 용량 압축")
        if out_path is None:
            return
        if out_path.exists():
            # Never silently overwrite another PDF, even if chosen through a
            # native file dialog. Pick a new name before compression begins.
            out_path = self._next_available_output_path(out_path)
            QMessageBox.information(self, "기존 파일 보존", f"기존 결과 파일을 보호하기 위해 다음 이름으로 저장합니다:\n{out_path}")
        # Do not disable UI until after the modal has completed. A very large
        # PDF may still take time to optimize; the current R05 implementation
        # deliberately avoids background writes to the active document.
        result = None
        failure = None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = compress_pdf_copy(
                doc.doc, out_path, preset=dialog.preset(),
                target_mb=dialog.target_mb(),
                protected_paths=tuple(
                    [doc.path] + [w.path for w in list(getattr(self, "work_docs", []) or [])]
                ),
                reference_bytes=before if before > 0 and not bool(getattr(doc.doc, "is_dirty", False)) else None,
            )
        except Exception as exc:
            failure = exc
            logging.exception("PDF compression failed: %s", exc)
        finally:
            QApplication.restoreOverrideCursor()
        if failure is not None:
            if isinstance(failure, CompressionNotBeneficial):
                QMessageBox.information(self, "압축 효과 없음", str(failure))
            else:
                QMessageBox.critical(self, "PDF 압축 실패", str(failure))
            return
        if result is None:
            return
        actual_original = before if not bool(getattr(doc.doc, "is_dirty", False)) else 0
        if actual_original > 0:
            reduction = 100 * (actual_original - result.output_bytes) / actual_original
            size_line = (
                f"원본 파일: {actual_original / 1048576:.2f} MB\n"
                f"압축 결과: {result.output_bytes / 1048576:.2f} MB\n"
                f"원본 파일 대비 용량 변화: {reduction:+.1f}% 감소"
            )
        else:
            size_line = f"결과: {result.output_bytes / 1048576:.2f} MB"
        target_line = (
            "\n목표 용량 충족" if result.target_met else
            "\n목표 용량 미달성 — 원본 손상 없이 저장했습니다."
        ) if result.target_met is not None else ""
        feature_line = (
            "\n보존 확인: " + ", ".join(result.protected_features)
            if result.protected_features else ""
        )
        method_label = {
            "lossless": "화질 유지", "balanced": "균형",
            "strong": "높은 압축", "strong-target": "높은 압축(추가 최적화)",
        }.get(result.preset_used, result.preset_used)
        QMessageBox.information(
            self, "PDF 압축 결과",
            f"저장 경로: {result.output_path}\n\n{size_line}"
            f"\n페이지: {result.page_count}쪽 / 적용 방식: {method_label}"
            f"{target_line}{feature_line}\n\n원본 PDF 파일은 변경하지 않았습니다.",
        )

    def edit_metadata(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        fields = ["title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate"]
        current = doc.doc.metadata or {}
        from ...ui.theme import apply_dialog_light_palette
        dialog = QDialog(self)
        dialog.setWindowTitle("메타데이터 편집")
        dialog.resize(760, 420)
        apply_dialog_light_palette(dialog)
        table = QTableWidget(len(fields), 2)
        table.setHorizontalHeaderLabels(["항목", "값"])
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        for row, key in enumerate(fields):
            key_item = QTableWidgetItem(key)
            key_item.setFlags(key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, 0, key_item)
            table.setItem(row, 1, QTableWidgetItem(str(current.get(key) or "")))
        ok_btn = QPushButton("저장")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("PDF 메타데이터를 수정합니다. 저장 후 PDF 파일을 다시 저장해야 파일에 반영됩니다."))
        layout.addWidget(table, 1)
        layout.addLayout(btns)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            from ..document_structure_transaction import structure_edit_transaction
            new_meta = dict(current)
            for row, key in enumerate(fields):
                item = table.item(row, 1)
                new_meta[key] = item.text().strip() if item else ""
            if all(str(new_meta.get(key) or "") == str(current.get(key) or "") for key in fields):
                return
            with structure_edit_transaction(self):
                doc.doc.set_metadata(new_meta)
                self._set_dirty(True)
            self.update_info_panel()
            QMessageBox.information(self, "메타데이터 편집", "메타데이터를 수정했습니다. PDF 저장을 실행해야 파일에 반영됩니다.")
        except Exception as exc:
            logging.exception("metadata edit failed: %s", exc)
            QMessageBox.critical(self, "메타데이터 편집 실패", str(exc))
