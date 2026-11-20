"""Page search geometry consistent with the advanced-search text predicates.

PyMuPDF page.search_for is case-insensitive and may return a substring inside a
longer word. For strict searches, the first search_for rectangle therefore may
point at *different text* from the accepted regex match. Preserve the fast
native path for the default case-insensitive substring search; reconstruct
character rectangles only for case-sensitive or exact-match searches.
"""
from __future__ import annotations

import re
import math
import fitz


def matching_text_rectangles(
    page: fitz.Page, term: str, *, case_sensitive: bool, exact: bool,
    textpage: fitz.TextPage | None = None,
) -> list[fitz.Rect]:
    if not term:
        return []
    if not case_sensitive and not exact:
        return list(page.search_for(term, textpage=textpage) or [])

    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.escape(term)
    if exact and re.fullmatch(r"[A-Za-z0-9_ -]+", term):
        pattern = r"(?<!\w)" + pattern + r"(?!\w)"
    matcher = re.compile(pattern, flags)

    # Each character has its own bounding rectangle.  Retain line boundaries
    # so a multi-line match never highlights unrelated text between the lines.
    characters: list[str] = []
    locations: list[tuple[int, fitz.Rect] | None] = []
    line_number = 0
    raw = page.get_text("rawdict", textpage=textpage)
    for block in raw.get("blocks", ()):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", ()):
            for span in line.get("spans", ()):
                for char in span.get("chars", ()):
                    glyph = str(char.get("c", ""))
                    box = fitz.Rect(char.get("bbox", (0, 0, 0, 0)))
                    if not glyph:
                        continue
                    for character in glyph:
                        characters.append(character)
                        locations.append((line_number, box))
            characters.append("\n")
            locations.append(None)
            line_number += 1
    text = "".join(characters)
    result: list[fitz.Rect] = []
    for match in matcher.finditer(text):
        per_line: dict[int, fitz.Rect] = {}
        for position in range(match.start(), match.end()):
            value = locations[position]
            if value is None:
                continue
            line_id, rect = value
            if rect.is_empty or not all(math.isfinite(v) for v in rect):
                continue
            if line_id in per_line:
                per_line[line_id] |= rect
            else:
                per_line[line_id] = fitz.Rect(rect)
        result.extend(per_line.values())
    return result
