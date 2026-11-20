from __future__ import annotations

from .common import *
from .ui.theme import apply_dialog_light_palette


@dataclass
class InsertItemRef:
    page_index: int
    xref: int
    label: str
    rect: fitz.Rect


class InsertItemManageDialog(QDialog):
    """Select editor-owned insert items for edit, move, or persistent delete."""

    deleteRequested = Signal()

    _TITLES = {
        "edit": "삽입 항목 수정",
        "move": "삽입 항목 이동",
        "delete": "삽입 항목 삭제",
    }
    _GUIDES = {
        "edit": "수정할 삽입 항목을 하나 선택하세요. 기존 문구와 서식을 불러옵니다.",
        "move": "이동할 항목을 선택하고 새 위치의 X/Y 좌표를 입력하세요.",
        "delete": (
            "삭제할 삽입 항목을 여러 개 선택할 수 있습니다. "
            "Ctrl 또는 Shift로 다중 선택한 뒤 [선택 삭제]를 누르세요. "
            "삭제 후에도 이 창은 유지됩니다."
        ),
    }
    _BUTTONS = {
        "edit": "선택 항목 수정",
        "move": "이동 적용",
        "delete": "선택 삭제",
    }

    def __init__(self, items: list[InsertItemRef], mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        if mode not in self._TITLES:
            raise ValueError(f"지원하지 않는 삽입 항목 관리 모드입니다: {mode}")
        self.items: list[InsertItemRef] = []
        self.mode = mode
        self.setWindowTitle(self._TITLES[mode])
        self.resize(700, 470)
        self.setMinimumSize(600, 400)
        apply_dialog_light_palette(self)

        self.guide_label = QLabel(self._GUIDES[mode])
        self.guide_label.setProperty("dialogInfoBox", "1")
        self.guide_label.setWordWrap(True)

        self.item_list = QListWidget()
        self.item_list.setAlternatingRowColors(True)
        self.item_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
            if mode == "delete"
            else QAbstractItemView.SelectionMode.SingleSelection
        )

        self.item_preview = QLabel("선택한 항목 정보가 여기에 표시됩니다.")
        self.item_preview.setProperty("dialogPreviewBox", "1")
        self.item_preview.setWordWrap(True)
        self.item_preview.setMinimumHeight(60)
        self.item_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.x_spin = QDoubleSpinBox()
        self.y_spin = QDoubleSpinBox()
        for spin in (self.x_spin, self.y_spin):
            spin.setRange(-10000, 10000)
            spin.setDecimals(1)
            spin.setSingleStep(5.0)
            spin.setKeyboardTracking(False)

        self.item_list.currentRowChanged.connect(self._on_item_changed)
        self.item_list.itemSelectionChanged.connect(self._update_delete_controls)
        if mode != "delete":
            self.item_list.itemDoubleClicked.connect(lambda *_: self.accept())

        coord_layout = QGridLayout()
        coord_layout.addWidget(QLabel("왼쪽 X(pt):"), 0, 0)
        coord_layout.addWidget(self.x_spin, 0, 1)
        coord_layout.addWidget(QLabel("위쪽 Y(pt):"), 1, 0)
        coord_layout.addWidget(self.y_spin, 1, 1)

        self.coord_box = QWidget()
        self.coord_box.setLayout(coord_layout)
        self.coord_box.setVisible(mode == "move")

        self.selection_label = QLabel("")
        self.selection_label.setProperty("dialogSection", "1")
        self.selection_label.setVisible(mode == "delete")

        self.select_all_btn = QPushButton("전체 선택")
        self.clear_selection_btn = QPushButton("선택 해제")
        self.select_all_btn.clicked.connect(self.item_list.selectAll)
        self.clear_selection_btn.clicked.connect(self.item_list.clearSelection)
        self.select_all_btn.setVisible(mode == "delete")
        self.clear_selection_btn.setVisible(mode == "delete")

        self.ok_btn = QPushButton(self._BUTTONS[mode])
        self.ok_btn.setProperty("dialogPrimary", "1")
        self.close_btn = QPushButton("닫기" if mode == "delete" else "취소")
        if mode == "delete":
            self.ok_btn.clicked.connect(self.deleteRequested.emit)
        else:
            self.ok_btn.clicked.connect(self.accept)
        self.close_btn.clicked.connect(self.reject)

        selection_tools = QHBoxLayout()
        selection_tools.addWidget(self.selection_label)
        selection_tools.addStretch(1)
        selection_tools.addWidget(self.select_all_btn)
        selection_tools.addWidget(self.clear_selection_btn)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.ok_btn)
        bottom.addWidget(self.close_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.guide_label)
        layout.addWidget(self.item_list, 1)
        layout.addWidget(self.item_preview)
        layout.addLayout(selection_tools)
        layout.addWidget(self.coord_box)
        layout.addLayout(bottom)

        self.set_items(items)
        apply_dialog_light_palette(self)

    def set_items(self, items: list[InsertItemRef]) -> None:
        """Replace the live list without closing the dialog."""
        self.items = list(items or [])
        self.item_list.blockSignals(True)
        try:
            self.item_list.clear()
            for item in self.items:
                widget_item = QListWidgetItem(item.label)
                widget_item.setData(Qt.ItemDataRole.UserRole, int(item.xref))
                widget_item.setToolTip(item.label)
                self.item_list.addItem(widget_item)
            if self.items:
                self.item_list.setCurrentRow(0)
        finally:
            self.item_list.blockSignals(False)
        if self.items:
            self._on_item_changed(0)
        else:
            self.item_preview.setText("현재 페이지에 해당하는 삽입 항목이 없습니다.")
        self._update_delete_controls()
        if not self.items and self.mode == "delete":
            self.selection_label.setText("현재 페이지에 남은 삽입 항목이 없습니다.")

    def _update_delete_controls(self) -> None:
        if self.mode != "delete":
            return
        selected_count = len(self.item_list.selectedItems())
        total_count = self.item_list.count()
        self.ok_btn.setEnabled(selected_count > 0)
        self.select_all_btn.setEnabled(total_count > 0)
        self.clear_selection_btn.setEnabled(selected_count > 0)
        if total_count:
            self.selection_label.setText(f"전체 {total_count}개 · 선택 {selected_count}개")
        else:
            self.selection_label.setText("현재 페이지에 남은 삽입 항목이 없습니다.")
        if selected_count:
            labels = [item.text() for item in self.item_list.selectedItems()[:3]]
            suffix = "" if selected_count <= 3 else f" 외 {selected_count - 3}개"
            self.item_preview.setText("선택 항목\n" + "\n".join(labels) + suffix)

    def _on_item_changed(self, row: int) -> None:
        if row < 0 or row >= len(self.items):
            return
        item = self.items[row]
        rect = item.rect
        if self.mode == "move":
            self.x_spin.setValue(float(rect.x0))
            self.y_spin.setValue(float(rect.y0))
        self.item_preview.setText(
            f"페이지 {item.page_index + 1} · xref {item.xref}\n"
            f"영역: ({rect.x0:.1f}, {rect.y0:.1f}) ~ ({rect.x1:.1f}, {rect.y1:.1f})\n"
            f"설명: {item.label}"
        )

    def selected_item(self) -> InsertItemRef | None:
        row = self.item_list.currentRow()
        if 0 <= row < len(self.items):
            return self.items[row]
        return None

    def selected_items(self) -> list[InsertItemRef]:
        rows = sorted({self.item_list.row(i) for i in self.item_list.selectedItems()})
        return [self.items[row] for row in rows if 0 <= row < len(self.items)]

    def selected_xref(self) -> int | None:
        item = self.selected_item()
        return int(item.xref) if item is not None else None

    def selected_xrefs(self) -> list[int]:
        return [int(item.xref) for item in self.selected_items()]

    def target_position(self) -> tuple[float, float]:
        return float(self.x_spin.value()), float(self.y_spin.value())
