from __future__ import annotations

from ._imports import *
from ..ui.theme import is_dark_theme_active


class HistoryPanel(QWidget):
    """In-session work history panel with Photoshop-style state restore."""

    clearRequested = Signal()
    exportRequested = Signal()
    undoRequested = Signal()
    redoRequested = Signal()
    restoreRequested = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("inspectorPanelSurface")
        self.title = QLabel("현재 실행 중 작업 이력")
        self.title.setObjectName("historyPanelTitle")
        self.title.setStyleSheet("font-weight: 600; color: #263746;")

        self.undo_btn = QPushButton("실행 취소")
        self.redo_btn = QPushButton("다시 실행")
        self.undo_btn.setToolTip("직전 작업 상태로 돌아갑니다.")
        self.redo_btn.setToolTip("되돌린 작업을 다시 적용합니다.")
        self.undo_btn.clicked.connect(self.undoRequested.emit)
        self.redo_btn.clicked.connect(self.redoRequested.emit)

        self.list = QListWidget()
        self.list.setObjectName("historyList")
        self.list.setAlternatingRowColors(True)
        self.list.itemClicked.connect(self._emit_restore_from_item)

        export_btn = QPushButton("TXT 저장")
        clear_btn = QPushButton("이력 지우기")
        export_btn.clicked.connect(self.exportRequested.emit)
        clear_btn.clicked.connect(self.clearRequested.emit)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.title, 1)
        header.addWidget(self.undo_btn)
        header.addWidget(self.redo_btn)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(export_btn)
        buttons.addStretch(1)
        buttons.addWidget(clear_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addWidget(self.list, 1)
        layout.addLayout(buttons)
        self.refresh_theme()
        self.set_nav_enabled(False, False)

    def refresh_theme(self, _mode: str | None = None) -> None:
        if is_dark_theme_active():
            self.title.setStyleSheet("font-weight: 600; color: #E6EEF6;")
        else:
            self.title.setStyleSheet("font-weight: 600; color: #263746;")

    def set_nav_enabled(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_btn.setEnabled(bool(can_undo))
        self.redo_btn.setEnabled(bool(can_redo))

    def add_history(self, text: str, state_index: int | None = None) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        item = QListWidgetItem(f"[{stamp}] {text}")
        if state_index is not None:
            item.setData(Qt.ItemDataRole.UserRole, int(state_index))
        self.list.insertItem(0, item)
        while self.list.count() > 300:
            self.list.takeItem(self.list.count() - 1)

    def populate_from_states(self, states: list[dict], current_index: int | None = None) -> None:
        self.list.blockSignals(True)
        try:
            self.list.clear()
            if current_index is None:
                current_index = len(states) - 1
            current_index = min(int(current_index), len(states) - 1)
            for idx in range(current_index, -1, -1):
                state = states[idx]
                stamp = str(state.get("history_stamp") or "")
                label = str(state.get("history_text") or f"작업 {idx + 1}")
                prefix = f"[{stamp}] " if stamp else ""
                item = QListWidgetItem(prefix + label)
                item.setData(Qt.ItemDataRole.UserRole, idx)
                if idx == current_index:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.list.addItem(item)
        finally:
            self.list.blockSignals(False)

    def _emit_restore_from_item(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(value, int):
            self.restoreRequested.emit(value)

    def all_history(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count()) if self.list.item(i) is not None]

    def clear_history(self) -> None:
        self.list.clear()


__all__ = [name for name in globals() if not name.startswith("_")]
