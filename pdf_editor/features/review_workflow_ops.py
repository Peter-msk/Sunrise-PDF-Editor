from __future__ import annotations

import zipfile
from collections import Counter
from pathlib import Path

from ..common import *
from ..widgets import *
from ..dialogs import *


class ReviewWorkflowOpsMixin:
    """Review workflow helpers.

    This module intentionally keeps review/report functions outside the already
    large report/export mixins.  It adds lightweight, business-oriented review
    outputs without introducing OCR execution or heavy dependencies.
    """

    REVIEW_CATEGORY_RULES = [
        ("수치확인", ["수치", "계산", "면적", "거리", "농도", "유량", "용량", "통계", "표"]),
        ("보완필요", ["보완", "수정", "재검토", "확인 필요", "확인필요", "누락", "오류"]),
        ("검토완료", ["완료", "반영", "확인완료", "조치완료"]),
    ]

    def _review_collect_comments(self) -> list[dict]:
        doc = self.active_doc()
        if doc is None:
            return []
        if hasattr(self, "_collect_comment_rows"):
            try:
                rows = self._collect_comment_rows(doc)
                return list(rows or [])
            except Exception:
                logging.exception("collect comments through report hub failed")
        rows: list[dict] = []
        for page_index in range(doc.page_count):
            page = doc.doc.load_page(page_index)
            annot = page.first_annot
            while annot is not None:
                info = annot.info or {}
                rect = ""
                try:
                    r = fitz.Rect(annot.rect)
                    rect = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                except Exception:
                    rect = "-"
                rows.append({
                    "page": page_index + 1,
                    "type": annot.type[1] if annot.type else "Annot",
                    "author": str(info.get("title") or info.get("author") or ""),
                    "content": str(info.get("content") or info.get("subject") or ""),
                    "rect": rect,
                    "xref": int(getattr(annot, "xref", 0) or 0),
                })
                annot = annot.next
        return rows

    def _review_classify_comment(self, content: str, annot_type: str = "") -> str:
        text = f"{content or ''} {annot_type or ''}"
        for category, keywords in self.REVIEW_CATEGORY_RULES:
            if any(k in text for k in keywords):
                return category
        return "일반검토"

    def _review_status_from_text(self, content: str) -> str:
        text = content or ""
        if any(k in text for k in ["완료", "반영", "조치완료", "확인완료"]):
            return "완료"
        if any(k in text for k in ["보류", "추후", "협의", "대기"]):
            return "보류"
        return "미조치"

    def export_comments_xlsx(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        rows = self._review_collect_comments()
        if not rows:
            QMessageBox.information(self, "주석 XLSX 저장", "저장할 주석이 없습니다.")
            return
        enriched: list[dict] = []
        for no, row in enumerate(rows, 1):
            content = str(row.get("content", "") or "")
            annot_type = str(row.get("type", "") or "")
            enriched.append({
                "번호": no,
                "페이지": row.get("page", ""),
                "구분": self._review_classify_comment(content, annot_type),
                "주석유형": annot_type,
                "작성자": row.get("author", ""),
                "검토의견": content,
                "조치상태": self._review_status_from_text(content),
                "조치의견": "",
                "좌표": row.get("rect", ""),
                "xref": row.get("xref", ""),
            })
        headers = ["번호", "페이지", "구분", "주석유형", "작성자", "검토의견", "조치상태", "조치의견", "좌표", "xref"]
        if hasattr(self, "_save_rows_csv_or_xlsx"):
            self._save_rows_csv_or_xlsx("주석 XLSX 저장", f"{doc.path.stem}_comments_review.xlsx", enriched, headers, sheet_name="주석목록")
        else:
            out, _ = QFileDialog.getSaveFileName(self, "주석 XLSX 저장", f"{doc.path.stem}_comments_review.csv", "CSV 파일 (*.csv)")
            if not out:
                return
            with Path(out).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=headers)
                writer.writeheader(); writer.writerows(enriched)
        if hasattr(self, "add_history"):
            self.add_history(f"주석 XLSX 저장: {len(enriched)}건")


    def export_review_package_zip(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        out, _ = QFileDialog.getSaveFileName(self, "검토 패키지 ZIP 저장", f"{doc.path.stem}_review_package.zip", "ZIP 압축 파일 (*.zip)")
        if not out:
            return
        out_path = Path(out).with_suffix(".zip")
        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_stem = self._report_safe_name(doc.path.stem) if hasattr(self, "_report_safe_name") else re.sub(r"[^0-9A-Za-z가-힣_.-]+", "_", doc.path.stem)
            prefix = f"{safe_stem}_review_package_{stamp}"
            comments = self._review_collect_comments()
            links = self._collect_link_rows(doc) if hasattr(self, "_collect_link_rows") else []
            bookmarks = self._collect_bookmark_rows(doc) if hasattr(self, "_collect_bookmark_rows") else []
            privacy = self._collect_privacy_rows(doc) if hasattr(self, "_collect_privacy_rows") else []

            def csv_text(headers: list[str], rows: list[dict]) -> str:
                import io
                s = io.StringIO()
                writer = csv.writer(s)
                writer.writerow(headers)
                for row in rows:
                    writer.writerow([row.get(h, "") for h in headers])
                return s.getvalue()

            manifest: dict[str, Any] = {
                "app": APP_NAME,
                "version": APP_VERSION,
                "source_pdf_name": doc.file_name,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "contains_original_pdf": False,
                "files": [],
            }
            payloads: dict[str, str] = {
                "README.txt": (
                    "Sunrise PDF Editor 검토 패키지 ZIP\n"
                    f"문서: {doc.file_name}\n"
                    f"생성 시각: {datetime.now().isoformat(timespec='seconds')}\n\n"
                    "이 ZIP은 원본 PDF를 포함하지 않고 검토용 목록/리포트만 포함합니다.\n"
                ),
                "comments.csv": csv_text(["page", "type", "author", "content", "rect", "xref"], comments),
                "links.csv": csv_text(["page", "no", "type", "target", "rect"], links),
                "bookmarks.csv": csv_text(["no", "level", "title", "page"], bookmarks),
                "privacy_scan.csv": csv_text(["source", "page", "type", "value", "context"], privacy),
            }
            if hasattr(self, "_security_summary_lines"):
                payloads["security_summary.txt"] = "\n".join(self._security_summary_lines(doc))
            if hasattr(self, "_preflight_lines"):
                payloads["preflight_checklist.txt"] = "\n".join(self._preflight_lines(doc))
            with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for name, text in payloads.items():
                    arc = f"{prefix}/{name}"
                    data = text.encode("utf-8-sig" if name.endswith(".csv") else "utf-8")
                    zf.writestr(arc, data)
                    manifest["files"].append({"name": name, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
                manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
                zf.writestr(f"{prefix}/manifest_sha256.json", manifest_bytes)
            QMessageBox.information(self, "검토 패키지 ZIP", f"저장 완료:\n{out_path}")
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_path.parent.resolve())))
            except Exception:
                pass
            if hasattr(self, "add_history"):
                self.add_history("검토 패키지 ZIP 생성")
        except Exception as exc:
            logging.exception("review package zip export failed: %s", exc)
            QMessageBox.critical(self, "검토 패키지 ZIP 실패", str(exc))
