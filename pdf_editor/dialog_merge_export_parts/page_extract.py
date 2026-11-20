from __future__ import annotations

from .shared import *
from .shared import _parent_settings, _settings_values

class PageExtractDialog(QDialog):
    def __init__(self, page_count: int, default_range: str, default_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = _parent_settings(parent)
        from ..ui.theme import apply_dialog_light_palette
        self.setWindowTitle("페이지 추출")
        self.resize(600, 310)
        self.setMinimumSize(530, 270)
        apply_dialog_light_palette(self)
        self.page_count = page_count

        self.range_edit = QLineEdit(default_range)
        self.range_edit.setPlaceholderText("예: 1,3,5-7 / 비우면 전체")

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("추출 PDF 저장 경로")
        try:
            last_dir = str(self.settings.value("export/pdf_extract/last_dir", "", str) or "") if self.settings is not None else ""
            if last_dir:
                self.output_edit.setText(str(Path(last_dir) / default_name))
        except Exception:
            pass
        out_btn = QPushButton("저장 위치")
        out_btn.clicked.connect(lambda: self.choose_output(default_name))

        form = QGridLayout()
        form.addWidget(QLabel("페이지:"), 0, 0)
        form.addWidget(self.range_edit, 0, 1, 1, 2)
        form.addWidget(QLabel(f"전체 {page_count}쪽, 예: 1,3,5-7"), 1, 1, 1, 2)
        form.addWidget(QLabel("저장 파일:"), 2, 0)
        form.addWidget(self.output_edit, 2, 1)
        form.addWidget(out_btn, 2, 2)

        ok_btn = QPushButton("추출 저장")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        guide = QLabel("추출할 페이지를 지정하면 원본을 유지한 채 새 PDF로 저장합니다. 예: 1,3,5-7")
        guide.setProperty("dialogInfoBox", "1")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addLayout(bottom)

    def choose_output(self, default_name: str) -> None:
        current = self.output_edit.text().strip()
        path, _ = QFileDialog.getSaveFileName(self, "추출 PDF 저장", current or default_name, "PDF 파일 (*.pdf)")
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self.output_edit.setText(path)

    def page_range(self) -> str:
        return self.range_edit.text().strip()

    def output_path(self) -> str:
        return self.output_edit.text().strip()

    def accept(self) -> None:
        if not self.output_path():
            QMessageBox.warning(self, "페이지 추출", "저장 파일 경로를 지정하세요.")
            return
        try:
            parse_page_ranges(self.page_range(), self.page_count)
        except Exception as exc:
            QMessageBox.warning(self, "페이지 범위 오류", str(exc))
            return
        _settings_values(self.settings, {"export/pdf_extract/last_dir": str(Path(self.output_path()).parent)})
        super().accept()
