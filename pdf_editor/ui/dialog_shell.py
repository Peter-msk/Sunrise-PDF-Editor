"""Sunrise desktop dialog chrome, adapted from the Web Edition modal contract.

This module owns *presentation only*.  It never changes accept/reject semantics,
contents, order of form fields, or persistent document state.  Unlike a custom
window frame it preserves native Windows resize, accessibility and Alt+F4.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QColorDialog, QInputDialog,
    QMessageBox, QProgressDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget, QLayout,
)

# The native/special-purpose dialogs retain their own system-managed chrome.
# Guard against repeated Polish/Show/theme refresh passes: each dialog is
# decorated at most once, only after a vertical root layout exists.
_EXCLUDED = (QFileDialog, QColorDialog, QInputDialog, QMessageBox, QProgressDialog)
_ACTION_TEXT = (
    "확인", "취소", "닫기", "저장", "적용", "실행", "삽입", "내보내기",
    "변환", "생성", "병합", "추출", "진행", "완료", "복구", "선택",
)


def _has_action_buttons(layout: QLayout | None) -> bool:
    """Only tag a real action row; never split a form/preview/table."""
    if layout is None:
        return False
    for index in range(layout.count()):
        item = layout.itemAt(index)
        widget = item.widget() if item is not None else None
        if isinstance(widget, QDialogButtonBox):
            return True
        if isinstance(widget, QPushButton):
            label = widget.text().replace("&", "").strip()
            if any(word in label for word in _ACTION_TEXT):
                return True
        sub = item.layout() if item is not None else None
        if sub is not None and _has_action_buttons(sub):
            return True
    return False


def install_dialog_shell(dialog: QDialog) -> bool:
    """Apply the Web-inspired title / body / footer visual hierarchy once.

    Only ordinary QDialog instances whose top-level layout is QVBoxLayout are
    structurally decorated. Other dialogs receive the shared application QSS
    without unsafe reparenting or replacing their existing layout.
    """
    if not isinstance(dialog, QDialog) or isinstance(dialog, _EXCLUDED):
        return False
    if bool(dialog.property("sunriseDialogShellInstalled")) or bool(dialog.property("sunriseDialogShellOptOut")):
        return False
    root = dialog.layout()
    if not isinstance(root, QVBoxLayout) or root.count() == 0:
        return False

    # Ignore nested/embedded non-window dialogs and titles assigned later.
    title = str(dialog.windowTitle() or "").strip()
    if not dialog.isWindow() or not title:
        return False

    header = QFrame(dialog)
    header.setObjectName("sunriseDialogHeader")
    header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    header.setMinimumHeight(40)
    title_row = QHBoxLayout(header)
    title_row.setContentsMargins(11, 5, 6, 5)
    title_row.setSpacing(8)

    heading = QLabel(title, header)
    heading.setObjectName("sunriseDialogHeaderTitle")
    heading.setTextFormat(Qt.TextFormat.PlainText)
    heading.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    title_row.addWidget(heading, 1)

    close = QPushButton("×", header)
    close.setObjectName("sunriseDialogHeaderClose")
    close.setAccessibleName("대화상자 닫기")
    close.setToolTip("닫기 (Esc)")
    close.setFixedSize(26, 26)
    close.setAutoDefault(False)
    close.clicked.connect(dialog.reject)
    title_row.addWidget(close)

    # The last row is only separated when it actually contains an action.
    # This preserves large previews, On-Map options and variable height forms.
    last = root.itemAt(root.count() - 1)
    last_layout = last.layout() if last else None
    last_widget = last.widget() if last else None
    footer_has_actions = (
        _has_action_buttons(last_layout)
        or isinstance(last_widget, QDialogButtonBox)
    )
    if footer_has_actions:
        rule = QFrame(dialog)
        rule.setObjectName("sunriseDialogFooterRule")
        rule.setFixedHeight(1)
        root.insertWidget(root.count() - 1, rule)

    root.insertWidget(0, header)
    dialog.setProperty("sunriseDialogShellInstalled", True)
    dialog.setProperty("sunriseDialogChromeVersion", "web-modal-v1")
    return True
