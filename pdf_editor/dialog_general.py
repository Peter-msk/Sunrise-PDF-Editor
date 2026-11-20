from __future__ import annotations

from .common import *
from .ui.theme import apply_dialog_light_palette


class HelpDialog(QDialog):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("기능 설명서")
        self.resize(780, 720)
        self.setMinimumSize(520, 420)
        apply_dialog_light_palette(self)

        title = QLabel("Sunrise PDF Editor 기능 설명서")
        title.setProperty("dialogTitle", "1")

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

        close_btn = QPushButton("닫기")
        close_btn.setProperty("dialogPrimary", "1")
        close_btn.clicked.connect(self.accept)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)
        btn_layout.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(view, 1)
        layout.addLayout(btn_layout)
        apply_dialog_light_palette(self)


class ShortcutSettingsDialog(QDialog):
    """User-facing shortcut settings dialog.

    It edits only shortcut text and leaves all other JSON settings untouched.
    """

    def __init__(self, actions: list[QAction], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("단축키 설정")
        self.resize(740, 560)
        self.setMinimumSize(560, 420)
        apply_dialog_light_palette(self)
        self._actions = list(actions or [])
        self._edits: dict[QAction, QLineEdit] = {}

        info = QLabel("단축키를 수정한 뒤 저장하세요. 비워두면 해당 기능의 단축키가 해제됩니다.")
        info.setProperty("dialogTitle", "1")
        info.setWordWrap(True)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("기능명 또는 단축키 검색...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)

        self.table = QTableWidget(len(self._actions), 3)
        self.table.setHorizontalHeaderLabels(["기능", "현재 단축키", "새 단축키"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        for row, action in enumerate(self._actions):
            name = action.text().replace("&", "")
            current = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
            self.table.setItem(row, 0, QTableWidgetItem(name))
            self.table.setItem(row, 1, QTableWidgetItem(current or "-"))
            edit = QLineEdit(current)
            edit.setPlaceholderText("예: Ctrl+Shift+F")
            self.table.setCellWidget(row, 2, edit)
            self._edits[action] = edit
        self.table.resizeRowsToContents()

        reset_btn = QPushButton("기본값으로 되돌리기")
        clear_btn = QPushButton("선택 단축키 해제")
        save_btn = QPushButton("저장")
        save_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        reset_btn.clicked.connect(self.restore_defaults)
        clear_btn.clicked.connect(self.clear_selected_shortcuts)
        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)

        bottom = QHBoxLayout()
        bottom.addWidget(reset_btn)
        bottom.addWidget(clear_btn)
        bottom.addStretch(1)
        bottom.addWidget(save_btn)
        bottom.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(info)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        apply_dialog_light_palette(self)

    def _apply_filter(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for row, action in enumerate(self._actions):
            name = action.text().replace("&", "")
            shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
            haystack = f"{name} {shortcut}".lower()
            self.table.setRowHidden(row, bool(needle) and needle not in haystack)

    def restore_defaults(self) -> None:
        for action, edit in self._edits.items():
            edit.setText(str(action.property("defaultShortcut") or ""))

    def clear_selected_shortcuts(self) -> None:
        rows = {idx.row() for idx in self.table.selectionModel().selectedRows()}
        for row in rows:
            if 0 <= row < len(self._actions):
                edit = self._edits.get(self._actions[row])
                if edit is not None:
                    edit.clear()

    def shortcut_values(self) -> dict[QAction, str]:
        return {action: edit.text().strip() for action, edit in self._edits.items()}
