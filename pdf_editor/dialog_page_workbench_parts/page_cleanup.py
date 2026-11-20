from __future__ import annotations

from ..common import *
from ..ui.theme import apply_dialog_light_palette


class BlankPageCleanupDialog(QDialog):
    def __init__(self, page_count: int, selected_count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("빈 페이지 감지/삭제")
        self.resize(520, 260)
        apply_dialog_light_palette(self)
        self.scope_combo = QComboBox()
        self.scope_combo.addItem(f"전체 페이지 검사 ({page_count}쪽)", "all")
        self.scope_combo.addItem(f"선택 페이지 검사 ({selected_count}쪽)", "selected")
        self.scope_combo.setCurrentIndex(1 if selected_count else 0)
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(90, 100)
        self.threshold_spin.setValue(99)
        self.threshold_spin.setSuffix(" % 이상 흰색")
        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(24, 100)
        self.dpi_spin.setValue(36)
        self.dpi_spin.setSuffix(" dpi")
        self.confirm_check = QCheckBox("감지 결과를 확인하고 삭제")
        self.confirm_check.setChecked(True)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("검사 범위:"), 0, 0)
        form.addWidget(self.scope_combo, 0, 1)
        form.addWidget(QLabel("빈 페이지 기준:"), 1, 0)
        form.addWidget(self.threshold_spin, 1, 1)
        form.addWidget(QLabel("검사 해상도:"), 2, 0)
        form.addWidget(self.dpi_spin, 2, 1)
        form.addWidget(self.confirm_check, 3, 1)
        info = QLabel("스캔 가장자리나 작은 도장이 있는 페이지는 빈 페이지로 보지 않을 수 있습니다.")
        info.setProperty("dialogInfoBox", "1")
        info.setWordWrap(True)
        ok_btn = QPushButton("검사/삭제")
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

    def threshold_percent(self) -> int:
        return int(self.threshold_spin.value())

    def dpi(self) -> int:
        return int(self.dpi_spin.value())

    def confirm_before_delete(self) -> bool:
        return bool(self.confirm_check.isChecked())
