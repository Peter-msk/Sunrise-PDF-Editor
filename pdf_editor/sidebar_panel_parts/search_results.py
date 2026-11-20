from __future__ import annotations

from ._imports import *
from .table_data import all_row_data

class SearchResultsPanel(QWidget):
    """Left-sidebar search result table."""

    resultActivated = Signal(int)
    resultDataActivated = Signal(dict)

    def __init__(self) -> None:
        super().__init__()
        self.summary = QLabel("문서 검색을 실행하면 결과가 표시됩니다.")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["쪽", "건수", "미리보기"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemDoubleClicked.connect(lambda item: self._emit_current_page())
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        clear_btn = QPushButton("결과 지우기")
        clear_btn.clicked.connect(self.clear_results)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignRight)

    def _emit_current_page(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(data, dict) and isinstance(data.get("page_index"), int):
            try:
                self.resultDataActivated.emit(data)
            except Exception:
                pass
            self.resultActivated.emit(int(data["page_index"]))

    def set_results(self, term: str, results: list[dict]) -> None:
        total = sum(int(row.get("count") or 0) for row in results)
        self.summary.setText(f"검색어: {term} / 총 {total}건 / {len(results)}쪽")
        self.table.setRowCount(len(results))
        for row, data in enumerate(results):
            values = [str(int(data.get("page_index", 0)) + 1), str(data.get("count") or 0), str(data.get("snippet") or "")[:500]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, data)
                self.table.setItem(row, col, item)

    def clear_results(self) -> None:
        self.summary.setText("문서 검색을 실행하면 결과가 표시됩니다.")
        self.table.setRowCount(0)

    def all_results(self) -> list[dict]:
        return all_row_data(self.table)

__all__ = [name for name in globals() if not name.startswith('_')]
