from __future__ import annotations

from ..common import *


class ReportExportHubOpsMixin:
    """Unified export/report bundle utilities for review and distribution workflows."""

    # ------------------------------------------------------------------
    # Shared collectors
    # ------------------------------------------------------------------
    def _report_safe_name(self, value: str, fallback: str = "report") -> str:
        text = re.sub(r"[\\/:*?\"<>|]+", "_", str(value or "").strip())
        text = re.sub(r"\s+", "_", text)
        return (text or fallback)[:120]

    def _collect_bookmark_rows(self, work_doc: PdfWorkDocument) -> list[dict]:
        rows: list[dict] = []
        try:
            for idx, row in enumerate(work_doc.doc.get_toc(simple=True) or [], 1):
                level = int(row[0] or 1)
                title = str(row[1] or "")
                page = int(row[2] or 0)
                rows.append({"no": idx, "level": level, "title": title, "page": page})
        except Exception as exc:
            rows.append({"no": 0, "level": 0, "title": f"북마크 읽기 실패: {exc}", "page": 0})
        return rows

    def _collect_comment_rows(self, work_doc: PdfWorkDocument) -> list[dict]:
        rows: list[dict] = []
        try:
            for page_index in range(work_doc.page_count):
                page = work_doc.doc.load_page(page_index)
                annot = page.first_annot
                while annot is not None:
                    info = annot.info or {}
                    annot_type = annot.type[1] if annot.type else "Annot"
                    author = str(info.get("title") or info.get("author") or "").strip()
                    content = str(info.get("content") or info.get("subject") or "").replace("\r", " ").replace("\n", " ").strip()
                    rect_text = ""
                    try:
                        r = fitz.Rect(annot.rect)
                        rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                    except Exception:
                        rect_text = "-"
                    rows.append({
                        "page": page_index + 1,
                        "type": annot_type,
                        "author": author,
                        "content": content,
                        "rect": rect_text,
                        "xref": int(getattr(annot, "xref", 0) or 0),
                    })
                    annot = annot.next
        except Exception as exc:
            rows.append({"page": 0, "type": "오류", "author": "", "content": str(exc), "rect": "", "xref": 0})
        return rows

    def _collect_link_rows(self, work_doc: PdfWorkDocument) -> list[dict]:
        rows: list[dict] = []
        try:
            for page_index in range(work_doc.page_count):
                page = work_doc.doc.load_page(page_index)
                for link_no, link in enumerate(page.get_links() or [], 1):
                    uri = str(link.get("uri") or "")
                    file_value = str(link.get("file") or "")
                    target_page = link.get("page")
                    kind_value = int(link.get("kind") or 0)
                    if uri:
                        link_type = "외부 URI"
                        target = uri
                    elif file_value:
                        link_type = "파일 링크"
                        target = file_value
                    elif isinstance(target_page, int) and target_page >= 0:
                        link_type = "내부 이동"
                        target = f"{target_page + 1}쪽"
                    else:
                        link_type = f"기타({kind_value})"
                        target = str(link)
                    rect_text = ""
                    try:
                        r = fitz.Rect(link.get("from"))
                        rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                    except Exception:
                        rect_text = "-"
                    rows.append({"page": page_index + 1, "no": link_no, "type": link_type, "target": target, "rect": rect_text})
        except Exception as exc:
            rows.append({"page": 0, "no": 0, "type": "오류", "target": str(exc), "rect": ""})
        return rows

    def _collect_attachment_rows(self, work_doc: PdfWorkDocument) -> list[dict]:
        rows: list[dict] = []
        try:
            count = int(work_doc.doc.embfile_count()) if hasattr(work_doc.doc, "embfile_count") else 0
            for idx in range(count):
                info = work_doc.doc.embfile_info(idx) or {}
                name = str(info.get("filename") or info.get("name") or f"embedded_{idx + 1}")
                size = int(info.get("size") or info.get("length") or 0)
                desc = str(info.get("desc") or info.get("description") or "")
                rows.append({"no": idx + 1, "name": name, "size_bytes": size, "description": desc})
        except Exception as exc:
            rows.append({"no": 0, "name": f"첨부파일 읽기 실패: {exc}", "size_bytes": 0, "description": ""})
        return rows

    def _collect_page_metrics_rows(self, work_doc: PdfWorkDocument) -> list[dict]:
        rows: list[dict] = []
        for page_index in range(work_doc.page_count):
            try:
                page = work_doc.doc.load_page(page_index)
                text = page.get_text("text") or ""
                images = page.get_images(full=True) or []
                links = page.get_links() or []
                annot_count = 0
                annot = page.first_annot
                while annot is not None:
                    annot_count += 1
                    annot = annot.next
                rect = page.rect
                is_blank_suspect = (not text.strip()) and not images and annot_count == 0 and not links
                rows.append({
                    "page": page_index + 1,
                    "width_pt": round(float(rect.width), 2),
                    "height_pt": round(float(rect.height), 2),
                    "rotation": int(page.rotation or 0),
                    "text_chars": len(text),
                    "image_count": len(images),
                    "link_count": len(links),
                    "annotation_count": annot_count,
                    "blank_suspect": "Y" if is_blank_suspect else "",
                })
            except Exception as exc:
                rows.append({
                    "page": page_index + 1,
                    "width_pt": 0,
                    "height_pt": 0,
                    "rotation": 0,
                    "text_chars": 0,
                    "image_count": 0,
                    "link_count": 0,
                    "annotation_count": 0,
                    "blank_suspect": f"오류: {exc}",
                })
        return rows

    def _privacy_patterns(self) -> dict[str, re.Pattern]:
        return {
            "이메일": re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
            "전화번호": re.compile(r"(?:0\d{1,2}[-\s]?)?\d{3,4}[-\s]?\d{4}"),
            "주민등록번호 의심": re.compile(r"\b\d{6}[-\s]?[1-4]\d{6}\b"),
            "사업자등록번호 의심": re.compile(r"\b\d{3}[-\s]?\d{2}[-\s]?\d{5}\b"),
            "계좌번호 의심": re.compile(r"\b\d{2,6}[-\s]\d{2,6}[-\s]\d{2,8}(?:[-\s]\d{1,4})?\b"),
            "IP 주소": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
        }

    def _collect_privacy_rows(self, work_doc: PdfWorkDocument, max_rows: int = 3000) -> list[dict]:
        patterns = self._privacy_patterns()
        rows: list[dict] = []
        meta = work_doc.doc.metadata or {}
        for key, value in meta.items():
            value_s = str(value or "")
            if not value_s:
                continue
            for label, rx in patterns.items():
                for m in rx.finditer(value_s):
                    rows.append({"source": f"metadata:{key}", "page": "-", "type": label, "value": m.group(0), "context": value_s[:500]})
                    if len(rows) >= max_rows:
                        return rows
        for page_index in range(work_doc.page_count):
            text = (work_doc.doc.load_page(page_index).get_text("text") or "").replace("\r", " ").replace("\n", " ")
            for label, rx in patterns.items():
                for m in rx.finditer(text):
                    start = max(0, m.start() - 60)
                    end = min(len(text), m.end() + 80)
                    rows.append({"source": "page_text", "page": page_index + 1, "type": label, "value": m.group(0), "context": text[start:end]})
                    if len(rows) >= max_rows:
                        return rows
        return rows

    def _write_csv_rows(self, path: Path, header: list[str], rows: list[dict]) -> None:
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for row in rows:
                writer.writerow([row.get(key, "") for key in header])

    def _security_summary_lines(self, work_doc: PdfWorkDocument) -> list[str]:
        meta = work_doc.doc.metadata or {}
        comments = self._collect_comment_rows(work_doc)
        links = self._collect_link_rows(work_doc)
        attachments = self._collect_attachment_rows(work_doc)
        page_rows = self._collect_page_metrics_rows(work_doc)
        external_links = [r for r in links if r.get("type") == "외부 URI"]
        blank_pages = [r for r in page_rows if r.get("blank_suspect") == "Y"]
        lines = [
            "Sunrise PDF Editor 문서 보안/배포 요약",
            f"문서: {work_doc.file_name}",
            f"생성 시각: {datetime.now().isoformat(timespec='seconds')}",
            "",
            "[문서 기본 정보]",
            f"- 전체 페이지: {work_doc.page_count}",
            f"- 암호 필요: {'예' if getattr(work_doc.doc, 'needs_pass', False) else '아니오'}",
            f"- 암호화 상태: {'예' if getattr(work_doc.doc, 'is_encrypted', False) else '아니오'}",
            f"- XREF 객체 수: {work_doc.doc.xref_length() if hasattr(work_doc.doc, 'xref_length') else '-'}",
            "",
            "[배포 전 확인 요소]",
            f"- 주석 수: {len([r for r in comments if r.get('page', 0)])}",
            f"- 링크 수: {len([r for r in links if r.get('page', 0)])}",
            f"- 외부 URI 링크 수: {len(external_links)}",
            f"- 첨부파일 수: {len([r for r in attachments if r.get('no', 0)])}",
            f"- 빈 페이지 의심: {len(blank_pages)}쪽",
            "",
            "[메타데이터]",
        ]
        if meta:
            for key, value in meta.items():
                if value:
                    lines.append(f"- {key}: {value}")
        else:
            lines.append("- 메타데이터 없음")
        lines.extend([
            "",
            "주의: 이 요약은 배포 전 점검 보조 리포트입니다. 전자서명, 양식, 특수 보안 정책은 별도 확인해야 합니다.",
        ])
        return lines

    def _preflight_lines(self, work_doc: PdfWorkDocument) -> list[str]:
        bookmarks = self._collect_bookmark_rows(work_doc)
        comments = self._collect_comment_rows(work_doc)
        links = self._collect_link_rows(work_doc)
        attachments = self._collect_attachment_rows(work_doc)
        page_rows = self._collect_page_metrics_rows(work_doc)
        privacy_rows = self._collect_privacy_rows(work_doc, max_rows=500)
        external_links = [r for r in links if r.get("type") == "외부 URI"]
        blank_pages = [r for r in page_rows if r.get("blank_suspect") == "Y"]
        checklist = [
            ("목차/북마크 존재", bool(bookmarks), f"{len(bookmarks)}개"),
            ("주석 잔존", not bool([r for r in comments if r.get('page', 0)]), f"{len([r for r in comments if r.get('page', 0)])}개"),
            ("첨부파일 없음", not bool([r for r in attachments if r.get('no', 0)]), f"{len([r for r in attachments if r.get('no', 0)])}개"),
            ("외부 링크 없음", not bool(external_links), f"{len(external_links)}개"),
            ("개인정보 의심 패턴 없음", not bool(privacy_rows), f"{len(privacy_rows)}개"),
            ("빈 페이지 의심 없음", not bool(blank_pages), f"{len(blank_pages)}쪽"),
        ]
        lines = [
            "Sunrise PDF Editor 제출 전 체크리스트 리포트",
            f"문서: {work_doc.file_name}",
            f"생성 시각: {datetime.now().isoformat(timespec='seconds')}",
            "",
            "[체크리스트]",
        ]
        for name, passed, detail in checklist:
            lines.append(f"- {'OK' if passed else '확인 필요'} | {name} | {detail}")
        lines.extend([
            "",
            "[확인 권장 페이지]",
            f"- 빈 페이지 의심: {', '.join(str(r.get('page')) for r in blank_pages[:100]) or '-'}",
            f"- 외부 링크 페이지: {', '.join(str(r.get('page')) for r in external_links[:100]) or '-'}",
        ])
        return lines

    def export_bookmarks_csv(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "북마크 CSV 저장", f"{doc.path.stem}_bookmarks.csv", "CSV 파일 (*.csv)")
        if not out:
            return
        try:
            self._write_csv_rows(Path(out), ["no", "level", "title", "page"], self._collect_bookmark_rows(doc))
            QMessageBox.information(self, "북마크 CSV", f"저장 완료:\n{out}")
            self.add_history("북마크 CSV 저장")
        except Exception as exc:
            QMessageBox.critical(self, "북마크 CSV 실패", str(exc))

    def export_attachments_list_csv(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "첨부파일 목록 CSV 저장", f"{doc.path.stem}_attachments.csv", "CSV 파일 (*.csv)")
        if not out:
            return
        try:
            self._write_csv_rows(Path(out), ["no", "name", "size_bytes", "description"], self._collect_attachment_rows(doc))
            QMessageBox.information(self, "첨부파일 목록 CSV", f"저장 완료:\n{out}")
            self.add_history("첨부파일 목록 CSV 저장")
        except Exception as exc:
            QMessageBox.critical(self, "첨부파일 목록 CSV 실패", str(exc))

    def export_review_package(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        base_dir = QFileDialog.getExistingDirectory(self, "검토 패키지 저장 폴더 선택")
        if not base_dir:
            return
        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            package_dir = Path(base_dir) / f"{self._report_safe_name(doc.path.stem)}_review_package_{stamp}"
            package_dir.mkdir(parents=True, exist_ok=True)

            comments = self._collect_comment_rows(doc)
            links = self._collect_link_rows(doc)
            bookmarks = self._collect_bookmark_rows(doc)
            attachments = self._collect_attachment_rows(doc)
            privacy = self._collect_privacy_rows(doc)

            (package_dir / "README.txt").write_text(
                "Sunrise PDF Editor 검토 패키지\n"
                f"문서: {doc.file_name}\n"
                f"생성 시각: {datetime.now().isoformat(timespec='seconds')}\n\n"
                "이 폴더는 문서 검토·보안 점검·제출 전 확인을 돕기 위한 보조 산출물입니다.\n"
                "원본 PDF 또는 제3자 리소스를 포함하지 않으며, 문서에서 추출한 목록형 리포트만 저장합니다.\n",
                encoding="utf-8",
            )
            (package_dir / "security_summary.txt").write_text("\n".join(self._security_summary_lines(doc)), encoding="utf-8")
            (package_dir / "preflight_checklist.txt").write_text("\n".join(self._preflight_lines(doc)), encoding="utf-8")
            self._write_csv_rows(package_dir / "bookmarks.csv", ["no", "level", "title", "page"], bookmarks)
            self._write_csv_rows(package_dir / "comments.csv", ["page", "type", "author", "content", "rect", "xref"], comments)
            self._write_csv_rows(package_dir / "links.csv", ["page", "no", "type", "target", "rect"], links)
            self._write_csv_rows(package_dir / "attachments.csv", ["no", "name", "size_bytes", "description"], attachments)
            self._write_csv_rows(package_dir / "privacy_scan.csv", ["source", "page", "type", "value", "context"], privacy)

            history_panel = getattr(self, "history_panel", None)
            history_rows = history_panel.all_history() if history_panel is not None and hasattr(history_panel, "all_history") else []
            (package_dir / "work_history.txt").write_text("\n".join(history_rows or ["작업 이력이 없습니다."]), encoding="utf-8")

            manifest: dict[str, Any] = {
                "app": APP_NAME,
                "version": APP_VERSION,
                "source_pdf_name": doc.file_name,
                "source_pdf_path": str(doc.path),
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "files": [],
            }
            for file_path in sorted(package_dir.iterdir()):
                if not file_path.is_file() or file_path.name == "manifest_sha256.json":
                    continue
                manifest["files"].append({
                    "name": file_path.name,
                    "size_bytes": file_path.stat().st_size,
                    "sha256": hashlib.sha256(file_path.read_bytes()).hexdigest(),
                })
            (package_dir / "manifest_sha256.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            QMessageBox.information(self, "검토 패키지 생성 완료", f"검토 패키지를 생성했습니다:\n{package_dir}")
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(package_dir.resolve())))
            except Exception:
                pass
            self.add_history("검토 패키지 생성")
        except Exception as exc:
            logging.exception("review package export failed: %s", exc)
            QMessageBox.critical(self, "검토 패키지 생성 실패", str(exc))
