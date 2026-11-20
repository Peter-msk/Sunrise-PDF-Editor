from __future__ import annotations

from ._imports import *

class RecentFilesPanel(QWidget):
    """Recent PDF launcher panel with pin, folder and preview controls."""

    openRequested = Signal(str)
    clearRequested = Signal()
    pinRequested = Signal()
    folderRequested = Signal()
    previewRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._emit_open)
        open_btn = QPushButton("선택 열기")
        pin_btn = QPushButton("고정/해제")
        folder_btn = QPushButton("폴더 열기")
        preview_btn = QPushButton("미리보기")
        clear_btn = QPushButton("목록 지우기")
        open_btn.clicked.connect(self._emit_open)
        pin_btn.clicked.connect(self.pinRequested.emit)
        folder_btn.clicked.connect(self.folderRequested.emit)
        preview_btn.clicked.connect(self.previewRequested.emit)
        clear_btn.clicked.connect(self.clearRequested.emit)
        buttons = QGridLayout()
        buttons.addWidget(open_btn, 0, 0)
        buttons.addWidget(pin_btn, 0, 1)
        buttons.addWidget(folder_btn, 1, 0)
        buttons.addWidget(preview_btn, 1, 1)
        buttons.addWidget(clear_btn, 2, 0, 1, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(QLabel("최근 열었던 PDF / 고정 파일"))
        layout.addWidget(self.list, 1)
        layout.addLayout(buttons)

    def _emit_open(self, *args) -> None:
        path = self.selected_path()
        if path:
            self.openRequested.emit(str(path))

    def selected_path(self) -> str | None:
        item = self.list.currentItem()
        if item is None:
            return None
        path = item.data(Qt.ItemDataRole.UserRole)
        return str(path) if path else None

    def set_files(self, paths: list[str], pinned: list[str] | None = None) -> None:
        pinned = pinned or []
        self.list.clear()
        if not paths:
            self.list.addItem("최근 파일이 없습니다.")
            self.list.item(0).setFlags(self.list.item(0).flags() & ~Qt.ItemFlag.ItemIsEnabled)
            return
        for path in paths:
            prefix = "★ " if path in pinned else ""
            item = QListWidgetItem(prefix + Path(path).name)
            item.setToolTip(path)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.list.addItem(item)

__all__ = [name for name in globals() if not name.startswith('_')]
