from __future__ import annotations

import math
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import fitz

def normalize_insert_text(text: str | None) -> str:
    """Normalize platform line endings only; preserve every user-entered space."""
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")

def _normalized_family(value: str | None) -> str:
    return re.sub(r"[\s_-]+", "", str(value or "").casefold())

def _windows_font_candidates(font_family: str | None) -> list[Path]:
    font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    key = _normalized_family(font_family)
    aliases: list[str] = []

    if any(token in key for token in ("malgun", "맑은고딕")):
        aliases.extend(["malgun.ttf", "malgunbd.ttf"])
    elif any(token in key for token in ("gulim", "굴림", "dotum", "돋움")):
        aliases.extend(["gulim.ttc", "gulimche.ttc"])
    elif any(token in key for token in ("batang", "바탕", "gungsuh", "궁서")):
        aliases.extend(["batang.ttc", "batangche.ttc"])
    elif "arial" in key:
        aliases.extend(["arial.ttf", "arialuni.ttf"])
    elif any(token in key for token in ("timesnewroman", "times")):
        aliases.extend(["times.ttf", "timesbd.ttf"])
    elif any(token in key for token in ("couriernew", "courier", "mono")):
        aliases.extend(["cour.ttf", "courbd.ttf"])
    elif "calibri" in key:
        aliases.extend(["calibri.ttf", "calibrib.ttf"])
    elif "segoeui" in key:
        aliases.extend(["segoeui.ttf", "segoeuib.ttf"])

    # Preferred selection first, then Korean-safe Windows fallbacks.
    aliases.extend([
        "malgun.ttf",
        "malgunbd.ttf",
        "gulim.ttc",
        "batang.ttc",
        "arialuni.ttf",
    ])
    return [font_dir / name for name in aliases]

def _platform_font_candidates(font_family: str | None) -> list[Path]:
    if sys.platform.startswith("win"):
        return _windows_font_candidates(font_family)
    if sys.platform == "darwin":
        return [
            Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
            Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        ]
    return [
        Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
        Path("/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf"),
        Path("/usr/share/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKkr-Regular.otf"),
        Path("/usr/share/fonts/truetype/unfonts-core/UnDotum.ttf"),
    ]

def _unique_existing_paths(paths: Iterable[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        try:
            resolved = str(path.resolve())
        except Exception:
            resolved = str(path)
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        result.append(path)
    return result

def _font_supports_text(font_path: str, sample: str) -> bool:
    try:
        font = fitz.Font(fontfile=font_path)
        # Ignore whitespace/control code points; they need no visible glyph.
        codepoints = {ord(ch) for ch in sample if ch and not ch.isspace()}
        return all(bool(font.has_glyph(codepoint)) for codepoint in codepoints)
    except Exception:
        return False

def resolve_insert_font_file(font_family: str | None, text: str = "") -> Path | None:
    """Return a system font that can paint the requested text.

    The selected family is honored where a known Windows font file mapping is
    available.  If that face cannot paint the text, a Korean-capable fallback is
    chosen so mixed Hangul / Latin / punctuation spacing remains correct.
    """
    normalized = normalize_insert_text(text)
    candidates = _unique_existing_paths(_platform_font_candidates(font_family))
    for path in candidates:
        if _font_supports_text(str(path), normalized):
            return path
    return candidates[0] if candidates else None

def _base14_font_name(font_family: str | None) -> str:
    value = str(font_family or "").casefold()
    if "cour" in value or "mono" in value:
        return "cour"
    if "times" in value or "serif" in value:
        return "tiro"
    return "helv"

def _text_line_width(text: str, fontsize: float, font_path: Path | None) -> float:
    sample = text if text else " "
    if font_path is not None:
        try:
            return float(fitz.Font(fontfile=str(font_path)).text_length(sample, fontsize=fontsize))
        except Exception:
            pass
    try:
        return float(fitz.get_text_length(sample, fontname="helv", fontsize=fontsize))
    except Exception:
        total = 0.0
        for char in sample:
            if char == "\t":
                total += fontsize * 2.0
            elif char.isspace():
                total += fontsize * 0.35
            elif ord(char) > 127:
                total += fontsize
            else:
                total += fontsize * 0.56
        return total

def estimate_text_rect(
    x: float,
    y: float,
    text: str,
    fontsize: float,
    max_width: float = 320.0,
    font_family: str | None = None,
) -> fitz.Rect:
    """Estimate a textbox using the same system font used by the appearance."""
    normalized = normalize_insert_text(text)
    lines = normalized.split("\n") or [normalized]
    font_size = max(1.0, float(fontsize))
    usable_max = max(24.0, float(max_width) - 12.0)
    font_path = resolve_insert_font_file(font_family, normalized)
    widths = [_text_line_width(line, font_size, font_path) for line in lines]
    longest = max(widths or [font_size])
    visual_rows = 0
    for width in widths or [font_size]:
        visual_rows += max(1, int(math.ceil(max(width, 1.0) / usable_max)))
    width = min(float(max_width), max(36.0, longest + 12.0))
    line_height = max(font_size * 1.35, font_size + 3.0)
    height = max(font_size * 1.8, visual_rows * line_height + 8.0)
    return fitz.Rect(float(x), float(y), float(x) + width, float(y) + height)

def _vertical_text_inset(text: str, fontsize: float, box_height: float, rotate: int) -> float:
    if int(rotate or 0) % 180:
        return 0.0
    line_count = max(1, len(normalize_insert_text(text).split("\n")))
    estimated_height = line_count * max(float(fontsize) * 1.28, float(fontsize) + 2.0)
    return max(0.0, (float(box_height) - estimated_height) / 2.0)


__all__ = [
    "normalize_insert_text", "resolve_insert_font_file", "estimate_text_rect",
]
