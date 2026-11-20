from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional
from functools import lru_cache

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

@lru_cache(maxsize=1)
def find_korean_font_file() -> Optional[Path]:
    candidates: list[Path] = []
    if sys.platform.startswith("win"):
        candidates.extend([
            Path("C:/Windows/Fonts/malgun.ttf"),
            Path("C:/Windows/Fonts/malgunbd.ttf"),
            Path("C:/Windows/Fonts/gulim.ttc"),
            Path("C:/Windows/Fonts/batang.ttc"),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
            Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
        ])
    else:
        candidates.extend([
            Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        ])

    for path in candidates:
        if path.exists():
            return path
    return None


def qcolor_to_pdf_rgb(color: QColor) -> tuple[float, float, float]:
    return (float(color.redF()), float(color.greenF()), float(color.blueF()))


def pdf_rgb_to_qcolor(rgb) -> QColor:
    try:
        return QColor.fromRgbF(float(rgb[0]), float(rgb[1]), float(rgb[2]))
    except Exception:
        return QColor(0, 0, 0)


def pdf_base_font_from_family(font_family: str | None) -> str | None:
    if not font_family:
        return None
    value = font_family.lower()
    if "cour" in value or "mono" in value:
        return "cour"
    if "times" in value or "serif" in value:
        return "tiro"
    if "helv" in value or "arial" in value or "sans" in value:
        return "helv"
    return None

@lru_cache(maxsize=512)
def resource_path(relative_path: str) -> str:
    """Return a resource path that works in source, package, and PyInstaller modes."""
    rel = Path(relative_path)
    if hasattr(sys, "_MEIPASS"):
        return str(Path(sys._MEIPASS) / rel)

    module_dir = Path(__file__).resolve().parent
    candidates = [
        module_dir / rel,
        module_dir.parent / rel,
        Path.cwd() / rel,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return str(module_dir.parent / rel)


# Single authoritative SPE icon assets.
# from the source package to reduce package size and file count.
OFFICIAL_APP_ICON_ICO = "official_spe_icon.ico"
OFFICIAL_APP_ICON_PNG = "official_spe_icon.png"
OFFICIAL_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _first_existing_resource(*relative_paths: str) -> str:
    for relative_path in relative_paths:
        resolved = resource_path(relative_path)
        if Path(resolved).exists():
            return resolved
    return resource_path(relative_paths[0])


_OFFICIAL_APP_ICON_CACHE: QIcon | None = None
_LOCAL_ICON_CACHE: dict[tuple[str, str], QIcon] = {}

def official_app_icon() -> QIcon:
    """Return the fixed official SPE application icon.

    The source package contains one authoritative ICO and PNG pair.
    """
    global _OFFICIAL_APP_ICON_CACHE
    if _OFFICIAL_APP_ICON_CACHE is not None:
        return QIcon(_OFFICIAL_APP_ICON_CACHE)
    icon = QIcon()
    png_path = _first_existing_resource(OFFICIAL_APP_ICON_PNG)
    pix = QPixmap(png_path)
    if not pix.isNull():
        for size in OFFICIAL_ICON_SIZES:
            icon.addPixmap(pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    ico_path = _first_existing_resource(OFFICIAL_APP_ICON_ICO)
    if Path(ico_path).exists():
        icon.addFile(ico_path)
    _OFFICIAL_APP_ICON_CACHE = QIcon(icon)
    return icon


def official_app_icon_pixmap(size: int = 96) -> QPixmap:
    """Return the fixed official SPE icon PNG as a pixmap for UI surfaces."""
    pix = QPixmap(_first_existing_resource(OFFICIAL_APP_ICON_PNG))
    if pix.isNull():
        return pix
    return pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


ICON_THEME_NAME = "Office Compact Solid"
ICON_COLOR_DEFAULT = "#3F4A56"
ICON_COLOR_ACTIVE = "#1F6F9F"
ICON_COLOR_SELECTED = "#1F6F9F"
ICON_COLOR_DISABLED = "#A5AFB8"
ICON_DARK_COLOR_DEFAULT = "#DCE6F0"
ICON_DARK_COLOR_ACTIVE = "#58B4E6"
ICON_DARK_COLOR_SELECTED = "#58B4E6"
ICON_DARK_COLOR_DISABLED = "#5A6B7C"
ICON_RENDER_SIZES = (16, 18, 20, 22, 24, 25, 32, 40, 48)
_CURRENT_ICON_MODE = "light"


def set_icon_theme_mode(mode: str) -> str:
    """Switch active SVG icon tinting between light and dark themes."""
    global _CURRENT_ICON_MODE
    normalized = "dark" if str(mode or "").strip().lower() == "dark" else "light"
    _CURRENT_ICON_MODE = normalized
    return _CURRENT_ICON_MODE


def get_icon_theme_mode() -> str:
    return _CURRENT_ICON_MODE


def _tinted_icon_pixmap(source: QIcon, size: int, color: str) -> QPixmap:
    base = source.pixmap(QSize(int(size), int(size)), QIcon.Mode.Normal, QIcon.State.Off)
    if base.isNull():
        return base
    result = QPixmap(base.size())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(0, 0, base)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), QColor(color))
    painter.end()
    return result


