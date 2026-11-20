from __future__ import annotations

"""Font-independent glyph-outline appearance streams for inserted text.

The PDF stores glyph outlines as ordinary path commands in the annotation AP.
This avoids platform-specific font-resource grafting and keeps Korean, Latin,
punctuation and user-entered spaces visually stable after save / reopen.
"""

from typing import Iterable

import fitz
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath, QTransform
from PySide6.QtWidgets import QApplication

from .vector_text_font import normalize_insert_text

OUTLINE_APPEARANCE_ID = "glyph-outline-v1"


def _fmt(value: float) -> str:
    text = f"{float(value):.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _font_for_outline(font_family: str | None, font_size: float) -> QFont:
    family = str(font_family or "Malgun Gothic").strip() or "Malgun Gothic"
    font = QFont(family)
    # PDF appearance coordinates are points. Pixel size avoids host-DPI
    # conversion and makes one Qt path unit equal one PDF appearance unit.
    font.setPixelSize(max(1, int(round(float(font_size)))))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    try:
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    except Exception:
        pass
    return font


def _line_paths(
    text: str,
    width: float,
    height: float,
    font: QFont,
    align: int,
) -> QPainterPath:
    normalized = normalize_insert_text(text)
    lines = normalized.split("\n")
    metrics = QFontMetricsF(font)
    line_height = max(1.0, float(metrics.height()) * 1.18)
    total_height = max(line_height, len(lines) * line_height)
    top = max(0.0, (float(height) - total_height) / 2.0)
    baseline = top + float(metrics.ascent())
    result = QPainterPath()

    for index, line in enumerate(lines):
        # addText handles the advance of every character, including spaces.
        line_width = float(metrics.horizontalAdvance(line))
        if int(align) == 1:
            x = max(1.0, (float(width) - line_width) / 2.0)
        elif int(align) == 2:
            x = max(1.0, float(width) - line_width - 1.0)
        else:
            x = 1.0
        result.addText(x, baseline + index * line_height, font, line)
    return result


def _rotation_transform(width: float, height: float, rotate: int) -> QTransform:
    rotation = int(rotate or 0) % 360
    if rotation == 90:
        return QTransform(0.0, 1.0, -1.0, 0.0, float(width), 0.0)
    if rotation == 180:
        return QTransform(-1.0, 0.0, 0.0, -1.0, float(width), float(height))
    if rotation == 270:
        return QTransform(0.0, -1.0, 1.0, 0.0, 0.0, float(height))
    return QTransform()


def build_outline_path(
    *,
    text: str,
    width: float,
    height: float,
    font_size: float,
    font_family: str | None,
    align: int,
    rotate: int,
) -> QPainterPath:
    if QApplication.instance() is None:
        raise RuntimeError("텍스트 윤곽선 생성에는 QApplication이 필요합니다.")

    width = max(1.0, float(width))
    height = max(1.0, float(height))
    rotation = int(rotate or 0) % 360
    source_width, source_height = (height, width) if rotation in {90, 270} else (width, height)
    font = _font_for_outline(font_family, font_size)
    path = _line_paths(text, source_width, source_height, font, align)
    path = _rotation_transform(width, height, rotation).map(path)
    # Qt uses a down-positive Y axis. PDF appearance streams use up-positive Y.
    return QTransform(1.0, 0.0, 0.0, -1.0, 0.0, height).map(path)


def _path_commands(path: QPainterPath) -> Iterable[str]:
    index = 0
    count = path.elementCount()
    while index < count:
        element = path.elementAt(index)
        if element.isMoveTo():
            yield f"{_fmt(element.x)} {_fmt(element.y)} m"
            index += 1
            continue
        if element.isLineTo():
            yield f"{_fmt(element.x)} {_fmt(element.y)} l"
            index += 1
            continue
        if element.type == QPainterPath.ElementType.CurveToElement and index + 2 < count:
            c1 = element
            c2 = path.elementAt(index + 1)
            end = path.elementAt(index + 2)
            yield (
                f"{_fmt(c1.x)} {_fmt(c1.y)} "
                f"{_fmt(c2.x)} {_fmt(c2.y)} "
                f"{_fmt(end.x)} {_fmt(end.y)} c"
            )
            index += 3
            continue
        index += 1


def _appearance_xref(annot) -> int:
    page = annot.parent
    doc = page.parent
    kind, value = doc.xref_get_key(int(annot.xref), "AP/N")
    if kind != "xref":
        try:
            annot.update()
        except Exception:
            pass
        kind, value = doc.xref_get_key(int(annot.xref), "AP/N")
    if kind != "xref":
        raise RuntimeError("주석 AP 스트림을 생성할 수 없습니다.")
    try:
        xref = int(str(value).split()[0])
    except Exception as exc:
        raise RuntimeError("주석 AP 참조를 읽을 수 없습니다.") from exc
    if xref <= 0:
        raise RuntimeError("유효하지 않은 주석 AP 참조입니다.")
    return xref


def install_outline_text_appearance(
    annot,
    *,
    text: str,
    font_size: float,
    text_color,
    align: int,
    opacity: float,
    font_family: str | None,
    rotate: int,
) -> bool:
    normalized = normalize_insert_text(text)
    if not normalized.strip():
        raise ValueError("표시할 문구가 없습니다.")
    page = annot.parent
    doc = page.parent
    rect = fitz.Rect(annot.rect)
    width = max(1.0, float(rect.width))
    height = max(1.0, float(rect.height))
    path = build_outline_path(
        text=normalized,
        width=width,
        height=height,
        font_size=float(font_size),
        font_family=font_family,
        align=int(align),
        rotate=int(rotate or 0),
    )
    if path.isEmpty():
        raise RuntimeError("입력 문구의 글자 윤곽선을 만들 수 없습니다.")

    color = tuple(text_color or (0, 0, 0))[:3]
    red, green, blue = (max(0.0, min(1.0, float(v))) for v in color)
    alpha = max(0.0, min(1.0, float(opacity)))
    commands = [
        "q",
        "/GS0 gs",
        f"{_fmt(red)} {_fmt(green)} {_fmt(blue)} rg",
        *_path_commands(path),
        "f*",
        "Q",
    ]
    stream = ("\n".join(commands) + "\n").encode("ascii")
    ap_xref = _appearance_xref(annot)
    doc.xref_set_key(ap_xref, "Type", "/XObject")
    doc.xref_set_key(ap_xref, "Subtype", "/Form")
    doc.xref_set_key(ap_xref, "BBox", f"[0 0 {_fmt(width)} {_fmt(height)}]")
    doc.xref_set_key(ap_xref, "Matrix", "[1 0 0 1 0 0]")
    doc.xref_set_key(
        ap_xref,
        "Resources",
        f"<< /ExtGState << /GS0 << /Type /ExtGState /ca {_fmt(alpha)} /CA {_fmt(alpha)} >> >> >>",
    )
    doc.update_stream(ap_xref, stream, compress=True)
    return True


def appearance_has_visible_pixels(annot) -> bool:
    """Return True only when the active AP paints at least one visible pixel."""
    try:
        pix = annot.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=True)
        samples = bytes(pix.samples)
        if not samples:
            return False
        channels = max(1, int(pix.n))
        if channels >= 4:
            return any(samples[index] for index in range(3, len(samples), channels))
        return any(samples)
    except Exception:
        return False


__all__ = [
    "OUTLINE_APPEARANCE_ID",
    "build_outline_path",
    "install_outline_text_appearance",
    "appearance_has_visible_pixels",
]
