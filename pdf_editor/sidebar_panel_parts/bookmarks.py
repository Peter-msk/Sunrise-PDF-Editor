from __future__ import annotations

from ._imports import *

class BookmarksPanel(QWidget):
    """Left-sidebar bookmark tree for PDF outline navigation and basic editing."""

    bookmarkActivated = Signal(int)
    refreshRequested = Signal()
    addRequested = Signal()
    renameRequested = Signal()
    deleteRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._toc: list[list] = []
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["북마크", "쪽"])
        self.tree.setRootIsDecorated(True)
        self.tree.itemActivated.connect(self._emit_item_page)
        self.tree.itemDoubleClicked.connect(self._emit_item_page)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        refresh_btn = QPushButton("새로고침")
        add_btn = QPushButton("현재 쪽 추가")
        rename_btn = QPushButton("이름 변경")
        delete_btn = QPushButton("삭제")
        refresh_btn.clicked.connect(self.refreshRequested.emit)
        add_btn.clicked.connect(self.addRequested.emit)
        rename_btn.clicked.connect(self.renameRequested.emit)
        delete_btn.clicked.connect(self.deleteRequested.emit)

        buttons = QGridLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(refresh_btn, 0, 0)
        buttons.addWidget(add_btn, 0, 1)
        buttons.addWidget(rename_btn, 1, 0)
        buttons.addWidget(delete_btn, 1, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.tree, 1)
        layout.addLayout(buttons)

    def _emit_item_page(self, item: QTreeWidgetItem, column: int = 0) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole) or {}
        page_index = data.get("page_index") if isinstance(data, dict) else None
        if isinstance(page_index, int) and page_index >= 0:
            self.bookmarkActivated.emit(page_index)

    def selected_toc_index(self) -> int | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole) or {}
        value = data.get("toc_index") if isinstance(data, dict) else None
        return value if isinstance(value, int) else None

    def update_for_doc(self, work_doc: Optional[PdfWorkDocument]) -> None:
        self.tree.clear()
        self._toc = []
        if work_doc is None:
            self.tree.addTopLevelItem(QTreeWidgetItem(["PDF를 열면 북마크가 표시됩니다.", ""]))
            return
        try:
            toc = work_doc.doc.get_toc(simple=True) or []
            self._toc = [list(row[:3]) for row in toc]
            if not self._toc:
                self.tree.addTopLevelItem(QTreeWidgetItem(["이 PDF에는 북마크가 없습니다.", ""]))
                return
            stack: list[QTreeWidgetItem] = []
            for idx, row in enumerate(self._toc):
                level = int(row[0] or 1)
                title = str(row[1] or f"북마크 {idx + 1}")
                page = int(row[2] or 0)
                item = QTreeWidgetItem([title, str(page) if page > 0 else "-"])
                item.setData(0, Qt.ItemDataRole.UserRole, {"toc_index": idx, "page_index": max(0, page - 1) if page > 0 else -1})
                if level <= 1 or not stack:
                    self.tree.addTopLevelItem(item)
                    stack = [item]
                else:
                    parent_index = min(level - 2, len(stack) - 1)
                    stack[parent_index].addChild(item)
                    if len(stack) >= level:
                        stack = stack[:level - 1]
                    stack.append(item)
            self.tree.expandAll()
        except Exception as exc:
            self.tree.addTopLevelItem(QTreeWidgetItem([f"북마크를 읽지 못했습니다: {exc}", ""]))

__all__ = [name for name in globals() if not name.startswith('_')]