def make_qtawesome_icon(icon_name: str | None, color: str = ICON_COLOR_DEFAULT, *, theme_mode: str | None = None) -> QIcon:
    """Return the packaged Office Compact Solid command icon for Light or Dark mode.

    The QAction remains the single command owner. This presentation helper only
    gives the same packaged SVG deterministic Light/Dark states:
    charcoal/silver by default, blue/cyan on hover/selection, and muted gray while disabled.
    """
    if not icon_name:
        return QIcon()
    active_mode = "dark" if str(theme_mode or _CURRENT_ICON_MODE).strip().lower() == "dark" else "light"
    local_name = str(icon_name).split(".")[-1].replace("_", "-")
    key = (local_name, f"{ICON_THEME_NAME}:{active_mode}")
    cached = _LOCAL_ICON_CACHE.get(key)
    if cached is not None:
        return QIcon(cached)
    icon_path = Path(resource_path(f"icons/{local_name}.svg"))
    if not icon_path.exists():
        return QIcon()
    source = QIcon(str(icon_path))
    if source.isNull():
        return QIcon()

    if active_mode == "dark":
        c_default = ICON_DARK_COLOR_DEFAULT
        c_active = ICON_DARK_COLOR_ACTIVE
        c_selected = ICON_DARK_COLOR_SELECTED
        c_disabled = ICON_DARK_COLOR_DISABLED
    else:
        c_default = ICON_COLOR_DEFAULT if color == ICON_COLOR_DEFAULT else color
        c_active = ICON_COLOR_ACTIVE
        c_selected = ICON_COLOR_SELECTED
        c_disabled = ICON_COLOR_DISABLED

    icon = QIcon()
    for size in ICON_RENDER_SIZES:
        normal = _tinted_icon_pixmap(source, size, c_default)
        active = _tinted_icon_pixmap(source, size, c_active)
        selected = _tinted_icon_pixmap(source, size, c_selected)
        disabled = _tinted_icon_pixmap(source, size, c_disabled)
        if not normal.isNull():
            icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
            icon.addPixmap(selected, QIcon.Mode.Normal, QIcon.State.On)
        if not active.isNull():
            icon.addPixmap(active, QIcon.Mode.Active, QIcon.State.Off)
            icon.addPixmap(selected, QIcon.Mode.Active, QIcon.State.On)
        if not disabled.isNull():
            icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.Off)
            icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.On)
    if icon.isNull():
        icon = source
    _LOCAL_ICON_CACHE[key] = QIcon(icon)
    return icon


def safe_annotation_font(font_family: str | None) -> str | None:
    if not font_family:
        return None
    family = str(font_family).strip()
    return family or None


def insert_pdf_text(
    page, point, text: str, fontsize: float = 12, color=(0, 0, 0),
    overlay: bool = True, fill_opacity: float = 1, stroke_opacity: float = 1,
) -> None:
    font_path = find_korean_font_file()
    if font_path is not None:
        try:
            page.insert_text(point, text, fontsize=fontsize, color=color, fontname="KoreanFont", fontfile=str(font_path), overlay=overlay, fill_opacity=fill_opacity, stroke_opacity=stroke_opacity)
            return
        except Exception:
            pass
    page.insert_text(point, text, fontsize=fontsize, color=color, overlay=overlay, fill_opacity=fill_opacity, stroke_opacity=stroke_opacity)


def insert_pdf_textbox(
    page, rect, text: str, fontsize: float = 12, color=(0, 0, 0), align: int = 0,
    overlay: bool = True, fill_opacity: float = 1, stroke_opacity: float = 1, font_family: str | None = None,
    rotate: int = 0,
) -> None:
    base_font = pdf_base_font_from_family(font_family)
    if base_font is not None:
        try:
            page.insert_textbox(rect, text, fontsize=fontsize, color=color, align=align, fontname=base_font, overlay=overlay, fill_opacity=fill_opacity, stroke_opacity=stroke_opacity, rotate=rotate)
            return
        except Exception:
            pass

    font_path = find_korean_font_file()
    if font_path is not None:
        try:
            page.insert_textbox(rect, text, fontsize=fontsize, color=color, align=align, fontname="KoreanFont", fontfile=str(font_path), overlay=overlay, fill_opacity=fill_opacity, stroke_opacity=stroke_opacity, rotate=rotate)
            return
        except Exception:
            pass
    page.insert_textbox(rect, text, fontsize=fontsize, color=color, align=align, overlay=overlay, fill_opacity=fill_opacity, stroke_opacity=stroke_opacity, rotate=rotate)

def parse_page_ranges(text: str, page_count: int) -> list[int]:
    raw = text.strip()
    if not raw:
        return []
    result: list[int] = []
    seen: set[int] = set()

    for part in re.split(r"[,\s]+", raw):
        if not part:
            continue
        if part.count("-") > 1:
            raise ValueError(f"페이지 범위 형식이 올바르지 않습니다: {part}")
        if "-" in part:
            a, b = part.split("-", 1)
            if not a.strip() or not b.strip():
                raise ValueError(f"페이지 범위 형식이 올바르지 않습니다: {part}")
            start = int(a)
            end = int(b)
            if start > end:
                start, end = end, start
            indexes = range(start - 1, end)
        else:
            indexes = [int(part) - 1]

        for idx in indexes:
            if idx < 0 or idx >= page_count:
                raise ValueError(f"{idx + 1}쪽은 문서 범위(1~{page_count})를 벗어납니다.")
            if idx not in seen:
                result.append(idx)
                seen.add(idx)

    if raw and not result:
        raise ValueError("유효한 페이지가 없습니다.")
    return result
