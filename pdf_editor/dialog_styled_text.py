from __future__ import annotations

from .common import *
from .ui.theme import apply_dialog_light_palette, is_dark_theme_active


class StyledTextPreviewWidget(QWidget):
    """Page-like live preview preserving literal whitespace and rotation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._font_family = "Malgun Gothic"
        self._font_size = 12.0
        self._color = QColor(0, 0, 0)
        self._opacity = 1.0
        self._alignment = 0
        self._rotation = 0
        self.setMinimumSize(380, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_preview(
        self, *, text: str, font_family: str, font_size: float,
        color: QColor, opacity: float, alignment: int, rotation: int = 0,
    ) -> None:
        self._text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        self._font_family = str(font_family or "Malgun Gothic")
        self._font_size = float(font_size)
        self._color = QColor(color)
        self._opacity = max(0.0, min(1.0, float(opacity)))
        self._alignment = int(alignment)
        self._rotation = int(rotation or 0) % 360
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            outer_bg = QColor(24, 33, 43) if is_dark_theme_active() else QColor(245, 247, 250)
            border_col = QColor(65, 86, 107) if is_dark_theme_active() else QColor(176, 184, 194)
            painter.fillRect(self.rect(), outer_bg)

            page_rect = self.rect().adjusted(18, 18, -18, -18)
            painter.fillRect(page_rect, QColor(255, 255, 255))
            painter.setPen(QPen(border_col, 1))
            painter.drawRect(page_rect)

            text_rect = page_rect.adjusted(22, 22, -22, -22)
            preview_font = QFont(self._font_family)
            preview_font.setPointSizeF(max(7.0, min(58.0, self._font_size * 1.35)))
            painter.setFont(preview_font)

            draw_color = QColor(self._color)
            draw_color.setAlphaF(self._opacity)
            painter.setPen(QPen(draw_color, 1))

            horizontal = (
                Qt.AlignmentFlag.AlignCenter
                if self._alignment == 1
                else Qt.AlignmentFlag.AlignRight
                if self._alignment == 2
                else Qt.AlignmentFlag.AlignLeft
            )
            flags = horizontal | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
            preview_text = self._text if self._text else "입력한 문구가 여기에 그대로 표시됩니다."
            if not self._text:
                placeholder = QColor(145, 151, 160)
                placeholder.setAlphaF(0.85)
                painter.setPen(QPen(placeholder, 1))

            if self._rotation:
                center = text_rect.center()
                painter.save()
                painter.translate(center)
                painter.rotate(self._rotation)
                rotated_rect = QRectF(-text_rect.width() / 2, -text_rect.height() / 2, text_rect.width(), text_rect.height())
                painter.drawText(rotated_rect, int(flags), preview_text)
                painter.restore()
            else:
                painter.drawText(text_rect, int(flags), preview_text)
        finally:
            if painter.isActive():
                painter.end()


class StyledTextDialog(QDialog):
    """Literal-text editor shared by insert and existing-item edit workflows."""

    def __init__(
        self,
        title: str,
        label: str,
        default_text: str = "",
        default_size: float = 12.0,
        default_color: QColor | None = None,
        default_font: str = "Malgun Gothic",
        multiline: bool = True,
        include_opacity: bool = False,
        default_opacity: float = 1.0,
        preview_alignment: int = 0,
        preview_hint: str = "입력한 공백과 줄바꿈을 그대로 반영합니다.",
        include_watermark_options: bool = False,
        default_position: str = "중앙",
        default_rotation: int = 0,
        confirm_text: str = "미리보기대로 삽입",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{title} (실시간 미리보기)")
        self.resize(980, 570 if multiline else 500)
        self.setMinimumSize(800, 470 if multiline else 420)
        apply_dialog_light_palette(self)
        self._color = default_color or QColor(0, 0, 0)
        self.include_opacity = include_opacity
        self.preview_alignment = int(preview_alignment)
        self.include_watermark_options = bool(include_watermark_options)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlainText(str(default_text or ""))
        self.text_edit.setMinimumHeight(150 if multiline else 90)
        self.text_edit.setPlaceholderText("삽입할 문구를 입력하세요. Space Bar 공백과 Enter 줄바꿈이 그대로 보존됩니다.")
        self.text_edit.setTabChangesFocus(False)

        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(default_font))
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(5, 120)
        self.size_spin.setDecimals(1)
        self.size_spin.setSingleStep(1)
        self.size_spin.setValue(default_size)
        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(self.choose_color)
        self._refresh_color_button()

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        lbl = QLabel(label)
        lbl.setProperty("dialogSection", "1")
        form.addWidget(lbl, 0, 0, 1, 2)
        form.addWidget(self.text_edit, 1, 0, 1, 2)
        form.addWidget(QLabel("폰트:"), 2, 0)
        form.addWidget(self.font_combo, 2, 1)
        form.addWidget(QLabel("글자 크기(pt):"), 3, 0)
        form.addWidget(self.size_spin, 3, 1)
        form.addWidget(QLabel("글자 색상:"), 4, 0)
        form.addWidget(self.color_btn, 4, 1)

        row = 5
        if include_opacity:
            self.opacity_spin = QDoubleSpinBox()
            self.opacity_spin.setRange(0.05, 1.0)
            self.opacity_spin.setDecimals(2)
            self.opacity_spin.setSingleStep(0.05)
            self.opacity_spin.setValue(default_opacity)
            form.addWidget(QLabel("투명도:"), row, 0)
            form.addWidget(self.opacity_spin, row, 1)
            row += 1
        else:
            self.opacity_spin = None

        if self.include_watermark_options:
            self.position_combo = QComboBox()
            self.position_combo.addItems(["중앙", "상단", "하단"])
            self.position_combo.setCurrentText(default_position if default_position in {"중앙", "상단", "하단"} else "중앙")
            self.rotation_combo = QComboBox()
            self.rotation_combo.addItems(["0", "90", "180", "270"])
            self.rotation_combo.setCurrentText(str(int(default_rotation or 0) % 360))
            form.addWidget(QLabel("위치:"), row, 0)
            form.addWidget(self.position_combo, row, 1)
            row += 1
            form.addWidget(QLabel("회전:"), row, 0)
            form.addWidget(self.rotation_combo, row, 1)
        else:
            self.position_combo = None
            self.rotation_combo = None

        input_guide = QLabel(
            "입력 문자열을 자동으로 띄어 쓰거나 압축하지 않습니다. "
            "예: '(인)'은 '(인)'으로, '( 인)'은 '( 인)'으로 반영됩니다."
        )
        input_guide.setWordWrap(True)
        input_guide.setProperty("dialogInfoBox", "1")

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.addLayout(form)
        left_layout.addWidget(input_guide)
        left_layout.addStretch(1)

        self.preview_widget = StyledTextPreviewWidget()
        preview_title = QLabel("실시간 결과 미리보기")
        preview_title.setProperty("dialogSection", "1")
        preview_guide = QLabel(preview_hint)
        preview_guide.setWordWrap(True)
        preview_guide.setProperty("dialogHint", "1")

        self.whitespace_preview = QLabel()
        self.whitespace_preview.setTextFormat(Qt.TextFormat.PlainText)
        whitespace_font = QFont("Consolas")
        whitespace_font.setPointSize(10)
        self.whitespace_preview.setFont(whitespace_font)
        self.whitespace_preview.setWordWrap(True)
        self.whitespace_preview.setProperty("dialogWhitespaceBox", "1")

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.addWidget(preview_title)
        right_layout.addWidget(preview_guide)
        right_layout.addWidget(self.preview_widget, 1)
        right_layout.addWidget(QLabel("공백 확인 · = Space, ↵ = 줄바꿈"))
        right_layout.addWidget(self.whitespace_preview)

        panels = QHBoxLayout()
        panels.addWidget(left_panel, 1)
        panels.addWidget(right_panel, 1)

        ok_btn = QPushButton(confirm_text)
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.setMinimumHeight(38)
        cancel_btn.setMinimumHeight(38)
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addLayout(panels, 1)
        layout.addLayout(bottom)

        self.text_edit.textChanged.connect(self._update_preview)
        self.font_combo.currentFontChanged.connect(self._update_preview)
        self.size_spin.valueChanged.connect(self._update_preview)
        if self.opacity_spin is not None:
            self.opacity_spin.valueChanged.connect(self._update_preview)
        if self.position_combo is not None:
            self.position_combo.currentTextChanged.connect(self._update_preview)
        if self.rotation_combo is not None:
            self.rotation_combo.currentTextChanged.connect(self._update_preview)
        self._update_preview()
        apply_dialog_light_palette(self)

    def _refresh_color_button(self) -> None:
        self.color_btn.setText(self._color.name().upper())
        fg = "#FFFFFF" if self._color.lightness() < 128 else "#1B2631"
        self.color_btn.setStyleSheet(
            f"background-color: {self._color.name()}; color: {fg}; font-weight: 600; border-radius: 4px;"
        )

    def _literal_text(self) -> str:
        return self.text_edit.toPlainText().replace("\r\n", "\n").replace("\r", "\n")

    def _update_preview(self, *args) -> None:
        text = self._literal_text()
        opacity = float(self.opacity_spin.value()) if self.opacity_spin is not None else 1.0
        rotation = int(self.rotation_combo.currentText()) if self.rotation_combo is not None else 0
        self.preview_widget.set_preview(
            text=text,
            font_family=self.font_combo.currentFont().family(),
            font_size=float(self.size_spin.value()),
            color=self._color,
            opacity=opacity,
            alignment=self.preview_alignment,
            rotation=rotation,
        )
        visible = text.replace(" ", "·").replace("\t", "→   ").replace("\n", "↵\n")
        if not visible:
            visible = "(입력 없음)"
        if len(visible) > 280:
            visible = visible[:280] + "…"
        self.whitespace_preview.setText(visible)

    def choose_color(self) -> None:
        color = QColorDialog.getColor(self._color, self, "글자 색상 선택")
        if color.isValid():
            self._color = color
            self._refresh_color_button()
            self._update_preview()

    def values(self) -> dict:
        return {
            "text": self._literal_text(),
            "font_family": self.font_combo.currentFont().family(),
            "font_size": float(self.size_spin.value()),
            "text_color": qcolor_to_pdf_rgb(self._color),
            "opacity": float(self.opacity_spin.value()) if self.opacity_spin is not None else 1.0,
            "position": self.position_combo.currentText() if self.position_combo is not None else None,
            "rotation": int(self.rotation_combo.currentText()) if self.rotation_combo is not None else 0,
        }


__all__ = ["StyledTextPreviewWidget", "StyledTextDialog"]
