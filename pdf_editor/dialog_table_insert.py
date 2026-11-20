from __future__ import annotations

from .common import *
from .ui.theme import apply_dialog_light_palette, is_dark_theme_active


class TableInsertDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, model: dict | None = None, title: str = "표 삽입 (실시간 미리보기)") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(920, 560)
        self.setMinimumSize(760, 480)
        apply_dialog_light_palette(self)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        self.cols_spin = QSpinBox(); self.cols_spin.setRange(1, 10); self.cols_spin.setValue(3)
        self.rows_spin = QSpinBox(); self.rows_spin.setRange(1, 20); self.rows_spin.setValue(2)
        self.width_spin = QDoubleSpinBox(); self.width_spin.setRange(60, 800); self.width_spin.setValue(180)
        self.height_spin = QDoubleSpinBox(); self.height_spin.setRange(30, 800); self.height_spin.setValue(70)
        self.top_spin = QDoubleSpinBox(); self.top_spin.setRange(0, 800); self.top_spin.setValue(36)
        self.right_spin = QDoubleSpinBox(); self.right_spin.setRange(0, 800); self.right_spin.setValue(36)
        self.font_spin = QDoubleSpinBox(); self.font_spin.setRange(5, 40); self.font_spin.setValue(9)
        self.font_combo = QFontComboBox(); self.font_combo.setCurrentFont(QFont("Malgun Gothic"))
        self.text_color = QColor(0, 0, 0)
        self.text_color_btn = QPushButton(); self.text_color_btn.clicked.connect(self.choose_text_color); self._refresh_text_color_button()
        self.line_width_spin = QDoubleSpinBox(); self.line_width_spin.setRange(0.1, 5.0); self.line_width_spin.setSingleStep(0.1); self.line_width_spin.setValue(0.7)
        self.v_lines_check = QCheckBox("세로 내부선 표시"); self.v_lines_check.setChecked(True)
        self.h_lines_check = QCheckBox("가로 내부선 표시"); self.h_lines_check.setChecked(True)
        if model:
            try:
                self.cols_spin.setValue(int(model.get("cols", 3)))
                self.rows_spin.setValue(int(model.get("rows", 2)))
                self.width_spin.setValue(float(model.get("width", 180)))
                self.height_spin.setValue(float(model.get("height", 70)))
                self.top_spin.setValue(float(model.get("top_margin", 36)))
                self.right_spin.setValue(float(model.get("right_margin", 36)))
                self.font_spin.setValue(float(model.get("font_size", 9)))
                self.font_combo.setCurrentFont(QFont(str(model.get("font_family") or "Malgun Gothic")))
                self.text_color = pdf_rgb_to_qcolor(model.get("text_color", (0, 0, 0)))
                self._refresh_text_color_button()
                self.line_width_spin.setValue(float(model.get("line_width", 0.7)))
                self.v_lines_check.setChecked(bool(model.get("show_vertical_lines", True)))
                self.h_lines_check.setChecked(bool(model.get("show_horizontal_lines", True)))
            except Exception as exc:
                logging.exception("table model load failed: %s", exc)

        form.addWidget(QLabel("열(가로) 수:"), 0, 0); form.addWidget(self.cols_spin, 0, 1)
        form.addWidget(QLabel("행(세로) 수:"), 0, 2); form.addWidget(self.rows_spin, 0, 3)
        form.addWidget(QLabel("표 너비(pt):"), 1, 0); form.addWidget(self.width_spin, 1, 1)
        form.addWidget(QLabel("표 높이(pt):"), 1, 2); form.addWidget(self.height_spin, 1, 3)
        form.addWidget(QLabel("위 여백(pt):"), 2, 0); form.addWidget(self.top_spin, 2, 1)
        form.addWidget(QLabel("우 여백(pt):"), 2, 2); form.addWidget(self.right_spin, 2, 3)
        form.addWidget(QLabel("글자 크기(pt):"), 3, 0); form.addWidget(self.font_spin, 3, 1)
        form.addWidget(QLabel("선 두께(pt):"), 3, 2); form.addWidget(self.line_width_spin, 3, 3)
        form.addWidget(QLabel("폰트:"), 4, 0); form.addWidget(self.font_combo, 4, 1)
        form.addWidget(QLabel("글자 색상:"), 4, 2); form.addWidget(self.text_color_btn, 4, 3)
        form.addWidget(self.v_lines_check, 5, 0, 1, 2)
        form.addWidget(self.h_lines_check, 5, 2, 1, 2)

        self.grid_table = QTableWidget(self.rows_spin.value(), self.cols_spin.value())
        self.grid_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.grid_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        if model and model.get("cell_texts"):
            for r, row in enumerate(model.get("cell_texts") or []):
                if r >= self.grid_table.rowCount():
                    break
                for c, value in enumerate(row):
                    if c >= self.grid_table.columnCount():
                        break
                    self.grid_table.setItem(r, c, QTableWidgetItem(str(value)))
        else:
            self.grid_table.setItem(0, 0, QTableWidgetItem("감독관"))
            self.grid_table.setItem(0, 1, QTableWidgetItem("검토"))
            self.grid_table.setItem(0, 2, QTableWidgetItem("확인"))

        left_layout.addLayout(form)
        table_input_guide = QLabel("각 칸에 들어갈 내용을 직접 입력하세요. 연속 공백과 줄바꿈도 그대로 삽입·미리보기됩니다.")
        table_input_guide.setProperty("dialogInfoBox", "1")
        table_input_guide.setWordWrap(True)
        left_layout.addWidget(table_input_guide)
        left_layout.addWidget(self.grid_table, 1)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setProperty("dialogPreviewBox", "1")
        self.preview_label.setMinimumSize(400, 400)
        preview_title = QLabel("실시간 미리보기 (비율 반영)")
        preview_title.setProperty("dialogSection", "1")
        right_layout.addWidget(preview_title)
        right_layout.addWidget(self.preview_label, 1)

        ok, cancel = QPushButton("수정 적용" if model else "이대로 표 삽입"), QPushButton("취소")
        ok.setMinimumHeight(38)
        ok.setProperty("dialogPrimary", "1")
        cancel.setMinimumHeight(38)
        ok.clicked.connect(self.accept); cancel.clicked.connect(self.reject)
        btn_layout = QHBoxLayout(); btn_layout.addStretch(1); btn_layout.addWidget(ok); btn_layout.addWidget(cancel)

        main_layout = QHBoxLayout()
        main_layout.addWidget(left_panel, 1)
        main_layout.addWidget(right_panel, 1)

        final_layout = QVBoxLayout(self)
        final_layout.setContentsMargins(14, 14, 14, 14)
        final_layout.setSpacing(10)
        final_layout.addLayout(main_layout, 1)
        final_layout.addLayout(btn_layout)

        self.cols_spin.valueChanged.connect(self.update_grid_size)
        self.rows_spin.valueChanged.connect(self.update_grid_size)
        self.width_spin.valueChanged.connect(self.draw_preview)
        self.height_spin.valueChanged.connect(self.draw_preview)
        self.font_spin.valueChanged.connect(self.draw_preview)
        self.font_combo.currentFontChanged.connect(self.draw_preview)
        self.line_width_spin.valueChanged.connect(self.draw_preview)
        self.v_lines_check.stateChanged.connect(self.draw_preview)
        self.h_lines_check.stateChanged.connect(self.draw_preview)
        self.grid_table.itemChanged.connect(self.draw_preview)

        self.draw_preview()
        apply_dialog_light_palette(self)

    def _refresh_text_color_button(self) -> None:
        self.text_color_btn.setText(self.text_color.name().upper())
        fg = "#FFFFFF" if self.text_color.lightness() < 128 else "#1B2631"
        self.text_color_btn.setStyleSheet(
            f"background-color: {self.text_color.name()}; color: {fg}; font-weight: 600; border-radius: 4px;"
        )

    def choose_text_color(self) -> None:
        color = QColorDialog.getColor(self.text_color, self, "표 글자 색상 선택")
        if color.isValid():
            self.text_color = color
            self._refresh_text_color_button()
            self.draw_preview()

    def update_grid_size(self):
        self.grid_table.blockSignals(True)
        self.grid_table.setColumnCount(self.cols_spin.value())
        self.grid_table.setRowCount(self.rows_spin.value())
        self.grid_table.blockSignals(False)
        self.draw_preview()

    def get_cell_texts(self):
        rows = self.rows_spin.value()
        cols = self.cols_spin.value()
        data = []
        for r in range(rows):
            row_data = []
            for c in range(cols):
                item = self.grid_table.item(r, c)
                row_data.append(item.text() if item else "")
            data.append(row_data)
        return data

    def draw_preview(self):
        w = int(self.width_spin.value() * 1.5)
        h = int(self.height_spin.value() * 1.5)
        cols = self.cols_spin.value()
        rows = self.rows_spin.value()
        font_size = int(self.font_spin.value() * 1.5)

        canvas_w = max(400, w + 40)
        canvas_h = max(400, h + 40)
        pixmap = QPixmap(canvas_w, canvas_h)
        outer_bg = QColor(24, 33, 43) if is_dark_theme_active() else QColor(244, 247, 250)
        pixmap.fill(outer_bg)

        painter = QPainter(pixmap)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

            start_x = (canvas_w - w) // 2
            start_y = (canvas_h - h) // 2
            col_w = w / cols
            row_h = h / rows

            # Keep the simulated PDF page area white so table colors accurately preview PDF print output.
            painter.fillRect(start_x - 8, start_y - 8, w + 16, h + 16, QColor(255, 255, 255))

            line_width = max(1, int(float(self.line_width_spin.value()) * 1.5))
            painter.setPen(QPen(QColor(0, 0, 0), line_width))
            painter.drawRect(start_x, start_y, w, h)

            painter.setPen(QPen(QColor(0, 0, 0), max(1, line_width)))
            if self.v_lines_check.isChecked():
                for c in range(1, cols):
                    x = int(start_x + c * col_w)
                    painter.drawLine(x, start_y, x, start_y + h)
            if self.h_lines_check.isChecked():
                for r in range(1, rows):
                    y = int(start_y + r * row_h)
                    painter.drawLine(start_x, y, start_x + w, y)

            painter.setFont(QFont(self.font_combo.currentFont().family(), font_size))
            painter.setPen(QPen(self.text_color, 1))
            cell_data = self.get_cell_texts()
            for r in range(rows):
                for c in range(cols):
                    text = cell_data[r][c]
                    if text:
                        rect = (start_x + int(c * col_w), start_y + int(r * row_h), int(col_w), int(row_h))
                        painter.drawText(rect[0], rect[1], rect[2], rect[3], Qt.AlignmentFlag.AlignCenter, text)
        finally:
            if painter.isActive():
                painter.end()
        self.preview_label.setPixmap(pixmap)

    def values(self):
        return {
            "cols": self.cols_spin.value(), "rows": self.rows_spin.value(),
            "cell_texts": self.get_cell_texts(),
            "width": self.width_spin.value(), "height": self.height_spin.value(),
            "top_margin": self.top_spin.value(), "right_margin": self.right_spin.value(),
            "font_size": self.font_spin.value(),
            "font_family": self.font_combo.currentFont().family(),
            "text_color": qcolor_to_pdf_rgb(self.text_color),
            "line_width": self.line_width_spin.value(),
            "show_vertical_lines": self.v_lines_check.isChecked(),
            "show_horizontal_lines": self.h_lines_check.isChecked(),
        }


__all__ = ["TableInsertDialog"]
