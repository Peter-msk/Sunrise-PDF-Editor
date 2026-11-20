from __future__ import annotations

from ..common import *
from ..secure_io import close_document_source, open_secure_pdf
from ..ui.theme import apply_dialog_light_palette


class BlankPageInsertDialog(QDialog):
    def __init__(self, page_count: int, current_page: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("빈 페이지 삽입")
        self.setMinimumWidth(440)
        apply_dialog_light_palette(self)
        self.location_combo = QComboBox()
        self.location_combo.addItem("PDF 맨 앞", "start")
        self.location_combo.addItem("현재/선택 페이지 앞", "before")
        self.location_combo.addItem("현재/선택 페이지 뒤", "after")
        self.location_combo.addItem("PDF 맨 끝", "end")
        self.location_combo.setCurrentIndex(2)
        self.size_combo = QComboBox()
        self.size_combo.addItem("A4 세로", "a4p")
        self.size_combo.addItem("A4 가로", "a4l")
        self.size_combo.addItem("A3 세로", "a3p")
        self.size_combo.addItem("A3 가로", "a3l")
        self.size_combo.addItem("현재 페이지 크기", "current")
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 100)
        self.count_spin.setValue(1)
        target_lbl = QLabel(f"대상 문서: {page_count}쪽 / 현재 {current_page + 1}쪽")
        target_lbl.setProperty("dialogTitle", "1")
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(target_lbl, 0, 0, 1, 2)
        form.addWidget(QLabel("위치:"), 1, 0)
        form.addWidget(self.location_combo, 1, 1)
        form.addWidget(QLabel("크기:"), 2, 0)
        form.addWidget(self.size_combo, 2, 1)
        form.addWidget(QLabel("장수:"), 3, 0)
        form.addWidget(self.count_spin, 3, 1)
        ok_btn = QPushButton("삽입")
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
        layout.addLayout(bottom)
        apply_dialog_light_palette(self)

    def location(self) -> str:
        return str(self.location_combo.currentData() or "after")

    def size_mode(self) -> str:
        return str(self.size_combo.currentData() or "a4p")

    def count(self) -> int:
        return int(self.count_spin.value())


class PageRangeInsertDialog(QDialog):
    def __init__(self, target_page_count: int, current_page: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("다른 PDF 페이지 삽입")
        self.resize(620, 280)
        apply_dialog_light_palette(self)
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("삽입할 원본 PDF 파일")
        source_btn = QPushButton("PDF 선택")
        source_btn.clicked.connect(self.choose_source)

        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("예: 1-3, 5, 8-10")
        self.range_edit.setText("1")
        self.location_combo = QComboBox()
        self.location_combo.addItem("PDF 맨 앞", "start")
        self.location_combo.addItem("현재/선택 페이지 앞", "before")
        self.location_combo.addItem("현재/선택 페이지 뒤", "after")
        self.location_combo.addItem("PDF 맨 끝", "end")
        self.location_combo.setCurrentIndex(2)

        target_lbl = QLabel(f"대상 문서: {target_page_count}쪽 / 현재 {current_page + 1}쪽")
        target_lbl.setProperty("dialogTitle", "1")
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(target_lbl, 0, 0, 1, 3)
        form.addWidget(QLabel("원본 PDF:"), 1, 0)
        form.addWidget(self.source_edit, 1, 1)
        form.addWidget(source_btn, 1, 2)
        form.addWidget(QLabel("원본 범위:"), 2, 0)
        form.addWidget(self.range_edit, 2, 1, 1, 2)
        form.addWidget(QLabel("삽입 위치:"), 3, 0)
        form.addWidget(self.location_combo, 3, 1, 1, 2)

        info = QLabel("범위는 원본 PDF 기준입니다. 예: 1-5, 8, 10-12")
        info.setProperty("dialogInfoBox", "1")
        ok_btn = QPushButton("삽입")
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

    def choose_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "삽입할 PDF 선택", "", "PDF 파일 (*.pdf)")
        if path:
            self.source_edit.setText(path)
            try:
                with fitz.open(path) as src:
                    self.range_edit.setText(f"1-{src.page_count}")
            except Exception as first_exc:
                try:
                    res = open_secure_pdf(path, normal_error=first_exc)
                    try:
                        self.range_edit.setText(f"1-{res.document.page_count}")
                    finally:
                        try:
                            res.document.close()
                        except Exception:
                            pass
                        close_document_source(res.source)
                except Exception:
                    pass

    def source_path(self) -> str:
        return self.source_edit.text().strip()

    def page_range(self) -> str:
        return self.range_edit.text().strip()

    def location(self) -> str:
        return str(self.location_combo.currentData() or "after")

    def accept(self) -> None:
        if not self.source_path():
            QMessageBox.warning(self, "다른 PDF 페이지 삽입", "원본 PDF 파일을 선택하세요.")
            return
        if not self.page_range():
            QMessageBox.warning(self, "다른 PDF 페이지 삽입", "삽입할 원본 페이지 범위를 입력하세요.")
            return
        super().accept()
