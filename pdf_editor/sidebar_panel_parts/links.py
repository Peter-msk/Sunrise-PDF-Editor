from __future__ import annotations

from ._imports import *
from .table_data import all_row_data, selected_row_data

class LinkPanel(QWidget):
    """Left-sidebar PDF link inspection panel."""

    linkActivated = Signal(int)
    refreshRequested = Signal()
    exportRequested = Signal()
    deleteRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.summary = QLabel("PDF를 열면 링크 목록이 표시됩니다.")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["쪽", "종류", "대상", "영역"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemDoubleClicked.connect(lambda item: self._emit_current_page())
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        refresh_btn = QPushButton("새로고침")
        export_btn = QPushButton("CSV 저장")
        delete_btn = QPushButton("선택 제거")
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
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

    def _emit_current_page(self) -> None:
        data = self.selected_link()
        if data and isinstance(data.get("page_index"), int):
            self.linkActivated.emit(int(data["page_index"]))

    def selected_link(self) -> dict | None:
        return selected_row_data(self.table)

    def all_links(self) -> list[dict]:
        return all_row_data(self.table)

    def update_for_doc(self, work_doc: Optional[PdfWorkDocument]) -> None:
        self.table.setRowCount(0)
        if work_doc is None:
            self.summary.setText("PDF를 열면 링크 목록이 표시됩니다.")
            return
        rows: list[dict] = []
        try:
            for page_index in range(work_doc.page_count):
                page = work_doc.doc.load_page(page_index)
                for link_no, link in enumerate(page.get_links() or []):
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
                    rect = link.get("from")
                    rect_text = ""
                    try:
                        r = fitz.Rect(rect)
                        rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                    except Exception:
                        rect_text = "-"
                    rows.append({"page_index": page_index, "link_no": link_no, "type": link_type, "target": target, "rect": rect_text, "raw": link})
        except Exception as exc:
            rows.append({"page_index": -1, "link_no": -1, "type": "오류", "target": f"링크를 읽지 못했습니다: {exc}", "rect": "", "raw": {}})
        self.summary.setText(f"링크: {len([r for r in rows if r.get('page_index', -1) >= 0])}개")
        self.table.setRowCount(len(rows))
        for row, data in enumerate(rows):
            page_text = str(data.get("page_index", -1) + 1) if int(data.get("page_index", -1)) >= 0 else "-"
            values = [page_text, str(data.get("type") or ""), str(data.get("target") or "")[:800], str(data.get("rect") or "")]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, data)
                self.table.setItem(row, col, item)

__all__ = [name for name in globals() if not name.startswith('_')]
