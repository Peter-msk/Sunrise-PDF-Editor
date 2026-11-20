from __future__ import annotations

from ._imports import *


class ReviewSecurityReportMixin:
    def _security_scan_lines(self, pdf_doc) -> list[str]:
        lines: list[str] = []
        incomplete = False
        try:
            lines.append(f"페이지 수: {pdf_doc.page_count}")
            lines.append(f"암호 필요: {'예' if getattr(pdf_doc, 'needs_pass', False) else '아니오'}")
            perm = getattr(pdf_doc, "permissions", None)
            if perm is not None:
                lines.append(f"권한 플래그: {perm}")
            meta = pdf_doc.metadata or {}
            non_empty_meta = {k: v for k, v in meta.items() if v}
            lines.append(f"메타데이터 항목: {len(non_empty_meta)}개")
        except Exception as exc:
            incomplete = True
            lines.append(f"기본 정보 검사 실패: {exc}")

        annot_count = 0
        link_count = 0
        external_link_count = 0
        file_link_count = 0
        annot_types: dict[str, int] = {}
        try:
            for i in range(pdf_doc.page_count):
                page = pdf_doc.load_page(i)
                try:
                    links = page.get_links() or []
                    link_count += len(links)
                    for link in links:
                        uri = str(link.get("uri") or "")
                        file_value = str(link.get("file") or "")
                        if uri.lower().startswith(("http://", "https://", "mailto:", "ftp://")):
                            external_link_count += 1
                        if file_value:
                            file_link_count += 1
                except Exception as exc:
                    incomplete = True
                    lines.append(f"{i+1}쪽 링크 검사 실패: {exc}")
                try:
                    annot = page.first_annot
                    while annot:
                        annot_count += 1
                        annot_type = annot.type[1] if annot.type else "Annot"
                        annot_types[annot_type] = annot_types.get(annot_type, 0) + 1
                        annot = annot.next
                except Exception as exc:
                    incomplete = True
                    lines.append(f"{i+1}쪽 주석 검사 실패: {exc}")
            lines.append(f"주석/삽입 객체 수: {annot_count}")
            if annot_types:
                lines.append("주석 유형: " + ", ".join(f"{k} {v}건" for k, v in sorted(annot_types.items())))
            lines.append(f"링크 수: {link_count}")
            lines.append(f"외부 URI 링크: {external_link_count}")
            lines.append(f"파일 링크: {file_link_count}")
        except Exception as exc:
            incomplete = True
            lines.append(f"페이지 객체 검사 실패: {exc}")

        try:
            embedded_count = int(pdf_doc.embfile_count()) if hasattr(pdf_doc, "embfile_count") else 0
            lines.append(f"내장 첨부파일: {embedded_count}개")
        except Exception as exc:
            incomplete = True
            lines.append(f"내장 첨부파일 검사 실패: {exc}")

        flags = {"/JavaScript": 0, "/JS": 0, "/OpenAction": 0, "/AA": 0, "/Launch": 0, "/EmbeddedFile": 0, "/URI": 0, "/AcroForm": 0, "/Sig": 0, "/RichMedia": 0, "/SubmitForm": 0}
        scanned = 0
        try:
            xref_len = int(pdf_doc.xref_length())
            limit = min(xref_len, MAX_SECURITY_SCAN_XREFS)
            for xref in range(1, limit):
                scanned += 1
                try:
                    obj = pdf_doc.xref_object(xref, compressed=False) or ""
                except Exception:
                    incomplete = True
                    continue
                for marker in flags:
                    if marker in obj:
                        flags[marker] += 1
            lines.append(f"저수준 객체 검사: {scanned}개 xref 검사")
            for marker, count in flags.items():
                if count:
                    lines.append(f"주의: {marker} 패턴 {count}건 발견")
            if not any(flags.values()):
                lines.append("저수준 객체 위험 패턴: 발견 없음")
            if int(pdf_doc.xref_length()) > MAX_SECURITY_SCAN_XREFS:
                incomplete = True
                lines.append(f"참고: xref가 많아 최초 {MAX_SECURITY_SCAN_XREFS}개만 검사했습니다.")
        except Exception as exc:
            incomplete = True
            lines.append(f"저수준 객체 검사 실패: {exc}")
        lines.append("")
        risk_points = 0
        warning_markers = ["/JavaScript", "/JS", "/OpenAction", "/AA", "/Launch", "/EmbeddedFile", "/RichMedia", "/SubmitForm"]
        for marker in warning_markers:
            try:
                risk_points += int(flags.get(marker, 0))
            except Exception:
                pass
        if external_link_count:
            risk_points += 1
        if annot_count:
            risk_points += 1
        if incomplete:
            lines.append("종합 판단: 검사 불완전 - 일부 객체 검사 실패 또는 범위 제한으로 안전 판정을 보류합니다.")
        elif risk_points >= 3:
            lines.append("종합 판단: 주의 필요 - 배포 전 문서 정리/링크/첨부/JavaScript 여부를 확인하세요.")
        elif risk_points >= 1:
            lines.append("종합 판단: 확인 권장 - 주석, 링크 또는 잠재 위험 패턴이 있습니다.")
        else:
            lines.append("종합 판단: 일반 점검 기준 특이 위험 패턴이 발견되지 않았습니다.")
        lines.append("권장 조치: 외부 배포 전 메타데이터 제거, 첨부파일 확인, JavaScript/OpenAction 패턴 확인, 주석 잔존 여부 확인을 권장합니다.")
        lines.append("")
        lines.append("주의: 이 검사는 업무용 사전 점검입니다. Acrobat 수준의 샌드박스/악성 PDF 정적분석/전자서명 검증을 대체하지 않습니다.")
        return lines

    def show_security_report(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        try:
            lines = [f"Sunrise PDF Editor 문서 보안 검사", f"문서: {doc.file_name}", f"검사 시각: {datetime.now().isoformat(timespec='seconds')}", ""]
            lines.extend(self._security_scan_lines(doc.doc))
            report = "\n".join(lines)
            from ...ui.theme import apply_dialog_light_palette
            dialog = QDialog(self)
            dialog.setWindowTitle("문서 보안 검사")
            dialog.resize(780, 620)
            apply_dialog_light_palette(dialog)
            edit = QPlainTextEdit()
            edit.setReadOnly(True)
            edit.setPlainText(report)
            save_btn = QPushButton("보고서 저장")
            save_btn.setProperty("dialogPrimary", "1")
            close_btn = QPushButton("닫기")
            def save_report() -> None:
                out, _ = QFileDialog.getSaveFileName(self, "보안 검사 보고서 저장", f"{doc.path.stem}_security_report.txt", "텍스트 파일 (*.txt)")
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
            logging.exception("security report failed: %s", exc)
            QMessageBox.critical(self, "문서 보안 검사 실패", str(exc))
