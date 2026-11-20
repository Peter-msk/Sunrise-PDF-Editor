from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QEvent, QObject, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QWidget,
)

from ..common_resources import make_qtawesome_icon, official_app_icon, set_icon_theme_mode
from .styles import DARK_STYLE_SECTIONS, STYLE_SECTIONS


# Sunrise PDF Editor v4.6.3 current Production UI contract.
# Theme: B - Professional Blue Light / Professional Blue Dark
# Icons: 02 - Office Compact Solid (packaged assets; see common_resources.py)
LIGHT_THEME_TOKENS = {
    "workspace_bg": "#F2F5F8",
    "surface": "#FFFFFF",
    "surface_alt": "#EAF0F5",
    "surface_soft": "#F7F9FB",
    "border": "#C7D1DA",
    "border_soft": "#DCE3E9",
    "text": "#263746",
    "text_muted": "#687887",
    "primary": "#1F6F9F",
    "primary_hover": "#2B7FAF",
    "primary_soft": "#DCEAF5",
    "primary_selected": "#CFE3F2",
    "brand": "#E58A18",
    "brand_soft": "#FFF2DF",
    "success": "#2F7D5A",
    "warning": "#C97820",
    "danger": "#C94B48",
    "disabled": "#9AA6B2",
    "canvas": "#D9E0E6",
}

DARK_THEME_TOKENS = {
    "workspace_bg": "#141C24",
    "surface": "#1B2631",
    "surface_alt": "#212F3D",
    "surface_soft": "#17212B",
    "border": "#314355",
    "border_soft": "#283747",
    "text": "#E6EEF6",
    "text_muted": "#9FB0C2",
    "primary": "#4BA8DF",
    "primary_hover": "#62B8EB",
    "primary_soft": "#1E3A52",
    "primary_selected": "#244763",
    "brand": "#F09B2D",
    "brand_soft": "#3B2B16",
    "success": "#48B884",
    "warning": "#E69938",
    "danger": "#E56B67",
    "disabled": "#5A6B7C",
    "canvas": "#10171E",
}

THEME_TOKENS = dict(LIGHT_THEME_TOKENS)
_CURRENT_THEME_MODE = "light"

PROFESSIONAL_BLUE_LIGHT_QSS = "\n".join(section.strip() for section in STYLE_SECTIONS if section.strip())
PROFESSIONAL_BLUE_DARK_QSS = "\n".join(section.strip() for section in DARK_STYLE_SECTIONS if section.strip())


LIGHT_WINDOW_COLOR = LIGHT_THEME_TOKENS["workspace_bg"]
LIGHT_WINDOW_TEXT_COLOR = LIGHT_THEME_TOKENS["text"]
LIGHT_WINDOW_BORDER_COLOR = LIGHT_THEME_TOKENS["border"]

DARK_WINDOW_COLOR = DARK_THEME_TOKENS["workspace_bg"]
DARK_WINDOW_TEXT_COLOR = DARK_THEME_TOKENS["text"]
DARK_WINDOW_BORDER_COLOR = DARK_THEME_TOKENS["border"]


def get_current_theme_mode() -> str:
    return _CURRENT_THEME_MODE


def is_dark_theme_active() -> bool:
    return _CURRENT_THEME_MODE == "dark"


def get_theme_tokens(mode: str | None = None) -> dict[str, str]:
    normalized = str(mode or _CURRENT_THEME_MODE).strip().lower()
    return dict(DARK_THEME_TOKENS if normalized == "dark" else LIGHT_THEME_TOKENS)


