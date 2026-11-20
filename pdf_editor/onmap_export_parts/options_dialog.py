from __future__ import annotations

from ..ui.theme import apply_dialog_light_palette
from ._imports import *


class _OnMapImageExportOptionsDialog(QDialog):
    """On-Map export options: DPI, output format, and PNG transparency mode."""

    def __init__(
        self,
        title: str,
        default_dpi: int,
        default_format: str = "png",
        default_png_mode: str = ONMAP_EXPORT_PNG_MODE_ALPHA,
        default_png_threshold: int = ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(600, 370)
        self.setMinimumSize(540, 310)
        apply_dialog_light_palette(self)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, ONMAP_MAX_EXPORT_DPI)
        self.dpi_spin.setSingleStep(10)
        self.dpi_spin.setValue(max(72, min(int(default_dpi or ONMAP_EXPORT_DEFAULT_DPI), ONMAP_MAX_EXPORT_DPI)))

        self.format_combo = QComboBox()
        self.format_combo.addItem("PNG - 투명도 지원", "png")
        self.format_combo.addItem("JPG - 흰 배경", "jpg")
        default_format = str(default_format or "png").lower()
        self.format_combo.setCurrentIndex(1 if default_format in {"jpg", "jpeg"} else 0)

        self.png_mode_combo = QComboBox()
        self.png_mode_combo.addItem("A안 - PDF 알파/원본 투명도 유지", ONMAP_EXPORT_PNG_MODE_ALPHA)
        self.png_mode_combo.addItem("B안 - 흰 배경 투명 처리(강화)", ONMAP_EXPORT_PNG_MODE_EDGE_WHITE)
        default_png_mode = str(default_png_mode or ONMAP_EXPORT_PNG_MODE_ALPHA).lower()
        self.png_mode_combo.setCurrentIndex(1 if default_png_mode == ONMAP_EXPORT_PNG_MODE_EDGE_WHITE else 0)

        self.png_threshold_spin = QSpinBox()
        self.png_threshold_spin.setRange(ONMAP_EXPORT_PNG_THRESHOLD_MIN, ONMAP_EXPORT_PNG_THRESHOLD_MAX)
        self.png_threshold_spin.setSingleStep(1)
        self.png_threshold_spin.setValue(max(ONMAP_EXPORT_PNG_THRESHOLD_MIN, min(int(default_png_threshold or ONMAP_EXPORT_PNG_THRESHOLD_DEFAULT), ONMAP_EXPORT_PNG_THRESHOLD_MAX)))
        self.png_threshold_spin.setToolTip("PNG B안 흰 배경 제거 민감도입니다. 값이 높을수록 더 많은 근접 흰색을 투명 처리합니다.")

        self.help_label = QLabel(
            "PNG A안은 PDF 렌더러의 알파 채널을 그대로 보존합니다.\n"
            "PNG B안은 외곽/근접 배경을 먼저 제거하고, 효과가 없으면 순백색 배경을 강화 제거합니다.\n"
            "JPG는 투명도를 지원하지 않으므로 흰 배경으로 저장합니다."
        )
        self.help_label.setProperty("dialogInfoBox", "1")
        self.help_label.setWordWrap(True)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("DPI:"), 0, 0)
        form.addWidget(self.dpi_spin, 0, 1)
        form.addWidget(QLabel("저장 형식:"), 1, 0)
        form.addWidget(self.format_combo, 1, 1)
        form.addWidget(QLabel("PNG 방식:"), 2, 0)
        form.addWidget(self.png_mode_combo, 2, 1)
        form.addWidget(QLabel("PNG B안 민감도:"), 3, 0)
        form.addWidget(self.png_threshold_spin, 3, 1)
        form.addWidget(self.help_label, 4, 0, 1, 2)

        ok_btn = QPushButton("계속")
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
        layout.addStretch(1)
        layout.addLayout(bottom)

        self.format_combo.currentIndexChanged.connect(self._sync_png_mode_enabled)
        self.png_mode_combo.currentIndexChanged.connect(self._sync_png_mode_enabled)
        self._sync_png_mode_enabled()
        apply_dialog_light_palette(self)

    def _sync_png_mode_enabled(self) -> None:
        is_png = self.image_format() == "png"
        is_edge_white = self.png_mode() == ONMAP_EXPORT_PNG_MODE_EDGE_WHITE
        self.png_mode_combo.setEnabled(is_png)
        self.png_threshold_spin.setEnabled(is_png and is_edge_white)

    def dpi(self) -> int:
        return int(self.dpi_spin.value())

    def image_format(self) -> str:
        value = self.format_combo.currentData()
        return str(value or "png").lower()

    def png_mode(self) -> str:
        value = self.png_mode_combo.currentData()
        value = str(value or ONMAP_EXPORT_PNG_MODE_ALPHA).lower()
        if value not in {ONMAP_EXPORT_PNG_MODE_ALPHA, ONMAP_EXPORT_PNG_MODE_EDGE_WHITE}:
            value = ONMAP_EXPORT_PNG_MODE_ALPHA
        return value

    def png_threshold(self) -> int:
        return int(self.png_threshold_spin.value())
