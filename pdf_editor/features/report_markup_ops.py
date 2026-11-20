from __future__ import annotations

from ..common import *
from ..widgets import *
from ..dialogs import *


class ReportMarkupOpsMixin:
    """Report-oriented markup presets, review stamps, and preflight checklist."""

    REVIEW_STAMP_PRESETS = [
        "검토완료", "보완필요", "수치확인", "협의내용 확인", "저감방안 확인",
        "사후조사 확인", "오탈자 확인", "재검토 필요", "내부검토용",
    ]
    WATERMARK_PRESETS = ["검토본", "내부검토용", "제출본", "보완본", "최종본", "대외비", "참고자료"]


    def show_distribution_preflight_checklist(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        try:
            report = self._build_preflight_report(doc)
            if hasattr(self, "_show_text_report_dialog"):
                self._show_text_report_dialog("보고서 제출 전 체크리스트", report, f"{doc.path.stem}_preflight_checklist.txt")
            else:
                QMessageBox.information(self, "보고서 제출 전 체크리스트", report[:4000])
        except Exception as exc:
            logging.exception("preflight checklist failed: %s", exc)
            QMessageBox.critical(self, "체크리스트 실패", str(exc))


    def _build_preflight_report(self, work_doc: PdfWorkDocument) -> str:
        pdf = work_doc.doc
        meta = pdf.metadata or {}
        toc = pdf.get_toc(simple=True) or []
        comment_count = 0
        link_count = 0
        attachment_count = 0
        blank_pages: list[int] = []
        external_links: list[str] = []
        for page_index in range(pdf.page_count):
            page = pdf.load_page(page_index)
            text = (page.get_text("text") or "").strip()
            try:
                image_count = len(page.get_images(full=True) or [])
            except Exception:
                image_count = 0
            if not text and image_count == 0:
                blank_pages.append(page_index + 1)
            try:
                annot = page.first_annot
                while annot is not None:
                    comment_count += 1
                    annot = annot.next
            except Exception:
                pass
            for link in page.get_links() or []:
                link_count += 1
                if link.get("uri"):
                    external_links.append(str(link.get("uri")))
        try:
            attachment_count = int(pdf.embfile_count())
        except Exception:
            attachment_count = 0
        sensitive_meta = [k for k, v in meta.items() if v and k.lower() in {"author", "creator", "producer", "subject", "keywords"}]
        checks = [
            ("페이지 번호/쪽수", f"총 {pdf.page_count}쪽"),
            ("목차/북마크", "있음" if toc else "없음 - 제출본이면 북마크 생성 권장"),
            ("빈 페이지", "없음" if not blank_pages else f"확인 필요: {blank_pages[:30]}"),
            ("주석 잔존", "없음" if comment_count == 0 else f"{comment_count}개 - 배포 전 주석 제거 여부 확인"),
            ("첨부파일", "없음" if attachment_count == 0 else f"{attachment_count}개 - 배포 전 필요 여부 확인"),
            ("외부 링크", "없음" if not external_links else f"{len(external_links)}개 - 링크 점검 권장"),
            ("메타데이터", "민감 항목 없음" if not sensitive_meta else f"확인 필요: {', '.join(sensitive_meta)}"),
            ("저장 상태", "저장 필요" if work_doc.dirty else "저장됨"),
        ]
        lines = [
            "Sunrise PDF Editor 보고서 제출 전 체크리스트",
            f"문서: {work_doc.file_name}",
            f"생성일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "[점검 결과]",
        ]
        for title, result in checks:
            lines.append(f"- {title}: {result}")
        lines.extend(["", "[권장 작업]", "1. 문서 보안 검사와 개인정보 점검을 실행하세요.", "2. 외부 배포 전에는 배포 전 클린업으로 사본 저장을 권장합니다.", "3. 최종 제출본은 원본과 별도 파일명으로 저장하세요."])
        if external_links:
            lines.extend(["", "[외부 링크 일부]"])
            lines.extend(f"- {url}" for url in external_links[:20])
        return "\n".join(lines)
