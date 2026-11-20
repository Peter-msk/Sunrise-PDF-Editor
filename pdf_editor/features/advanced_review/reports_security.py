from __future__ import annotations

from ...common import *
from ...diagnostics.runtime_health import collect_runtime_health, format_runtime_health_report
from ...widgets import *
from ...dialogs import *

class AdvancedReviewReportsSecurityMixin:
    """Split section for AdvancedReviewOpsMixin: reports_security."""

    def comment_summary_report(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        try:
            rows = []
            type_counts: dict[str, int] = {}
            author_counts: dict[str, int] = {}
            for page_index in range(doc.page_count):
                page = doc.doc.load_page(page_index)
                annot = page.first_annot
                while annot is not None:
                    info = annot.info or {}
                    annot_type = annot.type[1] if annot.type else "Annot"
                    author = str(info.get("title") or info.get("author") or "").strip()
                    content = str(info.get("content") or info.get("subject") or "").replace("\r", " ").replace("\n", " ").strip()
                    rect = getattr(annot, "rect", None)
                    rect_text = ""
                    try:
                        r = fitz.Rect(rect)
                        rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                    except Exception:
                        rect_text = "-"
                    rows.append({"page": page_index + 1, "type": annot_type, "author": author, "content": content, "rect": rect_text, "xref": int(getattr(annot, "xref", 0) or 0)})
                    type_counts[annot_type] = type_counts.get(annot_type, 0) + 1
                    if author:
                        author_counts[author] = author_counts.get(author, 0) + 1
                    annot = annot.next
            lines = [
                "Sunrise PDF Editor 주석 요약 리포트",
                f"문서: {doc.file_name}",
                f"생성 시각: {datetime.now().isoformat(timespec='seconds')}",
                f"전체 주석 수: {len(rows)}",
                "",
                "[유형별 집계]",
            ]
            if type_counts:
                lines.extend(f"- {k}: {v}건" for k, v in sorted(type_counts.items()))
            else:
                lines.append("- 주석 없음")
            lines.append("")
            lines.append("[작성자별 집계]")
            if author_counts:
                lines.extend(f"- {k}: {v}건" for k, v in sorted(author_counts.items()))
            else:
                lines.append("- 작성자 정보 없음")
            lines.append("")
            lines.append("[상세 목록]")
            for idx, row in enumerate(rows, 1):
                lines.append(f"{idx}. {row['page']}쪽 | {row['type']} | {row['author'] or '-'} | {row['content'] or '-'} | {row['rect']}")
            report = "\n".join(lines)
            self._show_text_report_dialog("주석 요약 리포트", report, f"{doc.path.stem}_comment_summary.txt")
            self.add_history("주석 요약 리포트 생성")
        except Exception as exc:
            logging.exception("comment summary failed: %s", exc)
            QMessageBox.critical(self, "주석 요약 리포트 실패", str(exc))

    def export_comment_summary_csv(self) -> None:
        doc = self.active_doc()
        panel = getattr(self, "comments_panel", None)
        if doc is None or panel is None:
            return
        rows = panel.all_comments()
        if not rows:
            QMessageBox.information(self, "주석 요약 CSV", "저장할 주석이 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "주석 요약 CSV 저장", f"{doc.path.stem}_comment_summary.csv", "CSV 파일 (*.csv)")
        if not out:
            return
        try:
            from ..review_security_parts.output_integrity import write_new_report_rows
            values = [["no", "page", "type", "author", "content", "xref"]]
            for no, row in enumerate(rows, 1):
                values.append([no, int(row.get("page_index", 0)) + 1, row.get("type", ""), row.get("author", ""), row.get("content", ""), row.get("xref", "")])
            write_new_report_rows(Path(out), values)
            QMessageBox.information(self, "주석 요약 CSV", f"저장 완료:\n{out}")
        except Exception as exc:
            QMessageBox.critical(self, "주석 요약 CSV 실패", str(exc))

    def distribution_cleanup_pdf(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        from ...ui.theme import apply_dialog_light_palette
        dialog = QDialog(self)
        dialog.setWindowTitle("배포 전 문서 클린업")
        dialog.resize(520, 360)
        apply_dialog_light_palette(dialog)
        meta_cb = QCheckBox("메타데이터 제거")
        annot_cb = QCheckBox("주석/삽입 객체 제거")
        link_cb = QCheckBox("링크 제거")
        attach_cb = QCheckBox("내장 첨부파일 제거")
        clean_cb = QCheckBox("PDF 정리 저장(clean/garbage/deflate)")
        for cb in (meta_cb, annot_cb, link_cb, attach_cb, clean_cb):
            cb.setChecked(True)
        notice = QLabel("원본을 직접 수정하지 않고 새 PDF로 저장합니다. 전자서명/양식/특수 PDF는 결과를 별도 확인하세요.")
        notice.setProperty("dialogInfoBox", "1")
        notice.setWordWrap(True)
        ok_btn = QPushButton("클린업 PDF 저장")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        btns = QHBoxLayout(); btns.addStretch(1); btns.addWidget(ok_btn); btns.addWidget(cancel_btn)
        layout = QVBoxLayout(dialog)
        layout.addWidget(notice)
        for cb in (meta_cb, annot_cb, link_cb, attach_cb, clean_cb):
            layout.addWidget(cb)
        layout.addStretch(1)
        layout.addLayout(btns)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        out, _ = QFileDialog.getSaveFileName(self, "배포용 PDF 저장", f"{doc.path.stem}_distribution_clean.pdf", "PDF 파일 (*.pdf)")
        if not out:
            return
        out_path = self._derived_pdf_output_path(out, doc.path, "배포용 PDF 저장")
        if out_path is None:
            return
        clone = None
        try:
            clone = fitz.open("pdf", doc.doc.tobytes(garbage=4, deflate=True))
            from ..review_security_parts.distribution_safety import (
                cleanup_clone_pdf, verify_cleanup_output,
            )
            options = dict(
                metadata=meta_cb.isChecked(), annotations=annot_cb.isChecked(),
                links=link_cb.isChecked(), attachments=attach_cb.isChecked(),
            )
            removed = cleanup_clone_pdf(clone, **options)
            save_kwargs = dict(garbage=4, deflate=True)
            if clean_cb.isChecked():
                save_kwargs["clean"] = True
            # Validate the serialized candidate BEFORE publishing it.
            from ..review_security_parts.output_integrity import publish_pdf_no_overwrite
            import uuid
            candidate = out_path.with_name(f".{out_path.stem}.g08_{uuid.uuid4().hex}.pdf")
            try:
                clone.save(candidate, **save_kwargs)
                with fitz.open(candidate) as verified:
                    if verified.page_count != clone.page_count:
                        raise RuntimeError("배포 결과 페이지 수 불일치")
                    verify_cleanup_output(verified, **options)
                publish_pdf_no_overwrite(candidate, out_path)
            finally:
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    logging.exception("distribution candidate cleanup failed")
            QMessageBox.information(
                self, "배포 전 클린업 완료",
                f"저장 완료:\n{out_path}\n\n제거 주석: {removed['annotations']}\n"
                f"제거 링크: {removed['links']}\n제거 첨부파일: {removed['attachments']}\n"
                "참고: 이 결과는 개인정보 완전 삭제 또는 악성 코드 무해화 인증이 아닙니다.",
            )
            self.add_history("배포 전 문서 클린업 저장")
        except Exception as exc:
            logging.exception("distribution cleanup failed: %s", exc)
            QMessageBox.critical(self, "배포 전 클린업 실패", str(exc))
        finally:
            if clone is not None:
                try:
                    clone.close()
                except Exception:
                    pass

    def privacy_scan_report(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        patterns = {
            "이메일": re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
            "전화번호": re.compile(r"(?:0\d{1,2}[-\s]?)?\d{3,4}[-\s]?\d{4}"),
            "주민등록번호 의심": re.compile(r"\b\d{6}[-\s]?[1-4]\d{6}\b"),
            "사업자등록번호 의심": re.compile(r"\b\d{3}[-\s]?\d{2}[-\s]?\d{5}\b"),
            "계좌번호 의심": re.compile(r"\b\d{2,6}[-\s]\d{2,6}[-\s]\d{2,8}(?:[-\s]\d{1,4})?\b"),
            "IP 주소": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
        }
        try:
            rows: list[dict] = []
            meta = doc.doc.metadata or {}
            for key, value in meta.items():
                if value:
                    value_s = str(value)
                    for label, rx in patterns.items():
                        for m in rx.finditer(value_s):
                            rows.append({"source": f"metadata:{key}", "page": "-", "type": label, "value": m.group(0), "context": value_s[:300]})
            progress = QProgressDialog("개인정보·민감정보 패턴 점검 중...", "취소", 0, doc.page_count, self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            cancelled = False
            for page_index in range(doc.page_count):
                progress.setValue(page_index)
                QApplication.processEvents()
                if progress.wasCanceled():
                    cancelled = True
                    break
                text = doc.doc.load_page(page_index).get_text("text") or ""
                compact = text.replace("\r", " ").replace("\n", " ")
                for label, rx in patterns.items():
                    for m in rx.finditer(compact):
                        start = max(0, m.start() - 50); end = min(len(compact), m.end() + 60)
                        rows.append({"source": "page_text", "page": page_index + 1, "type": label, "value": m.group(0), "context": compact[start:end]})
            if not cancelled:
                progress.setValue(doc.page_count)
            counts: dict[str, int] = {}
            for r in rows:
                counts[r["type"]] = counts.get(r["type"], 0) + 1
            lines = ["Sunrise PDF Editor 개인정보·민감정보 점검 리포트", f"문서: {doc.file_name}", f"생성 시각: {datetime.now().isoformat(timespec='seconds')}", "검사 상태: 취소됨 / 부분 결과만 표시" if cancelled else "검사 상태: 선택한 전체 범위 완료", "", "[유형별 집계]"]
            if counts:
                lines.extend(f"- {k}: {v}건" for k, v in sorted(counts.items()))
            else:
                lines.append("- 의심 패턴 없음")
            lines.append("")
            lines.append("[상세 목록]")
            for idx, r in enumerate(rows[:1000], 1):
                lines.append(f"{idx}. {r['page']} | {r['type']} | {r['value']} | {r['context']}")
            if len(rows) > 1000:
                lines.append(f"... {len(rows) - 1000}개 항목 생략")
            lines.append("")
            lines.append("주의: 정규식 기반 보조 점검이므로 실제 개인정보 포함 여부는 사용자가 최종 확인해야 합니다.")
            self._show_text_report_dialog("개인정보·민감정보 점검", "\n".join(lines), f"{doc.path.stem}_privacy_scan.txt")
            self.add_history("개인정보·민감정보 점검")
        except Exception as exc:
            logging.exception("privacy scan failed: %s", exc)
            QMessageBox.critical(self, "개인정보·민감정보 점검 실패", str(exc))

