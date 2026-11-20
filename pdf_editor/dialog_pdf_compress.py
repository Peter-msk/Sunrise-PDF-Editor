"""Sunrise PDF compression dialog, including attachment size guidance."""
from __future__ import annotations

from .common import *
from .ui.theme import apply_dialog_light_palette


class PdfCompressionDialog(QDialog):
    def __init__(self, source_name: str, source_size: int, default_path: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDF 용량 압축")
        self.resize(690, 430)
        self.setMinimumSize(560, 390)

        intro = QLabel("메일·전자결재·업무시스템에 첨부하기 위한 PDF 사본을 만듭니다. 원본 파일은 수정하지 않습니다.")
        intro.setProperty("dialogInfoBox", "1")
        intro.setWordWrap(True)
        self.source_label = QLabel(f"원본 문서: {source_name}\n현재 원본 파일 크기: {source_size / 1048576:.2f} MB" if source_size else
                                   f"문서: {source_name}\n현재 원본 파일 크기를 확인할 수 없습니다.")
        self.source_label.setWordWrap(True)
        self.source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_label.setToolTip(source_name)

        self.preset_combo = QComboBox()
        self.preset_combo.addItem("화질 유지 · 문서 구조 최적화", "lossless")
        self.preset_combo.addItem("균형 · 일반 업무문서 권장", "balanced")
        self.preset_combo.addItem("높은 압축 · 스캔문서 중심", "strong")
        self.preset_combo.setCurrentIndex(1)
        self.preset_combo.currentIndexChanged.connect(self._refresh_info)

        self.target_checkbox = QCheckBox("첨부 제한 용량에 맞춰 압축 시도")
        self.target_checkbox.setChecked(True)
        self.target_spin = QDoubleSpinBox()
        self.target_spin.setRange(0.1, 2048.0)
        self.target_spin.setDecimals(1)
        self.target_spin.setSingleStep(1.0)
        self.target_spin.setSuffix(" MB")
        self.target_spin.setKeyboardTracking(False)
        self.target_spin.setValue(10.0)
        self.target_checkbox.toggled.connect(self.target_spin.setEnabled)

        self.path_edit = QLineEdit(default_path)
        self.path_edit.setClearButtonEnabled(True)
        self.path_edit.textChanged.connect(self._refresh_info)
        browse = QPushButton("저장 위치")
        browse.clicked.connect(self._browse)

        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setProperty("dialogPreviewBox", "1")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        form = QGridLayout()
        form.setColumnStretch(1, 1)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(9)
        form.addWidget(QLabel("압축 수준"), 0, 0)
        form.addWidget(self.preset_combo, 0, 1, 1, 2)
        form.addWidget(self.target_checkbox, 1, 0, 1, 2)
        form.addWidget(self.target_spin, 1, 2)
        form.addWidget(QLabel("결과 PDF"), 2, 0)
        form.addWidget(self.path_edit, 2, 1)
        form.addWidget(browse, 2, 2)

        self.run_button = QPushButton("압축하여 사본 저장")
        self.run_button.setProperty("dialogPrimary", "1")
        cancel = QPushButton("취소")
        self.run_button.clicked.connect(self._accept_validated)
        cancel.clicked.connect(self.reject)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(self.run_button)
        footer.addWidget(cancel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addWidget(self.source_label)
        layout.addLayout(form)
        layout.addWidget(self.detail)
        layout.addStretch(1)
        layout.addLayout(footer)
        self._refresh_info()
        apply_dialog_light_palette(self)

    def _refresh_info(self, *_args) -> None:
        mode = self.preset()
        warning = {
            "lossless": "이미지 해상도를 변경하지 않습니다. 원본이 이미 최적화된 경우 감소 폭이 작을 수 있습니다.",
            "balanced": "텍스트·벡터는 유지하며 큰 스캔 이미지만 압축을 시도합니다. 일부 이미지 화질이 달라질 수 있습니다.",
            "strong": "이미지 해상도·화질을 더 낮출 수 있습니다. 작은 글씨와 스캔 도면은 결과를 확인하세요.",
        }[mode]
        path = self.path_edit.text().strip()
        self.path_edit.setToolTip(path)
        self.detail.setText(f"{warning}\n\n전체 저장 경로: {path}\n목표 용량은 보장되지 않습니다. 성공 시 실제 용량을 표시합니다.")

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "압축 결과 저장", self.path_edit.text().strip(), "PDF 파일 (*.pdf)")
        if path:
            self.path_edit.setText(path)

    def _accept_validated(self) -> None:
        if not self.path_edit.text().strip():
            QMessageBox.warning(self, "결과 저장 경로", "압축 결과 PDF의 저장 위치를 지정하세요.")
            return
        super().accept()

    def preset(self) -> str:
        return str(self.preset_combo.currentData() or "balanced")

    def target_mb(self) -> float | None:
        return float(self.target_spin.value()) if self.target_checkbox.isChecked() else None

    def output_path(self) -> str:
        path = Path(self.path_edit.text().strip())
        if path.suffix.lower() != ".pdf":
            path = path.with_suffix(".pdf")
        return str(path)