def build_theme_palette(mode: str | None = None) -> QPalette:
    tokens = get_theme_tokens(mode)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(tokens["workspace_bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(tokens["surface"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(tokens["surface_alt"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(tokens["surface"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(tokens["surface"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(tokens["primary"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(tokens["text_muted"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(tokens["disabled"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(tokens["disabled"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(tokens["disabled"]))
    return palette


def build_application_light_palette() -> QPalette:
    return build_theme_palette(_CURRENT_THEME_MODE)


def _colorref(color: str) -> int:
    value = QColor(color)
    return int(value.red()) | (int(value.green()) << 8) | (int(value.blue()) << 16)


def apply_windows_light_title_bar(widget: QWidget, mode: str | None = None) -> bool:
    """Apply the Sunrise Windows non-client frame matching the active theme mode."""
    if sys.platform != "win32" or widget is None or isinstance(widget, (QProgressDialog, QFileDialog)):
        return False
    try:
        if not widget.isWindow() or not widget.isVisible():
            return False
        normalized = str(mode or _CURRENT_THEME_MODE).strip().lower()
        is_dark = normalized == "dark"
        hwnd = int(widget.winId())
        if not hwnd:
            return False
        cached_hwnd = int(getattr(widget, "_sunrise_light_frame_hwnd", 0) or 0)
        cached_mode = str(getattr(widget, "_sunrise_frame_theme_mode", "") or "")
        if cached_hwnd == hwnd and cached_mode == normalized:
            return bool(getattr(widget, "_sunrise_light_frame_applied", False))
        dwmapi = ctypes.WinDLL("dwmapi")
        setter = dwmapi.DwmSetWindowAttribute
        setter.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        setter.restype = ctypes.c_long

        dark_flag = ctypes.c_int(1 if is_dark else 0)
        mode_applied = False
        for attribute in (20, 19):
            result = setter(
                ctypes.c_void_p(hwnd), ctypes.c_uint(attribute),
                ctypes.byref(dark_flag), ctypes.sizeof(dark_flag),
            )
            if result == 0:
                mode_applied = True
                break

        win_color = DARK_WINDOW_COLOR if is_dark else LIGHT_WINDOW_COLOR
        text_color = DARK_WINDOW_TEXT_COLOR if is_dark else LIGHT_WINDOW_TEXT_COLOR
        border_color = DARK_WINDOW_BORDER_COLOR if is_dark else LIGHT_WINDOW_BORDER_COLOR
        for attribute, color in (
            (35, win_color),
            (36, text_color),
            (34, border_color),
        ):
            value = ctypes.c_uint(_colorref(color))
            setter(
                ctypes.c_void_p(hwnd), ctypes.c_uint(attribute),
                ctypes.byref(value), ctypes.sizeof(value),
            )

        widget._sunrise_light_frame_hwnd = hwnd
        widget._sunrise_frame_theme_mode = normalized
        widget._sunrise_light_frame_applied = bool(mode_applied)
        return mode_applied
    except Exception:
        return False


def _polish_dialog_children(dialog: QWidget) -> None:
    """Ensure popup dialogs receive consistent Sunrise button hierarchy, icons, and alignment."""
    if isinstance(dialog, (QProgressDialog, QFileDialog)):
        return
    try:
        if isinstance(dialog, QDialog) and dialog.windowIcon().isNull():
            icon = official_app_icon()
            if not icon.isNull():
                dialog.setWindowIcon(icon)
    except Exception:
        pass

    try:
        for box in dialog.findChildren(QDialogButtonBox):
            for btn in box.buttons():
                role = box.buttonRole(btn)
                if role in (
                    QDialogButtonBox.ButtonRole.AcceptRole,
                    QDialogButtonBox.ButtonRole.YesRole,
                    QDialogButtonBox.ButtonRole.ApplyRole,
                ):
                    if not btn.property("dialogPrimary"):
                        btn.setProperty("dialogPrimary", "1")
                if btn.minimumHeight() < 28:
                    btn.setMinimumHeight(28)
                if not btn.icon().isNull() and btn.iconSize().width() < 16:
                    btn.setIconSize(QSize(16, 16))
        if isinstance(dialog, QMessageBox):
            default_btn = dialog.defaultButton()
            for btn in dialog.buttons():
                role = dialog.buttonRole(btn)
                if btn is default_btn or role in (
                    QMessageBox.ButtonRole.AcceptRole,
                    QMessageBox.ButtonRole.YesRole,
                ):
                    btn.setProperty("dialogPrimary", "1")
                if btn.minimumHeight() < 28:
                    btn.setMinimumHeight(28)
        for btn in dialog.findChildren(QPushButton):
            if btn.minimumHeight() < 28 and btn.height() >= 24:
                btn.setMinimumHeight(28)
            if not btn.icon().isNull() and btn.iconSize().width() < 16:
                btn.setIconSize(QSize(16, 16))
    except Exception:
        pass


def apply_dialog_light_palette(widget: QWidget) -> None:
    if widget is None or isinstance(widget, QFileDialog):
        return
    widget.setPalette(build_application_light_palette())
    widget.setAutoFillBackground(True)
    widget.setProperty("sunriseLightDialog", True)
    widget.setProperty("sunriseThemeMode", _CURRENT_THEME_MODE)
    _polish_dialog_children(widget)
    # The shell is intentionally installed after the dialog has its real layout;
    # re-entry through Polish/Show/theme changes is idempotent.
    if isinstance(widget, QDialog) and not isinstance(widget, (QFileDialog, QProgressDialog)):
        from .dialog_shell import install_dialog_shell
        install_dialog_shell(widget)


class _LightDialogGuard(QObject):
    def eventFilter(self, watched, event):  # noqa: N802 - Qt API name
        if (
            isinstance(watched, QDialog)
            and not isinstance(watched, QFileDialog)
            and event.type() in (QEvent.Type.Show, QEvent.Type.Polish)
        ):
            apply_dialog_light_palette(watched)
            if event.type() == QEvent.Type.Show and not isinstance(watched, QProgressDialog):
                QTimer.singleShot(0, lambda w=watched: apply_windows_light_title_bar(w))
        return False


def configure_qt_before_application() -> None:
    """Set process-wide UI attributes chosen before QApplication."""
    try:
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass


def refresh_theme_widgets(window: QWidget | None = None) -> None:
    """Refresh icons, custom-painted surfaces, and active top-level dialogs after a theme change."""
    app = QApplication.instance()
    if app is None:
        return
    mode = _CURRENT_THEME_MODE

    def _reicon_action(action) -> None:
        icon_name = str(getattr(action, "_sunrise_icon_name", "") or "").strip()
        if icon_name:
            try:
                action.setIcon(make_qtawesome_icon(icon_name, theme_mode=mode))
            except Exception:
                pass

    for top in app.topLevelWidgets():
        try:
            if isinstance(top, QFileDialog):
                continue
            top.setPalette(build_theme_palette(mode))
            if isinstance(top, QDialog):
                apply_dialog_light_palette(top)
            apply_windows_light_title_bar(top, mode=mode)
            for action in top.findChildren(QObject):
                if hasattr(action, "_sunrise_icon_name"):
                    _reicon_action(action)
            for btn in top.findChildren(QAbstractButton):
                icon_name = str(getattr(btn, "_sunrise_icon_name", "") or "").strip()
                if icon_name:
                    try:
                        btn.setIcon(make_qtawesome_icon(icon_name, theme_mode=mode))
                    except Exception:
                        pass
            top.update()
        except Exception:
            pass

    target = window
    if target is not None:
        for attr in ("ribbon", "ribbon_bar", "workspace_command_bar", "layer_panel", "history_panel", "quick_tools_panel", "viewer"):
            part = getattr(target, attr, None)
            if part is not None:
                refresh_fn = getattr(part, "refresh_theme", None)
                if callable(refresh_fn):
                    try:
                        refresh_fn(mode)
                    except TypeError:
                        try:
                            refresh_fn()
                        except Exception:
                            pass
                    except Exception:
                        pass
                try:
                    part.update()
                except Exception:
                    pass


def apply_theme_mode(app: QApplication | None, mode: str = "light", window: QWidget | None = None) -> str:
    """Switch the entire Sunrise PDF Editor application between 'light' and 'dark' modes."""
    global _CURRENT_THEME_MODE
    normalized = "dark" if str(mode or "").strip().lower() == "dark" else "light"
    _CURRENT_THEME_MODE = normalized
    set_icon_theme_mode(normalized)
    THEME_TOKENS.clear()
    THEME_TOKENS.update(DARK_THEME_TOKENS if normalized == "dark" else LIGHT_THEME_TOKENS)

    if app is None:
        app = QApplication.instance()
    if app is not None:
        font = QFont("Malgun Gothic", 9)
        font.setPointSizeF(9.5)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        app.setFont(font)
        app.setPalette(build_theme_palette(normalized))
        app.setStyleSheet(PROFESSIONAL_BLUE_DARK_QSS if normalized == "dark" else PROFESSIONAL_BLUE_LIGHT_QSS)
        if getattr(app, "_sunrise_light_dialog_guard", None) is None:
            guard = _LightDialogGuard(app)
            app.installEventFilter(guard)
            app._sunrise_light_dialog_guard = guard
        refresh_theme_widgets(window=window)
    return normalized


def toggle_theme_mode(app: QApplication | None = None, window: QWidget | None = None) -> str:
    next_mode = "dark" if _CURRENT_THEME_MODE == "light" else "light"
    return apply_theme_mode(app, next_mode, window=window)


def apply_professional_theme(app: QApplication, mode: str = "light") -> None:
    font = QFont("Segoe UI", 9)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    guard = getattr(app, "_sunrise_light_dialog_guard", None)
    if guard is None:
        guard = _LightDialogGuard(app)
        app.installEventFilter(guard)
        app._sunrise_light_dialog_guard = guard
    apply_theme_mode(app, mode=mode)
    if _CURRENT_THEME_MODE == "light":
        app.setPalette(build_application_light_palette())
        app.setStyleSheet(PROFESSIONAL_BLUE_LIGHT_QSS)
