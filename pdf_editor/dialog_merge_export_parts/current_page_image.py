from __future__ import annotations

from .shared import *
from .shared import _parent_settings, _settings_values


class CurrentPageImageExportDialog(QDialog):
    def __init__(self, default_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = _parent_settings(parent)
        from ..ui.theme import apply_dialog_light_palette
        self.setWindowTitle("현재 페이지 이미지 저장")
        self.resize(700, 360)
        self.setMinimumSize(600, 320)
        apply_dialog_light_palette(self)

        saved_dir = str(self.settings.value(GENERAL_IMAGE_LAST_DIR_KEY, "", str) or "") if self.settings is not None else ""
        saved_format = str(self.settings.value(GENERAL_IMAGE_FORMAT_KEY, "png", str) or "png").lower() if self.settings is not None else "png"
        saved_dpi = int(self.settings.value(GENERAL_IMAGE_DPI_KEY, 300, int)) if self.settings is not None else 300
        fmt = "jpg" if saved_format in {"jpg", "jpeg"} else "png"
        base = Path(default_path)
        if saved_dir and Path(saved_dir).is_dir():
            base = Path(saved_dir) / base.name
        base = base.with_suffix(".jpg" if fmt == "jpg" else ".png")

        self.output_edit = QLineEdit(str(base))
        self.output_edit.setClearButtonEnabled(True)
        self.output_edit.textChanged.connect(self._sync_output_preview)
        browse_btn = QPushButton("저장 위치")
        browse_btn.clicked.connect(self.choose_output)

        self.output_preview = QLabel()
        self.output_preview.setProperty("dialogPreviewBox", "1")
        self.output_preview.setWordWrap(True)
        self.output_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["PNG", "JPG"])
        self.format_combo.setCurrentText("JPG" if fmt == "jpg" else "PNG")
        self.format_combo.currentTextChanged.connect(self._sync_output_preview)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 1200)
        self.dpi_spin.setSingleStep(10)
        self.dpi_spin.setKeyboardTracking(False)
        self.dpi_spin.setValue(max(72, min(saved_dpi, 1200)))

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("저장 파일:"), 0, 0)
        form.addWidget(self.output_edit, 0, 1)
        form.addWidget(browse_btn, 0, 2)
        form.addWidget(QLabel("형식:"), 1, 0)
        form.addWidget(self.format_combo, 1, 1)
        form.addWidget(QLabel("DPI:"), 2, 0)
        form.addWidget(self.dpi_spin, 2, 1)

        dpi_hint = QLabel("기본값은 300 DPI이며, 필요한 경우 숫자를 직접 입력할 수 있습니다.")
        dpi_hint.setProperty("dialogHint", "1")
        dpi_hint.setWordWrap(True)

        ok_btn = QPushButton("이미지 저장")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        guide = QLabel("현재 페이지를 지정한 이미지 형식과 해상도로 저장합니다. 원본 PDF는 변경되지 않습니다.")
        guide.setProperty("dialogInfoBox", "1")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        layout.addLayout(form)
        layout.addWidget(dpi_hint)
        layout.addWidget(self.output_preview)
        layout.addStretch(1)
        layout.addLayout(bottom)
        self._sync_output_preview()

    def _sync_output_preview(self) -> None:
        resolved = self.output_path() or self.output_edit.text().strip()
        self.output_edit.setToolTip(resolved)
        self.output_preview.setText(f"전체 저장 경로\n{resolved}" if resolved else "저장 경로를 지정하세요.")

    def choose_output(self) -> None:
        fmt = self.image_format()
        filter_text = "PNG 이미지 (*.png)" if fmt == "png" else "JPEG 이미지 (*.jpg *.jpeg)"
        path, _ = QFileDialog.getSaveFileName(self, "현재 페이지 이미지 저장", self.output_edit.text().strip(), filter_text)
        if path:
            self.output_edit.setText(path)

    def image_format(self) -> str:
        return "jpg" if self.format_combo.currentText().lower() in {"jpg", "jpeg"} else "png"

    def dpi(self) -> int:
        return int(self.dpi_spin.value())

    def output_path(self) -> str:
        raw = self.output_edit.text().strip()
        if not raw:
            return ""
        desired = ".jpg" if self.image_format() == "jpg" else ".png"
        path = Path(raw)
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            path = Path(str(path) + desired)
        elif self.image_format() == "png" and path.suffix.lower() != ".png":
            path = path.with_suffix(".png")
        elif self.image_format() == "jpg" and path.suffix.lower() not in {".jpg", ".jpeg"}:
            path = path.with_suffix(".jpg")
        return str(path)

    def accept(self) -> None:
        out = self.output_path()
        if not out:
            QMessageBox.warning(self, "현재 페이지 이미지 저장", "저장 파일을 지정하세요.")
            return
        self.output_edit.setText(out)
        _settings_values(self.settings, {
            GENERAL_IMAGE_LAST_DIR_KEY: str(Path(out).parent),
            GENERAL_IMAGE_DPI_KEY: self.dpi(),
            GENERAL_IMAGE_FORMAT_KEY: self.image_format(),
        })
        super().accept()
