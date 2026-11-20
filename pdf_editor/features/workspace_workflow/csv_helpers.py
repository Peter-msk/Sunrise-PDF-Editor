from __future__ import annotations

from ...common import *
from ...widgets import *
from ...dialogs import *

class WorkspaceCsvHelpersMixin:
    """Workspace workflow responsibility: csv_helpers."""

    def _csv_safe(self, value) -> str:
        return str(value if value is not None else "").replace("\r", " ").replace("\n", " ").strip()

    def _write_dict_rows_csv(self, path: str | Path, rows: list[dict], headers: list[str]) -> None:
        with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for row in rows:
                writer.writerow([self._csv_safe(row.get(h, "")) for h in headers])

    def _write_dict_rows_xlsx(self, path: str | Path, rows: list[dict], headers: list[str], sheet_name: str = "Sheet1") -> None:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
        except Exception as exc:
            raise RuntimeError("XLSX 저장에는 openpyxl 패키지가 필요합니다. requirements.txt 설치를 다시 실행하세요.") from exc
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name[:31] or "Sheet1"
        ws.append(headers)
        for row in rows:
            ws.append([self._csv_safe(row.get(h, "")) for h in headers])
        header_fill = PatternFill("solid", fgColor="FFF2CC")
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
        for idx, header in enumerate(headers, 1):
            max_len = len(str(header))
            for cell in ws[get_column_letter(idx)]:
                max_len = max(max_len, min(80, len(str(cell.value or ""))))
            ws.column_dimensions[get_column_letter(idx)].width = max(10, min(42, max_len + 2))
        ws.freeze_panes = "A2"
        wb.save(path)

    def _save_rows_csv_or_xlsx(self, title: str, default_name: str, rows: list[dict], headers: list[str], sheet_name: str = "Sheet1") -> None:
        if not rows:
            QMessageBox.information(self, title, "저장할 데이터가 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, title, default_name, "Excel 통합 문서 (*.xlsx);;CSV 파일 (*.csv)")
        if not out:
            return
        try:
            if str(out).lower().endswith(".xlsx"):
                self._write_dict_rows_xlsx(out, rows, headers, sheet_name=sheet_name)
            else:
                if not str(out).lower().endswith(".csv"):
                    out = str(out) + ".csv"
                self._write_dict_rows_csv(out, rows, headers)
            QMessageBox.information(self, title, f"저장 완료:\n{out}")
            self.add_history(f"{title} 저장: {Path(out).name}")
        except Exception as exc:
            QMessageBox.critical(self, f"{title} 실패", str(exc))

    def _parse_page_range_text(self, text: str, max_page: int) -> list[int]:
        indexes: list[int] = []
        for part in re.split(r"[,;\s]+", text.strip()):
            if not part:
                continue
            if "-" in part:
                a, b = part.split("-", 1)
                try:
                    start, end = int(a), int(b)
                except Exception:
                    continue
                if start > end:
                    start, end = end, start
                indexes.extend(range(max(1, start), min(max_page, end) + 1))
            else:
                try:
                    page = int(part)
                except Exception:
                    continue
                if 1 <= page <= max_page:
                    indexes.append(page)
        seen = set()
        result = []
        for page in indexes:
            idx = page - 1
            if idx not in seen:
                result.append(idx)
                seen.add(idx)
        return result

