from __future__ import annotations

from ...common import *
from ...widgets import *
from ...dialogs import *

class WorkspaceRecentHistoryMixin:
    """Workspace workflow responsibility: recent_history."""

    def _pinned_recent_key(self) -> str:
        return "workflow/pinned_recent_files_v300"

    def _recent_max_count(self) -> int:
        try:
            return max(5, min(200, int(self.settings.value("workflow/recent_max_count", 50, int))))
        except Exception:
            return 50

    def pinned_recent_files(self) -> list[str]:
        try:
            raw = self.settings.value(self._pinned_recent_key(), "[]", str)
            data = json.loads(raw) if isinstance(raw, str) else []
            return [str(v) for v in data if str(v)]
        except Exception:
            return []

    def _save_pinned_recent_files(self, files: list[str]) -> None:
        self.settings.setValue(self._pinned_recent_key(), json.dumps(files[:50], ensure_ascii=False))
        self.refresh_recent_files_panel()

    def _save_recent_files(self, files: list[str]) -> None:
        max_count = self._recent_max_count()
        cleaned = []
        for path in files:
            if path and path not in cleaned:
                cleaned.append(path)
        self.settings.setValue(self._recent_files_key(), json.dumps(cleaned[:max_count], ensure_ascii=False))
        self.refresh_recent_files_panel()

    def refresh_recent_files_panel(self) -> None:
        panel = getattr(self, "recent_files_panel", None)
        if panel is not None:
            files = [p for p in self.recent_files() if Path(p).exists()]
            pinned = [p for p in self.pinned_recent_files() if Path(p).exists()]
            ordered = pinned + [p for p in files if p not in pinned]
            try:
                panel.set_files(ordered, pinned=pinned)
            except TypeError:
                panel.set_files(ordered)

    def _selected_recent_path(self) -> str | None:
        panel = getattr(self, "recent_files_panel", None)
        if panel is not None and hasattr(panel, "selected_path"):
            return panel.selected_path()
        return None

    def toggle_pin_recent_file(self) -> None:
        path = self._selected_recent_path()
        if not path:
            QMessageBox.information(self, "최근파일 고정", "최근파일 패널에서 파일을 선택하세요.")
            return
        pinned = self.pinned_recent_files()
        if path in pinned:
            pinned.remove(path)
            msg = "고정 해제"
        else:
            pinned.insert(0, path)
            msg = "고정"
        self._save_pinned_recent_files(pinned)
        self.add_history(f"최근파일 {msg}: {Path(path).name}")

    def open_recent_folder(self) -> None:
        path = self._selected_recent_path()
        if not path:
            doc = self.active_doc()
            path = str(doc.path) if doc is not None else ""
        if not path:
            QMessageBox.information(self, "최근 폴더 열기", "열 폴더가 없습니다.")
            return
        folder = Path(path).parent
        if folder.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.resolve())))
        else:
            QMessageBox.warning(self, "최근 폴더 열기", "폴더가 존재하지 않습니다.")

    def preview_recent_file(self) -> None:
        path = self._selected_recent_path()
        if not path:
            QMessageBox.information(self, "최근파일 미리보기", "최근파일 패널에서 파일을 선택하세요.")
            return
        p = Path(path)
        lines = ["Sunrise PDF Editor 최근파일 미리보기", f"파일: {p.name}", f"경로: {p}"]
        if not p.exists():
            lines.append("상태: 파일 없음")
        else:
            try:
                st = p.stat()
                lines.append(f"크기: {st.st_size/1024/1024:.2f} MB")
                lines.append(f"수정일: {datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds')}")
                with fitz.open(p) as d:
                    lines.append(f"페이지 수: {d.page_count}")
                    meta = d.metadata or {}
                    if meta.get("title"):
                        lines.append(f"제목: {meta.get('title')}")
                    text = (d.load_page(0).get_text("text") or "").strip().replace("\r", " ").replace("\n", " ")[:800] if d.page_count else ""
                    lines.append("")
                    lines.append("[첫 페이지 텍스트 미리보기]")
                    lines.append(text or "텍스트 없음")
            except Exception as exc:
                lines.append(f"미리보기 실패: {exc}")
        self._show_text_report_dialog("최근파일 미리보기", "\n".join(lines), "recent_file_preview.txt")

    def filter_work_history(self) -> None:
        panel = getattr(self, "history_panel", None)
        rows = panel.all_history() if panel is not None and hasattr(panel, "all_history") else []
        term, ok = QInputDialog.getText(self, "작업이력 필터", "필터 검색어를 입력하세요. 비우면 전체 표시", text="")
        if not ok:
            return
        filtered = [r for r in rows if not term.strip() or term.strip().lower() in r.lower()]
        self._show_text_report_dialog("작업이력 필터 결과", "\n".join(filtered or ["조건에 맞는 작업이력이 없습니다."]), "Sunrise_PDF_Editor_history_filter.txt")

    def export_history_csv(self) -> None:
        panel = getattr(self, "history_panel", None)
        rows = panel.all_history() if panel is not None and hasattr(panel, "all_history") else []
        data = []
        for no, text in enumerate(rows, 1):
            m = re.match(r"^\[(.*?)\]\s*(.*)$", text)
            data.append({"no": no, "time": m.group(1) if m else "", "message": m.group(2) if m else text})
        self._save_rows_csv_or_xlsx("작업이력 CSV 저장", "Sunrise_PDF_Editor_work_history.csv", data, ["no", "time", "message"], sheet_name="작업이력")

