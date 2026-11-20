from __future__ import annotations

from ..common import *


class ImageToPdfDialog(QDialog):
    """Create a new PDF from one or more image files."""

    IMAGE_EXTENSIONS = ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.tif", "*.tiff", "*.webp")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = getattr(parent, "settings", None) if parent is not None else None
        from ..ui.theme import apply_dialog_light_palette
        self.setWindowTitle("이미지로 PDF 만들기")
        self.resize(720, 520)
        self.setMinimumSize(600, 420)
        apply_dialog_light_palette(self)

        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.file_list.setDefaultDropAction(Qt.DropAction.MoveAction)

        add_files_btn = QPushButton("이미지 추가")
        add_folder_btn = QPushButton("폴더 추가")
        remove_btn = QPushButton("선택 제거")
        up_btn = QPushButton("위로")
        down_btn = QPushButton("아래로")
        clear_btn = QPushButton("전체 비우기")
        add_files_btn.clicked.connect(self.add_files)
        add_folder_btn.clicked.connect(self.add_folder)
        remove_btn.clicked.connect(self.remove_selected)
        up_btn.clicked.connect(self.move_up)
        down_btn.clicked.connect(self.move_down)
        clear_btn.clicked.connect(self.file_list.clear)

        button_col = QVBoxLayout()
        for btn in [add_files_btn, add_folder_btn, remove_btn, up_btn, down_btn, clear_btn]:
            button_col.addWidget(btn)
        button_col.addStretch(1)

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("생성할 PDF 저장 경로")
        out_btn = QPushButton("저장 위치")
        out_btn.clicked.connect(self.choose_output)

        self.paper_combo = QComboBox()
        self.paper_combo.addItem("A4 세로", "a4p")
        self.paper_combo.addItem("A4 가로", "a4l")
        self.paper_combo.addItem("A3 세로", "a3p")
        self.paper_combo.addItem("A3 가로", "a3l")
        self.paper_combo.addItem("원본 이미지 크기", "image")

        self.fit_combo = QComboBox()
        self.fit_combo.addItem("비율 유지 - 페이지 안에 맞춤", "contain")
        self.fit_combo.addItem("비율 유지 - 페이지 채움", "cover")
        self.fit_combo.addItem("페이지 전체에 늘림", "stretch")

        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(0, 100)
        self.margin_spin.setValue(10)
        self.margin_spin.setSuffix(" mm")

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 600)
        self.dpi_spin.setValue(200)
        self.dpi_spin.setSingleStep(10)
        self.dpi_spin.setToolTip("원본 이미지 크기 선택 시 픽셀을 PDF 포인트로 환산하는 기준 DPI입니다.")

        form = QGridLayout()
        form.addWidget(QLabel("저장 파일:"), 0, 0)
        form.addWidget(self.output_edit, 0, 1)
        form.addWidget(out_btn, 0, 2)
        form.addWidget(QLabel("용지:"), 1, 0)
        form.addWidget(self.paper_combo, 1, 1, 1, 2)
        form.addWidget(QLabel("배치:"), 2, 0)
        form.addWidget(self.fit_combo, 2, 1, 1, 2)
        form.addWidget(QLabel("여백:"), 3, 0)
        form.addWidget(self.margin_spin, 3, 1)
        form.addWidget(QLabel("원본크기 DPI:"), 4, 0)
        form.addWidget(self.dpi_spin, 4, 1)
        self.open_after_check = QCheckBox("생성 후 PDF 열기")
        self.open_after_check.setChecked(True)
        self.open_after_check.setToolTip("생성 완료 후 Sunrise PDF Editor에 새 PDF를 바로 엽니다.")
        form.addWidget(self.open_after_check, 5, 1, 1, 2)

        try:
            paper = str(self.settings.value("image_to_pdf/paper_mode", "a4p", str) or "a4p")
            fit_mode = str(self.settings.value("image_to_pdf/fit_mode", "contain", str) or "contain")
            paper_index = self.paper_combo.findData(paper)
            fit_index = self.fit_combo.findData(fit_mode)
            if paper_index >= 0:
                self.paper_combo.setCurrentIndex(paper_index)
            if fit_index >= 0:
                self.fit_combo.setCurrentIndex(fit_index)
            self.margin_spin.setValue(max(0, min(int(self.settings.value("image_to_pdf/margin_mm", 10, int)), 100)))
            self.dpi_spin.setValue(max(72, min(int(self.settings.value("image_to_pdf/dpi", 200, int)), 600)))
            self.open_after_check.setChecked(bool(self.settings.value("image_to_pdf/open_after", True, bool)))
            last_output = str(self.settings.value("image_to_pdf/last_output_dir", "", str) or "")
            if last_output:
                self.output_edit.setText(str(Path(last_output) / "images_to_pdf.pdf"))
        except Exception:
            pass

        ok_btn = QPushButton("PDF 생성")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)

        top = QHBoxLayout()
        top.addWidget(self.file_list, 1)
        top.addLayout(button_col)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("PDF로 묶을 이미지를 추가한 뒤 순서를 조정하세요."))
        layout.addLayout(top, 1)
        layout.addLayout(form)
        layout.addLayout(bottom)

    def _image_filter(self) -> str:
        return "이미지 파일 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)"

    def _add_path(self, path: str | Path) -> None:
        p = Path(path)
        if not p.exists() or p.suffix.lower() not in {'.png','.jpg','.jpeg','.bmp','.tif','.tiff','.webp'}:
            return
        existing = {self.file_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.file_list.count())}
        if str(p) in existing:
            return
        item = QListWidgetItem(p.name)
        item.setToolTip(str(p))
        item.setData(Qt.ItemDataRole.UserRole, str(p))
        self.file_list.addItem(item)

    def add_files(self) -> None:
        start_dir = str(self.settings.value("image_to_pdf/last_input_dir", "", str) or "") if self.settings is not None else ""
        files, _ = QFileDialog.getOpenFileNames(self, "이미지 추가", start_dir, self._image_filter())
        for f in files:
            self._add_path(f)
        if files and self.settings is not None:
            values = {"image_to_pdf/last_input_dir": str(Path(files[-1]).parent)}
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(values)
            else:
                self.settings.setValue("image_to_pdf/last_input_dir", values["image_to_pdf/last_input_dir"])

    def add_folder(self) -> None:
        start_dir = str(self.settings.value("image_to_pdf/last_input_dir", "", str) or "") if self.settings is not None else ""
        folder = QFileDialog.getExistingDirectory(self, "이미지 폴더 선택", start_dir)
        if not folder:
            return
        if self.settings is not None:
            if hasattr(self.settings, "setValues"):
                self.settings.setValues({"image_to_pdf/last_input_dir": str(folder)})
            else:
                self.settings.setValue("image_to_pdf/last_input_dir", str(folder))
        paths = []
        for ext in ['*.png','*.jpg','*.jpeg','*.bmp','*.tif','*.tiff','*.webp']:
            paths.extend(Path(folder).glob(ext))
            paths.extend(Path(folder).glob(ext.upper()))
        for p in sorted(set(paths), key=lambda x: x.name.lower()):
            self._add_path(p)

    def remove_selected(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def move_up(self) -> None:
        rows = sorted({self.file_list.row(i) for i in self.file_list.selectedItems()})
        for row in rows:
            if row <= 0:
                continue
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row - 1, item)
            item.setSelected(True)

    def move_down(self) -> None:
        rows = sorted({self.file_list.row(i) for i in self.file_list.selectedItems()}, reverse=True)
        for row in rows:
            if row < 0 or row >= self.file_list.count() - 1:
                continue
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row + 1, item)
            item.setSelected(True)

    def choose_output(self) -> None:
        last_dir = str(self.settings.value("image_to_pdf/last_output_dir", "", str) or "") if self.settings is not None else ""
        default_path = str(Path(last_dir) / "images_to_pdf.pdf") if last_dir else "images_to_pdf.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "PDF 저장", default_path, "PDF 파일 (*.pdf)")
        if path:
            if not path.lower().endswith('.pdf'):
                path += '.pdf'
            self.output_edit.setText(path)
            if self.settings is not None:
                if hasattr(self.settings, "setValues"):
                    self.settings.setValues({"image_to_pdf/last_output_dir": str(Path(path).parent)})
                else:
                    self.settings.setValue("image_to_pdf/last_output_dir", str(Path(path).parent))

    def image_paths(self) -> list[str]:
        return [self.file_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.file_list.count())]

    def output_path(self) -> str:
        return self.output_edit.text().strip()

    def paper_mode(self) -> str:
        return str(self.paper_combo.currentData() or 'a4p')

    def fit_mode(self) -> str:
        return str(self.fit_combo.currentData() or 'contain')

    def margin_mm(self) -> int:
        return int(self.margin_spin.value())

    def dpi(self) -> int:
        return int(self.dpi_spin.value())

    def open_after_create(self) -> bool:
        return bool(self.open_after_check.isChecked())

    def accept(self) -> None:
        if not self.image_paths():
            QMessageBox.warning(self, "이미지로 PDF 만들기", "이미지를 1개 이상 추가하세요.")
            return
        if not self.output_path():
            QMessageBox.warning(self, "이미지로 PDF 만들기", "저장 파일 경로를 지정하세요.")
            return
        out = self.output_path()
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
            self.output_edit.setText(out)
        if self.settings is not None:
            values = {
                "image_to_pdf/last_output_dir": str(Path(out).parent),
                "image_to_pdf/paper_mode": self.paper_mode(),
                "image_to_pdf/fit_mode": self.fit_mode(),
                "image_to_pdf/margin_mm": self.margin_mm(),
                "image_to_pdf/dpi": self.dpi(),
                "image_to_pdf/open_after": self.open_after_create(),
            }
            if hasattr(self.settings, "setValues"):
                self.settings.setValues(values)
            else:
                for key, value in values.items():
                    self.settings.setValue(key, value)
        super().accept()
