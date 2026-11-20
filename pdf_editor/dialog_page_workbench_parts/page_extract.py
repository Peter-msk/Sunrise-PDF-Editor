from __future__ import annotations

from ..common import *


class OddEvenExtractDialog(QDialog):
    def __init__(self, page_count: int, default_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from ..ui.theme import apply_dialog_light_palette
        self.setWindowTitle("홀수/짝수 페이지 추출")
        self.resize(570, 305)
        self.setMinimumSize(500, 270)
        apply_dialog_light_palette(self)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("홀수 페이지만", "odd")
        self.mode_combo.addItem("짝수 페이지만", "even")
        self.output_edit = QLineEdit()
        out_btn = QPushButton("저장 위치")
        out_btn.clicked.connect(lambda: self.choose_output(default_name))
        form = QGridLayout()
        form.addWidget(QLabel(f"전체 {page_count}쪽"), 0, 0, 1, 3)
        form.addWidget(QLabel("추출:"), 1, 0)
        form.addWidget(self.mode_combo, 1, 1, 1, 2)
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
        guide = QLabel("홀수 또는 짝수 페이지만 별도 PDF로 저장합니다. 원본 문서는 변경되지 않습니다.")
        guide.setProperty("dialogInfoBox", "1")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addLayout(bottom)

    def choose_output(self, default_name: str) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "홀수/짝수 추출 PDF 저장", default_name, "PDF 파일 (*.pdf)")
        if path:
            if not path.lower().endswith('.pdf'):
                path += '.pdf'
            self.output_edit.setText(path)

    def mode(self) -> str:
        return str(self.mode_combo.currentData() or 'odd')

    def output_path(self) -> str:
        return self.output_edit.text().strip()

    def accept(self) -> None:
        if not self.output_path():
            QMessageBox.warning(self, "홀수/짝수 페이지 추출", "저장 파일 경로를 지정하세요.")
            return
        super().accept()
