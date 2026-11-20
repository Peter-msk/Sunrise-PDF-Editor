from __future__ import annotations

from ...common import *
from ...widgets import *
from ...dialogs import *

class WorkspaceReviewBookmarksMixin:
    """Workspace workflow responsibility: review_bookmarks."""

    def _collect_review_opinion_rows(self) -> list[dict]:
        doc = self.active_doc()
        if doc is None:
            return []
        rows: list[dict] = []
        no = 1
        for page_index in range(doc.page_count):
            page = doc.doc.load_page(page_index)
            annot = page.first_annot
            while annot is not None:
                info = annot.info or {}
                annot_type = annot.type[1] if annot.type else "Annot"
                content = self._csv_safe(info.get("content") or info.get("subject") or "")
                author = self._csv_safe(info.get("title") or info.get("author") or "")
                if not content and annot_type in {"Highlight", "Underline", "StrikeOut", "Squiggly"}:
                    content = f"{annot_type} 표식 확인 필요"
                if content or annot_type:
                    category = "검토의견"
                    lower = content.lower()
                    if any(k in content for k in ["수치", "계산", "면적", "거리", "강우", "농도"]):
                        category = "수치확인"
                    elif any(k in content for k in ["도면", "위치도", "평면도", "단면", "축척"]):
                        category = "문서확인"
                    elif any(k in content for k in ["보완", "재검토", "수정", "확인 필요", "확인필요"]):
                        category = "보완필요"
                    elif any(k in content for k in ["완료", "반영"]):
                        category = "검토완료"
                    rect_text = ""
                    try:
                        r = fitz.Rect(annot.rect)
                        rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                    except Exception:
                        rect_text = "-"
                    rows.append({
                        "번호": no,
                        "페이지": page_index + 1,
                        "구분": category,
                        "주석유형": annot_type,
                        "검토의견": content or f"{annot_type} 주석",
                        "작성자": author,
                        "조치상태": "미조치",
                        "조치의견": "",
                        "좌표": rect_text,
                        "xref": int(getattr(annot, "xref", 0) or 0),
                    })
                    no += 1
                annot = annot.next
        return rows

    def generate_review_opinion_table(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        rows = self._collect_review_opinion_rows()
        if not rows:
            QMessageBox.information(self, "검토 의견표 자동 생성", "문서에서 검토 의견으로 변환할 주석을 찾지 못했습니다.")
            return
        headers = ["번호", "페이지", "구분", "주석유형", "검토의견", "작성자", "조치상태", "조치의견", "좌표", "xref"]
        self._save_rows_csv_or_xlsx("검토 의견표 자동 생성", f"{doc.path.stem}_review_opinion_table.xlsx", rows, headers, sheet_name="검토의견표")

    def _parse_toc_line(self, line: str) -> tuple[int, str, int] | None:
        raw = line.strip()
        if len(raw) < 3:
            return None
        patterns = [
            r"^((?:\d+\.)*\d+)\s+(.+?)\s*[\.·ㆍ\s]{2,}\s*(\d{1,5})$",
            r"^((?:\d+\.)*\d+)\s+(.+?)\s+(\d{1,5})$",
            r"^(제\s*\d+\s*[장절항]?)[\s\.]+(.+?)\s*[\.·ㆍ\s]{2,}\s*(\d{1,5})$",
        ]
        for pat in patterns:
            m = re.match(pat, raw)
            if not m:
                continue
            number = m.group(1).strip()
            title = m.group(2).strip(" .·ㆍ\t")
            page = int(m.group(3))
            if not title or page <= 0:
                return None
            if re.match(r"^(?:\d+\.)*\d+$", number):
                level = max(1, min(6, number.count(".") + 1))
                full_title = f"{number} {title}"
            else:
                level = 1
                full_title = f"{number} {title}"
            return level, full_title[:180], page
        return None

    def auto_bookmarks_from_toc_pages(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        default_range = "1-3" if doc.page_count >= 3 else "1"
        range_text, ok = QInputDialog.getText(self, "목차 페이지 기반 북마크 자동 생성", "목차가 있는 페이지 범위 예: 1-3", text=default_range)
        if not ok:
            return
        indexes = self._parse_page_range_text(range_text, doc.page_count)
        if not indexes:
            QMessageBox.warning(self, "목차 북마크", "유효한 페이지 범위가 아닙니다.")
            return
        offset, ok = QInputDialog.getInt(self, "목차 페이지 보정", "목차에 적힌 페이지 번호와 실제 PDF 페이지 차이 보정값\n예: 목차 1쪽이 실제 PDF 5쪽이면 4 입력", 0, -1000, 1000, 1)
        if not ok:
            return
        parsed: list[list] = []
        seen = set()
        for page_index in indexes:
            text = doc.doc.load_page(page_index).get_text("text") or ""
            for line in text.splitlines():
                item = self._parse_toc_line(line)
                if not item:
                    continue
                level, title, toc_page = item
                target = toc_page + offset
                if not (1 <= target <= doc.page_count):
                    continue
                key = (level, title, target)
                if key in seen:
                    continue
                seen.add(key)
                parsed.append([level, title, target])
        if not parsed:
            QMessageBox.information(self, "목차 북마크", "목차 페이지에서 북마크 후보를 찾지 못했습니다. 제목과 페이지 번호가 같은 줄에 있는지 확인하세요.")
            return
        preview = "\n".join(f"L{lvl} | {title} -> {page}쪽" for lvl, title, page in parsed[:80])
        if len(parsed) > 80:
            preview += f"\n... {len(parsed)-80}개 생략"
        if QMessageBox.question(self, "목차 북마크 생성", f"{len(parsed)}개 북마크를 생성합니다. 기존 북마크 뒤에 추가할까요?\n\n{preview}", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            current = doc.doc.get_toc(simple=True) or []
            doc.doc.set_toc(current + parsed)
            doc.dirty = True
            self.refresh_navigation_panels()
            self._refresh_tabs()
            self.add_history(f"목차 페이지 기반 북마크 자동 생성: {len(parsed)}개")
            QMessageBox.information(self, "목차 북마크", f"북마크 {len(parsed)}개를 추가했습니다.")
        except Exception as exc:
            QMessageBox.critical(self, "목차 북마크 실패", str(exc))

