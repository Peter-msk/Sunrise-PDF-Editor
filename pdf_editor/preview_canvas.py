from __future__ import annotations

from .common import *
from .ui.theme import THEME_TOKENS, is_dark_theme_active


_PdfCanvasBase = QOpenGLWidget if onmap_opengl_compositor_enabled() else QWidget


class PdfImageLabel(_PdfCanvasBase):
    wheelZoomRequested = Signal(int)
    wheelPageRequested = Signal(int)
    mousePressedOnCanvas = Signal(object)
    mouseReleasedOnCanvas = Signal(object)
    mouseDoubleClickedOnCanvas = Signal(object)
    insertMoveKeyPressed = Signal(int, int, bool)
    insertMoveKeyReleased = Signal(int, int, bool)

    def __init__(self) -> None:
        super().__init__()
        self._standard_pixmap: QPixmap | None = None
        self._standard_text: str = "PDF를 열어주세요."
        # Smooth Ctrl+Wheel zoom for ordinary PDF previews.  During wheel input
        # the existing rendered pixmap is transformed immediately, then the
        # precise PDF raster is rendered once after the interaction settles.
        self._standard_transient_scale: float = 1.0
        self._standard_transient: bool = False
        self._standard_canvas_width: int = 0
        self._standard_canvas_height: int = 0
        self._standard_status_text: str = ""
        self._standard_render_zoom: float = 0.0
        self._use_opengl_canvas = bool(QOpenGLWidget is not None and isinstance(self, QOpenGLWidget))
        self.setMinimumSize(400, 300)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._insert_keyboard_move_enabled = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._empty_surface = True
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self._viewport_tile_pixmap: QPixmap | None = None
        self._viewport_tile_x: int = 0
        self._viewport_tile_y: int = 0
        self._viewport_tile_display_width: int = 0
        self._viewport_tile_display_height: int = 0
        self._viewport_canvas_width: int = 0
        self._viewport_canvas_height: int = 0
        self._viewport_status_text: str = ""
        self._viewport_transient_scale: float = 1.0
        self._viewport_transient: bool = False
        try:
            diag_event("preview_canvas_initialized", opengl=bool(self._use_opengl_canvas), compositor=str(ONMAP_PREVIEW_COMPOSITOR_MODE))
        except Exception:
            pass

    # QLabel-compatible surface API -------------------------------------
    def setPixmap(self, pixmap: QPixmap) -> None:  # noqa: N802 - Qt compatibility
        self._viewport_tile_pixmap = None
        self._standard_text = ""
        self._standard_pixmap = QPixmap(pixmap) if isinstance(pixmap, QPixmap) and not pixmap.isNull() else None
        self._standard_transient_scale = 1.0
        self._standard_transient = False
        self._standard_status_text = ""
        if self._standard_pixmap is not None:
            self._standard_canvas_width = int(self._standard_pixmap.width())
            self._standard_canvas_height = int(self._standard_pixmap.height())
            self.setMinimumSize(self._standard_pixmap.width(), self._standard_pixmap.height())
            self.setMaximumSize(self._standard_pixmap.width(), self._standard_pixmap.height())
            self.resize(self._standard_pixmap.width(), self._standard_pixmap.height())
        else:
            self.setMinimumSize(400, 300)
            self.setMaximumSize(16777215, 16777215)
        self.update()

    def pixmap(self) -> QPixmap | None:
        return self._standard_pixmap

    def set_standard_render_zoom(self, zoom: float) -> None:
        """Remember the zoom level represented by the current standard pixmap."""
        try:
            self._standard_render_zoom = max(0.0001, float(zoom))
        except Exception:
            self._standard_render_zoom = 0.0

    def standard_render_zoom(self) -> float:
        try:
            return max(0.0, float(getattr(self, "_standard_render_zoom", 0.0) or 0.0))
        except Exception:
            return 0.0

    def apply_standard_zoom_placeholder(self, scale: float, canvas_width: int, canvas_height: int, status_text: str = "") -> bool:
        """Scale the already-rendered ordinary PDF pixmap for fluid wheel zoom."""
        if self._standard_pixmap is None or self._standard_pixmap.isNull():
            return False
        scale = max(0.05, min(12.0, float(scale or 1.0)))
        self._standard_transient_scale = scale
        self._standard_transient = abs(scale - 1.0) > 0.0001
        self._standard_canvas_width = max(1, int(canvas_width))
        self._standard_canvas_height = max(1, int(canvas_height))
        self._standard_status_text = str(status_text or "")
        self.setMinimumSize(self._standard_canvas_width, self._standard_canvas_height)
        self.setMaximumSize(self._standard_canvas_width, self._standard_canvas_height)
        self.resize(self._standard_canvas_width, self._standard_canvas_height)
        try:
            diag_event(
                "standard_zoom_placeholder_applied",
                scale=float(self._standard_transient_scale),
                canvas_width=int(self._standard_canvas_width),
                canvas_height=int(self._standard_canvas_height),
                transient=bool(self._standard_transient),
            )
        except Exception:
            pass
        self.update()
        return True

    def setText(self, text: str) -> None:  # noqa: N802 - Qt compatibility
        self._viewport_tile_pixmap = None
        self._standard_pixmap = None
        self._standard_text = str(text or "")
        self._standard_transient_scale = 1.0
        self._standard_transient = False
        self._standard_canvas_width = 0
        self._standard_canvas_height = 0
        self._standard_status_text = ""
        self._standard_render_zoom = 0.0
        self.setMinimumSize(400, 300)
        self.setMaximumSize(16777215, 16777215)
        self.update()

    def text(self) -> str:
        return self._standard_text

    def clear_viewport_tile(self) -> None:
        self._viewport_tile_pixmap = None
        self._viewport_tile_x = 0
        self._viewport_tile_y = 0
        self._viewport_tile_display_width = 0
        self._viewport_tile_display_height = 0
        self._viewport_canvas_width = 0
        self._viewport_canvas_height = 0
        self._viewport_status_text = ""
        self._viewport_transient_scale = 1.0
        self._viewport_transient = False
        self.setMinimumSize(400, 300)
        self.setMaximumSize(16777215, 16777215)
        try:
            diag_event("preview_canvas_viewport_tile_cleared")
        except Exception:
            pass
        self.update()

    def set_viewport_tile(self, pixmap: QPixmap, tile_x: int, tile_y: int, canvas_width: int, canvas_height: int, status_text: str = "") -> None:
        self.set_viewport_tile_scaled(
            pixmap,
            tile_x,
            tile_y,
            int(pixmap.width()) if isinstance(pixmap, QPixmap) else 0,
            int(pixmap.height()) if isinstance(pixmap, QPixmap) else 0,
            canvas_width,
            canvas_height,
            status_text=status_text,
            low_res=False,
        )

    def set_viewport_tile_scaled(
        self,
        pixmap: QPixmap,
        tile_x: int,
        tile_y: int,
        tile_display_width: int,
        tile_display_height: int,
        canvas_width: int,
        canvas_height: int,
        status_text: str = "",
        low_res: bool = False,
    ) -> None:
        self._standard_pixmap = None
        self._standard_text = ""
        self._viewport_tile_pixmap = QPixmap(pixmap)
        self._viewport_tile_x = int(tile_x)
        self._viewport_tile_y = int(tile_y)
        self._viewport_tile_display_width = max(1, int(tile_display_width or (self._viewport_tile_pixmap.width() if self._viewport_tile_pixmap else 1)))
        self._viewport_tile_display_height = max(1, int(tile_display_height or (self._viewport_tile_pixmap.height() if self._viewport_tile_pixmap else 1)))
        self._viewport_canvas_width = max(1, int(canvas_width))
        self._viewport_canvas_height = max(1, int(canvas_height))
        self._viewport_status_text = str(status_text or "")
        self._viewport_transient_scale = 1.0
        self._viewport_transient = False
        # Panning updates the tile many times without changing the page
        # canvas. Avoid repeated QWidget geometry/layout invalidations on
        # every native tile arrival; the pixmap still repaints below.
        width, height = self._viewport_canvas_width, self._viewport_canvas_height
        if self.minimumSize().width() != width or self.minimumSize().height() != height:
            self.setMinimumSize(width, height)
        if self.maximumSize().width() != width or self.maximumSize().height() != height:
            self.setMaximumSize(width, height)
        if self.width() != width or self.height() != height:
            self.resize(width, height)
        try:
            diag_event(
                "preview_canvas_viewport_tile_set",
                tile_x=int(self._viewport_tile_x),
                tile_y=int(self._viewport_tile_y),
                tile_display_width=int(self._viewport_tile_display_width),
                tile_display_height=int(self._viewport_tile_display_height),
                canvas_width=int(self._viewport_canvas_width),
                canvas_height=int(self._viewport_canvas_height),
                low_res=bool(low_res),
            )
        except Exception:
            pass
        self.update()

    def apply_viewport_zoom_placeholder(self, scale: float, canvas_width: int, canvas_height: int, status_text: str = "") -> bool:
        """Apply a visual transform to the current tile while precise rendering catches up."""
        if self._viewport_tile_pixmap is None:
            return False
        scale = max(0.05, min(12.0, float(scale or 1.0)))
        self._viewport_transient_scale = scale
        self._viewport_transient = abs(scale - 1.0) > 0.0001
        self._viewport_canvas_width = max(1, int(canvas_width))
        self._viewport_canvas_height = max(1, int(canvas_height))
        self._viewport_status_text = str(status_text or "")
        self.setMinimumSize(self._viewport_canvas_width, self._viewport_canvas_height)
        self.setMaximumSize(self._viewport_canvas_width, self._viewport_canvas_height)
        self.resize(self._viewport_canvas_width, self._viewport_canvas_height)
        try:
            diag_event("preview_canvas_zoom_placeholder_applied", scale=float(self._viewport_transient_scale), canvas_width=int(self._viewport_canvas_width), canvas_height=int(self._viewport_canvas_height), transient=bool(self._viewport_transient))
        except Exception:
            pass
        self.update()
        return True

    def paintEvent(self, event):  # type: ignore[override]
        painter = QPainter(self)
        try:
            painter.fillRect(event.rect(), QColor(255, 255, 255))
            try:
                transient_zoom_paint = bool(
                    (self._viewport_tile_pixmap is not None and bool(getattr(self, "_viewport_transient", False)))
                    or (self._standard_pixmap is not None and not self._standard_pixmap.isNull() and bool(getattr(self, "_standard_transient", False)))
                )
                fast_transient = bool(PDF_TRANSIENT_ZOOM_FAST_PAINT and transient_zoom_paint)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not fast_transient)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, not fast_transient)
            except Exception:
                pass
            if self._viewport_tile_pixmap is not None:
                scale = float(getattr(self, "_viewport_transient_scale", 1.0) or 1.0)
                if bool(getattr(self, "_viewport_transient", False)) and abs(scale - 1.0) > 0.0001:
                    target = QRect(
                        int(round(self._viewport_tile_x * scale)),
                        int(round(self._viewport_tile_y * scale)),
                        max(1, int(round((self._viewport_tile_display_width or self._viewport_tile_pixmap.width()) * scale))),
                        max(1, int(round((self._viewport_tile_display_height or self._viewport_tile_pixmap.height()) * scale))),
                    )
                    painter.drawPixmap(target, self._viewport_tile_pixmap)
                else:
                    display_w = int(self._viewport_tile_display_width or self._viewport_tile_pixmap.width())
                    display_h = int(self._viewport_tile_display_height or self._viewport_tile_pixmap.height())
                    if display_w != self._viewport_tile_pixmap.width() or display_h != self._viewport_tile_pixmap.height():
                        painter.drawPixmap(QRect(int(self._viewport_tile_x), int(self._viewport_tile_y), max(1, display_w), max(1, display_h)), self._viewport_tile_pixmap)
                    else:
                        painter.drawPixmap(self._viewport_tile_x, self._viewport_tile_y, self._viewport_tile_pixmap)
                if self._viewport_status_text:
                    painter.setPen(QPen(QColor(45, 70, 95)))
                    painter.drawText(12, 22, self._viewport_status_text)
                return

            if self._standard_pixmap is not None and not self._standard_pixmap.isNull():
                scale = float(getattr(self, "_standard_transient_scale", 1.0) or 1.0)
                if bool(getattr(self, "_standard_transient", False)) and abs(scale - 1.0) > 0.0001:
                    target = QRect(
                        0,
                        0,
                        max(1, int(round(self._standard_pixmap.width() * scale))),
                        max(1, int(round(self._standard_pixmap.height() * scale))),
                    )
                    painter.drawPixmap(target, self._standard_pixmap)
                    if self._standard_status_text:
                        painter.setPen(QPen(QColor(45, 70, 95)))
                        painter.drawText(12, 22, self._standard_status_text)
                else:
                    painter.drawPixmap(0, 0, self._standard_pixmap)
                return

            # No-document state is an empty workspace, not a miniature fake
            # page.  Keep the central surface flat and let a real PDF render
            # establish its own page geometry later.
            empty_bg = QColor(THEME_TOKENS["canvas"]) if is_dark_theme_active() else QColor(217, 224, 230)
            empty_fg = QColor(THEME_TOKENS["text_muted"]) if is_dark_theme_active() else QColor(73, 98, 116)
            painter.fillRect(self.rect(), empty_bg)
            painter.setPen(QPen(empty_fg))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._standard_text or "PDF를 열어주세요.")
        finally:
            painter.end()

    def set_insert_keyboard_move_enabled(self, enabled: bool) -> None:
        self._insert_keyboard_move_enabled = bool(enabled)
        if enabled:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event):  # type: ignore[override]
        key = int(event.key())
        if self._insert_keyboard_move_enabled and key in {
            int(Qt.Key.Key_Left), int(Qt.Key.Key_Right),
            int(Qt.Key.Key_Up), int(Qt.Key.Key_Down),
        }:
            self.insertMoveKeyPressed.emit(key, int(event.modifiers().value), bool(event.isAutoRepeat()))
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):  # type: ignore[override]
        key = int(event.key())
        if self._insert_keyboard_move_enabled and key in {
            int(Qt.Key.Key_Left), int(Qt.Key.Key_Right),
            int(Qt.Key.Key_Up), int(Qt.Key.Key_Down),
        }:
            self.insertMoveKeyReleased.emit(key, int(event.modifiers().value), bool(event.isAutoRepeat()))
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event):  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.mousePressedOnCanvas.emit(event.position().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.mouseReleasedOnCanvas.emit(event.position().toPoint())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.mouseDoubleClickedOnCanvas.emit(event.position().toPoint())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):  # type: ignore[override]
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return

        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            self.wheelZoomRequested.emit(1 if delta > 0 else -1)
            event.accept()
            return

        if modifiers & Qt.KeyboardModifier.AltModifier:
            self.wheelPageRequested.emit(1 if delta < 0 else -1)
            event.accept()
            return

        event.ignore()


from .preview_canvas_parts import PreviewScrollArea

__all__ = ["PdfImageLabel", "PreviewScrollArea"]
