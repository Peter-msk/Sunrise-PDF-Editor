from __future__ import annotations

from ._imports import *
from .table_data import all_row_data, selected_row_data

class CommentsPanel(QWidget):
    """Left-sidebar annotation/comment list."""

    commentActivated = Signal(int)
    refreshRequested = Signal()
    exportRequested = Signal()
    deleteRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["쪽", "유형", "작성자", "내용"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemDoubleClicked.connect(lambda item: self._emit_current_page())
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        refresh_btn = QPushButton("새로고침")
        export_btn = QPushButton("CSV 저장")
        delete_btn = QPushButton("선택 삭제")
        refresh_btn.clicked.connect(self.refreshRequested.emit)
        export_btn.clicked.connect(self.exportRequested.emit)
        delete_btn.clicked.connect(self.deleteRequested.emit)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(refresh_btn)
        buttons.addWidget(export_btn)
        buttons.addWidget(delete_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

    def _emit_current_page(self) -> None:
        data = self.selected_comment()
        if data and isinstance(data.get("page_index"), int):
            self.commentActivated.emit(int(data["page_index"]))

    def selected_comment(self) -> dict | None:
        return selected_row_data(self.table)

    def update_for_doc(self, work_doc: Optional[PdfWorkDocument]) -> None:
        self.table.setRowCount(0)
        if work_doc is None:
            return
        rows: list[dict] = []
        try:
            for page_index in range(work_doc.page_count):
                page = work_doc.doc.load_page(page_index)
                annot = page.first_annot
                while annot is not None:
                    info = annot.info or {}
                    annot_type = annot.type[1] if annot.type else "Annot"
                    content = str(info.get("content") or info.get("subject") or "").replace("\r", " ").replace("\n", " ").strip()
                    author = str(info.get("title") or info.get("author") or "")
                    rows.append({
                        "page_index": page_index,
                        "xref": int(getattr(annot, "xref", 0) or 0),
                        "type": annot_type,
                        "author": author,
                        "content": content,
                    })
                    annot = annot.next
        except Exception as exc:
            rows.append({"page_index": -1, "xref": 0, "type": "오류", "author": "", "content": f"주석 목록을 읽지 못했습니다: {exc}"})

        self.table.setRowCount(len(rows))
        for row, data in enumerate(rows):
            page_text = str(data["page_index"] + 1) if data.get("page_index", -1) >= 0 else "-"
            values = [page_text, str(data.get("type") or ""), str(data.get("author") or ""), str(data.get("content") or "")[:500]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, data)
                self.table.setItem(row, col, item)

    def all_comments(self) -> list[dict]:
        return all_row_data(self.table)

__all__ = [name for name in globals() if not name.startswith('_')]
