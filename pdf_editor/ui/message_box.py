"""Sunrise-styled modal messages with QMessageBox-compatible call semantics.

This module changes presentation only. Native QMessageBox remains the contract
owner for StandardButton, ButtonRole, default/escape buttons and clickedButton.
The modal is a deliberately built QDialog rather than a private Qt layout hack.
Do not alter Control/update acceptance semantics here.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox as _QtMessageBox,
    QFrame, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)


_BUTTON_LABELS = {
    _QtMessageBox.StandardButton.Ok: "확인",
    _QtMessageBox.StandardButton.Cancel: "취소",
    _QtMessageBox.StandardButton.Yes: "예",
    _QtMessageBox.StandardButton.No: "아니요",
    _QtMessageBox.StandardButton.Save: "저장",
    _QtMessageBox.StandardButton.Discard: "저장하지 않음",
    _QtMessageBox.StandardButton.Close: "닫기",
    _QtMessageBox.StandardButton.Apply: "적용",
    _QtMessageBox.StandardButton.Retry: "다시 시도",
    _QtMessageBox.StandardButton.Abort: "중단",
    _QtMessageBox.StandardButton.Ignore: "무시",
    _QtMessageBox.StandardButton.Open: "열기",
    _QtMessageBox.StandardButton.Reset: "초기화",
    _QtMessageBox.StandardButton.RestoreDefaults: "기본값 복원",
    _QtMessageBox.StandardButton.Help: "도움말",
}


class SunriseMessageBox(_QtMessageBox):
    """Keep QMessageBox's public API; render a branded and accessible QDialog.

    Static question/information/warning/critical calls and instance-based
    addButton/exec/clickedButton usage are both supported. Escape/close always
    prefers the configured escape button, then a No/Cancel/Reject role.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._sunrise_clicked_button = None
        self._sunrise_modal = None

    def clickedButton(self):  # noqa: N802 - Qt API compatibility
        return self._sunrise_clicked_button or super().clickedButton()

    @staticmethod
    def _display_text(text: str, parent: QWidget) -> QWidget:
        """Preserve long Korean names, paths and multiline diagnostics without clipping."""
        editor = QPlainTextEdit(parent)
        editor.setObjectName("sunriseMessageText")
        editor.setReadOnly(True)
        editor.setPlainText(str(text or ""))
        editor.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        editor.setFrameShape(QFrame.Shape.NoFrame)
        editor.setTabChangesFocus(True)
        length = len(str(text or ""))
        line_count = str(text or "").count("\n") + 1
        editor.setFixedHeight(min(210, max(54, 27 * min(line_count, 6) + (32 if length > 85 else 10))))
        return editor

    def _escape_candidate(self):
        explicit = self.escapeButton()
        if explicit is not None:
            return explicit
        for role in (
            self.ButtonRole.RejectRole, self.ButtonRole.NoRole,
        ):
            for native_button in self.buttons():
                if self.buttonRole(native_button) == role:
                    return native_button
        for standard in (self.StandardButton.Cancel, self.StandardButton.No,
                         self.StandardButton.Close, self.StandardButton.Abort):
            button = self.button(standard)
            if button is not None:
                return button
        return None

    def exec(self) -> int:  # noqa: A003 - Qt API compatibility
        try:
            return self._exec_styled()
        except Exception:
            # Never suppress a security/update/confirmation dialog on a Qt
            # platform with unusual layout/font behavior. Native Qt is the
            # functional fallback, not an implicit success response.
            logging.exception("Sunrise custom message presentation failed; native dialog fallback")
            self._sunrise_clicked_button = None
            return int(super().exec())

    def _exec_styled(self) -> int:
        self._sunrise_clicked_button = None
        if not self.buttons():
            self.setStandardButtons(self.StandardButton.Ok)

        modal = QDialog(self.parentWidget())
        modal.setWindowTitle(self.windowTitle() or "Sunrise PDF Editor")
        modal.setObjectName("sunriseMessageDialog")
        modal.setModal(True)
        modal.resize(550, 250)
        modal.setMinimumWidth(450)
        if not self.windowIcon().isNull():
            modal.setWindowIcon(self.windowIcon())
        self._sunrise_modal = modal

        outer = QVBoxLayout(modal)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(11)
        severity_text = {
            self.Icon.Critical: ("오류", "critical"),
            self.Icon.Warning: ("주의", "warning"),
            self.Icon.Question: ("확인 필요", "question"),
            self.Icon.Information: ("안내", "information"),
        }
        caption, severity = severity_text.get(self.icon(), ("안내", "information"))
        modal.setProperty("sunriseSeverity", severity)

        caption_label = QLabel(caption, modal)
        caption_label.setObjectName("sunriseMessageSeverity")
        outer.addWidget(caption_label)

        scroll = QScrollArea(modal)
        scroll.setObjectName("sunriseMessageScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(75)
        scroll.setMaximumHeight(330)
        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(9)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        text = str(self.text() or "")
        if text:
            text_widget = self._display_text(text, modal)
            text_widget.setProperty("sunriseMessageRole", "main")
            content_layout.addWidget(text_widget)
        if self.informativeText():
            info = self._display_text(self.informativeText(), modal)
            info.setProperty("sunriseMessageRole", "information")
            content_layout.addWidget(info)
        if self.detailedText():
            details = self._display_text(self.detailedText(), modal)
            details.setObjectName("sunriseMessageDetails")
            details.hide()
            toggle = QPushButton("자세히 보기", modal)
            toggle.setObjectName("sunriseMessageDetailsToggle")

            def toggle_details() -> None:
                show = not details.isVisible()
                details.setVisible(show)
                toggle.setText("자세히 닫기" if show else "자세히 보기")
                modal.adjustSize()

            toggle.clicked.connect(toggle_details)
            content_layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
            content_layout.addWidget(details)

        if self.checkBox() is not None:
            # The original checkbox is owned by QMessageBox; transfer only a
            # temporary visual proxy and copy its value back when the dialog ends.
            from PySide6.QtWidgets import QCheckBox
            check = QCheckBox(self.checkBox().text(), modal)
            check.setChecked(self.checkBox().isChecked())
            content_layout.addWidget(check)
        else:
            check = None

        content_layout.addStretch(1)

        native_buttons = list(self.buttons())
        escape = self._escape_candidate()
        default = self.defaultButton()
        # Cancel/No/Reject are placed before primary actions; original Qt
        # button objects are retained for exact clickedButton identity.
        def action_order(native):
            role = self.buttonRole(native)
            if role in (self.ButtonRole.RejectRole, self.ButtonRole.NoRole):
                return 0
            if role == self.ButtonRole.DestructiveRole:
                return 2
            return 1

        native_buttons.sort(key=action_order)
        footer = QHBoxLayout()
        footer.addStretch(1)
        for native_button in native_buttons:
            standard = self.standardButton(native_button)
            label = _BUTTON_LABELS.get(standard, native_button.text().replace("&", ""))
            btn = QPushButton(label, modal)
            role = self.buttonRole(native_button)
            if role in (self.ButtonRole.AcceptRole, self.ButtonRole.YesRole, self.ButtonRole.ApplyRole):
                btn.setProperty("dialogPrimary", "1")
            elif role == self.ButtonRole.DestructiveRole:
                btn.setProperty("dialogDanger", "1")
            btn.setMinimumWidth(94)
            if default is native_button:
                btn.setDefault(True)
            footer.addWidget(btn)

            def on_click(*_args, original=native_button) -> None:
                self._sunrise_clicked_button = original
                modal.accept()

            btn.clicked.connect(on_click)
        outer.addLayout(footer)

        # A title-bar X or Escape must never silently mean "Yes"/"Update"/"Delete".
        # When there is no explicit cancel/No/reject button, return NoButton.
        modal.exec()
        if self._sunrise_clicked_button is None:
            self._sunrise_clicked_button = escape
        if check is not None and self.checkBox() is not None:
            self.checkBox().setChecked(check.isChecked())
        clicked = self._sunrise_clicked_button
        self._sunrise_modal = None
        if clicked is None:
            return int(self.StandardButton.NoButton)
        return int(self.standardButton(clicked))

    @classmethod
    def _run_static(cls, icon, parent, title, text, buttons, default_button):
        box = cls(parent)
        box.setIcon(icon)
        box.setWindowTitle(str(title))
        box.setText(str(text))
        box.setStandardButtons(buttons)
        if default_button != cls.StandardButton.NoButton:
            box.setDefaultButton(default_button)
        return cls.StandardButton(box.exec())

    @classmethod
    def information(cls, parent, title, text, buttons=None, defaultButton=None):
        return cls._run_static(cls.Icon.Information, parent, title, text,
            cls.StandardButton.Ok if buttons is None else buttons,
            cls.StandardButton.NoButton if defaultButton is None else defaultButton)

    @classmethod
    def warning(cls, parent, title, text, buttons=None, defaultButton=None):
        return cls._run_static(cls.Icon.Warning, parent, title, text,
            cls.StandardButton.Ok if buttons is None else buttons,
            cls.StandardButton.NoButton if defaultButton is None else defaultButton)

    @classmethod
    def critical(cls, parent, title, text, buttons=None, defaultButton=None):
        return cls._run_static(cls.Icon.Critical, parent, title, text,
            cls.StandardButton.Ok if buttons is None else buttons,
            cls.StandardButton.NoButton if defaultButton is None else defaultButton)

    @classmethod
    def question(cls, parent, title, text, buttons=None, defaultButton=None):
        return cls._run_static(cls.Icon.Question, parent, title, text,
            (cls.StandardButton.Yes | cls.StandardButton.No) if buttons is None else buttons,
            cls.StandardButton.NoButton if defaultButton is None else defaultButton)

    @classmethod
    def about(cls, parent, title, text):
        cls.information(parent, title, text)
