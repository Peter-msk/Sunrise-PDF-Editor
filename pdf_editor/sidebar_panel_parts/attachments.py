from __future__ import annotations

from ._imports import *

class AttachmentsPanel(QWidget):
    """Left-sidebar PDF embedded-file panel."""

    attachmentActivated = Signal(int)
    refreshRequested = Signal()
    saveRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["파일명", "크기", "설명"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        refresh_btn = QPushButton("새로고침")
        save_btn = QPushButton("선택 저장")
        refresh_btn.clicked.connect(self.refreshRequested.emit)
        save_btn.clicked.connect(self.saveRequested.emit)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(refresh_btn)
        buttons.addWidget(save_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

    def selected_attachment_index(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(data, dict) and isinstance(data.get("index"), int):
            return int(data["index"])
        return None

    def update_for_doc(self, work_doc: Optional[PdfWorkDocument]) -> None:
        self.table.setRowCount(0)
        if work_doc is None:
            return
        try:
            count = int(work_doc.doc.embfile_count()) if hasattr(work_doc.doc, "embfile_count") else 0
            self.table.setRowCount(count)
            for index in range(count):
                info = work_doc.doc.embfile_info(index) or {}
                name = str(info.get("filename") or info.get("name") or f"embedded_{index + 1}")
                size = int(info.get("size") or info.get("length") or 0)
                desc = str(info.get("desc") or info.get("description") or "")
                values = [name, f"{size:,} B" if size else "-", desc]
                for col, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    if col == 0:
                        item.setData(Qt.ItemDataRole.UserRole, {"index": index, "name": name, "info": info})
                    self.table.setItem(index, col, item)
        except Exception as exc:
            self.table.setRowCount(1)
            self.table.setItem(0, 0, QTableWidgetItem(f"첨부파일을 읽지 못했습니다: {exc}"))

__all__ = [name for name in globals() if not name.startswith('_')]
