from __future__ import annotations

from ._imports import *


class ReviewCompareMixin:
    def compare_pdf(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        other_path_str, _ = QFileDialog.getOpenFileName(self, "비교할 PDF 선택", "", "PDF 파일 (*.pdf)")
        if not other_path_str:
            return
        other_path = Path(other_path_str)
        try:
            with fitz.open(other_path) as other:
                if other.needs_pass:
                    password, ok = QInputDialog.getText(self, "암호 PDF", f"{other_path.name}\n비밀번호를 입력하세요.")
                    if not ok or not other.authenticate(password):
                        QMessageBox.warning(self, "PDF 비교", "비교 PDF의 비밀번호가 맞지 않습니다.")
                        return
                max_pages = max(doc.page_count, other.page_count)
                lines = ["Sunrise PDF Editor 기본 비교 보고서", f"기준 PDF: {doc.file_name}", f"비교 PDF: {other_path.name}", ""]
                lines.append(f"페이지 수: {doc.page_count} / {other.page_count}")
                diff_pages = []
                for i in range(max_pages):
                    if i >= doc.page_count or i >= other.page_count:
                        diff_pages.append(f"{i+1}쪽: 한쪽 문서에만 존재")
                        continue
                    p1 = doc.doc.load_page(i)
                    p2 = other.load_page(i)
                    t1 = self._safe_page_text(doc.doc, i)
                    t2 = self._safe_page_text(other, i)
                    h1 = hashlib.sha256(t1.encode("utf-8", errors="ignore")).hexdigest()
                    h2 = hashlib.sha256(t2.encode("utf-8", errors="ignore")).hexdigest()
                    size_changed = abs(p1.rect.width - p2.rect.width) > 0.5 or abs(p1.rect.height - p2.rect.height) > 0.5
                    if h1 != h2 or size_changed or p1.rotation != p2.rotation:
                        reasons = []
                        if h1 != h2:
                            reasons.append("텍스트 차이")
                        if size_changed:
                            reasons.append("페이지 크기 차이")
                        if p1.rotation != p2.rotation:
                            reasons.append("회전 차이")
                        diff_pages.append(f"{i+1}쪽: {', '.join(reasons)}")
                if diff_pages:
                    lines.append("")
                    lines.append(f"차이 페이지: {len(diff_pages)}개")
                    lines.extend(diff_pages[:500])
                    if len(diff_pages) > 500:
                        lines.append(f"... {len(diff_pages) - 500}개 항목 생략")
                else:
                    lines.append("")
                    lines.append("텍스트/페이지 크기/회전 기준 차이가 발견되지 않았습니다.")
                lines.append("")
                lines.append("주의: 이 기능은 Acrobat Pro의 시각적 문서 비교와 동일하지 않습니다. 텍스트, 페이지 수, 크기, 회전 기반의 업무용 기본 비교입니다.")
                report = "\n".join(lines)
            from ...ui.theme import apply_dialog_light_palette
            dialog = QDialog(self)
            dialog.setWindowTitle("PDF 비교 결과")
            dialog.resize(780, 620)
            apply_dialog_light_palette(dialog)
            edit = QPlainTextEdit()
            edit.setReadOnly(True)
            edit.setPlainText(report)
            save_btn = QPushButton("보고서 저장")
            save_btn.setProperty("dialogPrimary", "1")
            close_btn = QPushButton("닫기")
            def save_report() -> None:
                out, _ = QFileDialog.getSaveFileName(self, "비교 보고서 저장", f"{doc.path.stem}_compare_report.txt", "텍스트 파일 (*.txt)")
                if out:
                    try:
                        from .output_integrity import write_new_report
                        write_new_report(Path(out), report)
                        QMessageBox.information(self, "보고서 저장", f"저장 완료:\n{out}")
                    except Exception as exc:
                        QMessageBox.critical(self, "보고서 저장 실패", str(exc))
            save_btn.clicked.connect(save_report)
            close_btn.clicked.connect(dialog.accept)
            btns = QHBoxLayout()
            btns.addStretch(1)
            btns.addWidget(save_btn)
            btns.addWidget(close_btn)
            layout = QVBoxLayout(dialog)
            layout.addWidget(edit, 1)
            layout.addLayout(btns)
            dialog.exec()
        except Exception as exc:
            logging.exception("compare pdf failed: %s", exc)
            QMessageBox.critical(self, "PDF 비교 실패", str(exc))
