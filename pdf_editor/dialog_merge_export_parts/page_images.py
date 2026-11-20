from __future__ import annotations

from .shared import *
from .shared import _parent_settings, _settings_values


class PageImageExportDialog(QDialog):
    def __init__(self, page_count: int, default_range: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = _parent_settings(parent)
        from ..ui.theme import apply_dialog_light_palette
        self.setWindowTitle("페이지 이미지 추출")
        self.resize(640, 380)
        self.setMinimumSize(560, 330)
        apply_dialog_light_palette(self)
        self.page_count = page_count

        self.range_edit = QLineEdit(default_range)
        self.range_edit.setPlaceholderText("예: 1,3,5-7 / 비우면 전체")

        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("이미지를 저장할 폴더")
        self.folder_edit.setClearButtonEnabled(True)
        self.folder_edit.textChanged.connect(self._sync_folder_preview)
        folder_btn = QPushButton("저장 경로")
        folder_btn.clicked.connect(self.choose_folder)

        self.folder_preview = QLabel()
        self.folder_preview.setProperty("dialogPreviewBox", "1")
        self.folder_preview.setWordWrap(True)
        self.folder_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["PNG", "JPG", "JPEG"])

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 1200)
        self.dpi_spin.setSingleStep(10)
        self.dpi_spin.setKeyboardTracking(False)

        try:
            self.folder_edit.setText(str(self.settings.value(GENERAL_IMAGE_LAST_DIR_KEY, "", str) or ""))
            saved_format = str(self.settings.value(GENERAL_IMAGE_FORMAT_KEY, "png", str) or "png").upper()
            self.format_combo.setCurrentText("JPG" if saved_format in {"JPG", "JPEG"} else "PNG")
            self.dpi_spin.setValue(max(72, min(int(self.settings.value(GENERAL_IMAGE_DPI_KEY, 300, int)), 1200)))
        except Exception:
            self.dpi_spin.setValue(300)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("페이지:"), 0, 0)
        form.addWidget(self.range_edit, 0, 1, 1, 2)
        form.addWidget(QLabel(f"전체 {page_count}쪽, 예: 1,3,5-7"), 1, 1, 1, 2)
        form.addWidget(QLabel("저장 경로:"), 2, 0)
        form.addWidget(self.folder_edit, 2, 1)
        form.addWidget(folder_btn, 2, 2)
        form.addWidget(QLabel("형식:"), 3, 0)
        form.addWidget(self.format_combo, 3, 1)
        form.addWidget(QLabel("DPI:"), 4, 0)
        form.addWidget(self.dpi_spin, 4, 1)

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
        guide = QLabel("선택 페이지를 이미지로 저장합니다. DPI가 높을수록 해상도와 처리 시간이 증가합니다.")
        guide.setProperty("dialogInfoBox", "1")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        layout.addLayout(form)
        layout.addWidget(dpi_hint)
        layout.addWidget(self.folder_preview)
        layout.addStretch(1)
        layout.addLayout(bottom)
        self._sync_folder_preview()

    def _sync_folder_preview(self) -> None:
        folder = self.folder()
        self.folder_edit.setToolTip(folder)
        self.folder_preview.setText(f"전체 저장 폴더\n{folder}" if folder else "저장할 폴더를 선택하세요.")

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "이미지 저장 폴더 선택", self.folder_edit.text().strip())
        if folder:
            self.folder_edit.setText(folder)

    def page_range(self) -> str:
        return self.range_edit.text().strip()

    def folder(self) -> str:
        return self.folder_edit.text().strip()

    def image_format(self) -> str:
        return self.format_combo.currentText().lower()

    def dpi(self) -> int:
        return int(self.dpi_spin.value())

    def open_after_create(self) -> bool:
        return False

    def accept(self) -> None:
        if not self.folder():
            QMessageBox.warning(self, "페이지 이미지 추출", "저장 경로를 선택하세요.")
            return
        try:
            parse_page_ranges(self.page_range(), self.page_count)
        except Exception as exc:
            QMessageBox.warning(self, "페이지 범위 오류", str(exc))
            return
        _settings_values(self.settings, {
            GENERAL_IMAGE_LAST_DIR_KEY: self.folder(),
            GENERAL_IMAGE_DPI_KEY: self.dpi(),
            GENERAL_IMAGE_FORMAT_KEY: self.image_format(),
        })
        super().accept()
