from __future__ import annotations

from ..common import *


class PreviewScrollArea(QScrollArea):
    zoomByWheel = Signal(int)
    pageByWheel = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._empty_mode = False

    def set_empty_mode(self, enabled: bool) -> None:
        """Keep the no-document placeholder stationary and non-scrollable.

        Empty state is not a PDF viewport.  It must not expose scroll ranges or
        convert wheel input into page/zoom navigation.  Document mode restores
        the normal as-needed scrollbars used by rendered PDF canvases.
        """
        self._empty_mode = bool(enabled)
        if self._empty_mode:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
            self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())
        else:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def wheelEvent(self, event):  # type: ignore[override]
        if self._empty_mode:
            # A blank workspace must remain completely stationary.
            event.accept()
            return
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return

        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            self.zoomByWheel.emit(1 if delta > 0 else -1)
            event.accept()
            return

        if modifiers & Qt.KeyboardModifier.AltModifier:
            self.pageByWheel.emit(1 if delta < 0 else -1)
            event.accept()
            return

        vbar = self.verticalScrollBar()
        minimum = vbar.minimum()
        maximum = vbar.maximum()
        current = vbar.value()

        if maximum <= minimum:
            self.pageByWheel.emit(1 if delta < 0 else -1)
            event.accept()
            return

        at_top = current <= minimum
        at_bottom = current >= maximum

        if delta > 0 and at_top:
            self.pageByWheel.emit(-1)
            event.accept()
            return
        if delta < 0 and at_bottom:
            self.pageByWheel.emit(1)
            event.accept()
            return

        super().wheelEvent(event)

