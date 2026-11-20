from __future__ import annotations

from ..common import *
from ..ui.theme import apply_dialog_light_palette


class PageSizeNormalizeDialog(QDialog):
    def __init__(self, page_count: int, selected_count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("페이지 크기 통일")
        self.resize(540, 280)
        apply_dialog_light_palette(self)
        self.scope_combo = QComboBox()
        self.scope_combo.addItem(f"전체 페이지 ({page_count}쪽)", "all")
        self.scope_combo.addItem(f"선택 페이지 ({selected_count}쪽)", "selected")
        self.scope_combo.setCurrentIndex(1 if selected_count else 0)
        self.size_combo = QComboBox()
        self.size_combo.addItem("A4 세로", "a4p")
        self.size_combo.addItem("A4 가로", "a4l")
        self.size_combo.addItem("A3 세로", "a3p")
        self.size_combo.addItem("A3 가로", "a3l")
        self.size_combo.addItem("현재 페이지 크기", "current")
        self.fit_combo = QComboBox()
        self.fit_combo.addItem("비율 유지 - 페이지 안에 맞춤", "contain")
        self.fit_combo.addItem("비율 유지 - 페이지 채움", "cover")
        self.fit_combo.addItem("페이지 전체에 늘림", "stretch")
        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(0, 100)
        self.margin_spin.setValue(0)
        self.margin_spin.setSuffix(" mm")
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("적용 범위:"), 0, 0)
        form.addWidget(self.scope_combo, 0, 1)
        form.addWidget(QLabel("목표 크기:"), 1, 0)
        form.addWidget(self.size_combo, 1, 1)
        form.addWidget(QLabel("배치 방식:"), 2, 0)
        form.addWidget(self.fit_combo, 2, 1)
        form.addWidget(QLabel("여백:"), 3, 0)
        form.addWidget(self.margin_spin, 3, 1)
        info = QLabel("선택 페이지는 새 페이지 크기에 맞춰 다시 배치됩니다. 일부 주석/양식은 평탄화될 수 있습니다.")
        info.setWordWrap(True)
        info.setProperty("dialogInfoBox", "1")
        ok_btn = QPushButton("크기 통일")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(form)
        layout.addWidget(info)
        layout.addStretch(1)
        layout.addLayout(bottom)
        apply_dialog_light_palette(self)

    def scope(self) -> str:
        return str(self.scope_combo.currentData() or "all")

    def size_mode(self) -> str:
        return str(self.size_combo.currentData() or "a4p")

    def fit_mode(self) -> str:
        return str(self.fit_combo.currentData() or "contain")

    def margin_mm(self) -> int:
        return int(self.margin_spin.value())
