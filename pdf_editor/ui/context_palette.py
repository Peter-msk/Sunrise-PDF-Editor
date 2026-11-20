from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget


class ContextToolPalette(QFrame):
    """Compact contextual toolbar shown for a selected editor-owned object."""

    def __init__(self, actions: list[QAction], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("contextToolPalette")
        self.setWindowFlags(Qt.WindowType.SubWindow | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setVisible(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 4, 5, 4)
        layout.setSpacing(2)
        for action in actions:
            button = QToolButton(self)
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setToolTip(action.text())
            layout.addWidget(button)
        self.adjustSize()

    def show_near_viewer(self, viewer: QWidget | None = None) -> None:
        if viewer is None:
            return
        self.adjustSize()
        parent = self.parentWidget()
        if parent is None:
            return
        anchor = viewer.mapTo(parent, QPoint(max(12, viewer.width() // 2 - self.width() // 2), 48))
        x = max(8, min(anchor.x(), max(8, parent.width() - self.width() - 8)))
        y = max(8, min(anchor.y(), max(8, parent.height() - self.height() - 8)))
        self.move(x, y)
        self.raise_()
        self.show()

    def hide_palette(self) -> None:
        self.hide()
