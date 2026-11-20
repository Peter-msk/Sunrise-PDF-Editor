from __future__ import annotations

"""Embedded-font vector appearance engine for editor-owned annotations."""

from typing import Any

import fitz

from .vector_text_font import (
    _base14_font_name, _vertical_text_inset, estimate_text_rect,
    normalize_insert_text, resolve_insert_font_file,
)
from .vector_text_metadata import (
    VECTOR_ENGINE_ID, get_vector_annotation_metadata,
    is_vector_text_annotation, set_vector_annotation_metadata,
)
from .vector_text_outline import (
    OUTLINE_APPEARANCE_ID, appearance_has_visible_pixels,
    install_outline_text_appearance,
)

def _appearance_rotation_for_page(page: fitz.Page, semantic_rotation: int) -> int:
    """Map semantic rotation to AP rotation after compensating page /Rotate."""
    try:
        page_rotation = int(page.rotation or 0) % 360
    except Exception:
        page_rotation = 0
    return (int(semantic_rotation or 0) - page_rotation) % 360

def _make_source_page(
    rect: fitz.Rect,
    text: str,
    font_size: float,
    text_color,
    align: int,
    opacity: float,
    font_family: str | None,
    rotate: int,
) -> tuple[fitz.Document, fitz.Page]:
    width = max(1.0, float(rect.width))
    height = max(1.0, float(rect.height))
    source_doc = fitz.open()
    source_page = source_doc.new_page(width=width, height=height)
    normalized = normalize_insert_text(text)
    font_path = resolve_insert_font_file(font_family, normalized)
    inset_y = _vertical_text_inset(normalized, font_size, height, rotate)
    textbox = fitz.Rect(1.0, inset_y, max(1.0, width - 1.0), max(inset_y + 1.0, height - 1.0))

    kwargs: dict[str, Any] = {
        "fontsize": float(font_size),
        "color": tuple(text_color or (0, 0, 0)),
        "align": int(align),
        "overlay": True,
        "fill_opacity": max(0.0, min(1.0, float(opacity))),
        "stroke_opacity": max(0.0, min(1.0, float(opacity))),
        "rotate": int(rotate or 0) % 360,
    }
    if font_path is not None:
        kwargs["fontname"] = "SunriseInsertFont"
        kwargs["fontfile"] = str(font_path)
    else:
        kwargs["fontname"] = _base14_font_name(font_family)

    source_page.insert_textbox(textbox, normalized, **kwargs)
    return source_doc, source_page

def _graft_source_page_as_form(target_page: fitz.Page, source_page: fitz.Page) -> int:
    """Graft a source page as a Form XObject without touching page /Contents."""
    required = ("Graftmap", "JM_xobject_from_page", "mupdf")
    if not all(hasattr(fitz, name) for name in required):
        raise RuntimeError("현재 PyMuPDF에는 vector appearance graft API가 없습니다.")
    target_doc = target_page.parent
    graft_map = fitz.Graftmap(target_doc)
    pdfout = target_page._pdf_page().doc()  # PyMuPDF low-level target PDF handle
    xobject = fitz.JM_xobject_from_page(pdfout, source_page, 0, graft_map.this)
    xref = int(fitz.mupdf.pdf_to_num(xobject))
    if xref <= 0:
        raise RuntimeError("vector appearance Form XObject 생성에 실패했습니다.")
    return xref

def refresh_vector_text_appearances(page: fitz.Page) -> int:
    """Rebuild editor vector-text APs after PyMuPDF annotation regeneration."""
    records: list[tuple[int, str, dict[str, Any]]] = []
    annot = page.first_annot
    while annot is not None:
        metadata = get_vector_annotation_metadata(annot)
        if metadata.get("engine") == VECTOR_ENGINE_ID:
            info = annot.info or {}
            records.append((int(annot.xref), str(info.get("content") or ""), dict(metadata)))
        annot = annot.next

    refreshed = 0
    failures: list[str] = []
    for annot_xref, content, metadata in records:
        try:
            current = page.load_annot(int(annot_xref))
            install_vector_text_appearance(
                current,
                text=content,
                font_size=float(metadata.get("font_size") or 12.0),
                text_color=tuple(metadata.get("text_color") or (0, 0, 0)),
                align=int(metadata.get("align") if metadata.get("align") is not None else 0),
                opacity=float(metadata.get("opacity") if metadata.get("opacity") is not None else 1.0),
                font_family=str(metadata.get("font_family") or "Malgun Gothic"),
                rotate=int(metadata.get("rotate") or 0),
            )
            refreshed += 1
        except Exception as exc:
            failures.append(f"xref={annot_xref}: {exc}")
    if failures:
        raise RuntimeError("vector text appearance refresh failed: " + "; ".join(failures))
    return refreshed

def install_vector_text_appearance(
    annot,
    *,
    text: str,
    font_size: float,
    text_color,
    align: int,
    opacity: float,
    font_family: str | None,
    rotate: int,
    metadata_extra: dict[str, Any] | None = None,
) -> bool:
    """Install an outline AP with fallback; success means active AP rendered visible pixels."""
    normalized = normalize_insert_text(text)
    page = annot.parent
    doc = page.parent
    rect = fitz.Rect(annot.rect)
    semantic_rotation = int(rotate or 0) % 360
    appearance_rotation = _appearance_rotation_for_page(page, semantic_rotation)
    installed_mode = ""
    outline_error: Exception | None = None

    try:
        install_outline_text_appearance(
            annot,
            text=normalized,
            font_size=float(font_size),
            text_color=text_color,
            align=int(align),
            opacity=float(opacity),
            font_family=font_family,
            rotate=appearance_rotation,
        )
        installed_mode = OUTLINE_APPEARANCE_ID
    except Exception as exc:
        outline_error = exc

    if not installed_mode:
        source_doc: fitz.Document | None = None
        try:
            source_doc, source_page = _make_source_page(
                rect,
                normalized,
                float(font_size),
                text_color,
                int(align),
                float(opacity),
                font_family,
                appearance_rotation,
            )
            # A source page may be valid but contain no painted glyphs when
            # insert_textbox cannot fit the text. Never graft an empty AP.
            if not source_page.get_text("text").strip():
                raise RuntimeError("임베디드 글꼴 원본 페이지에 표시 문구가 생성되지 않았습니다.")
            appearance_xref = _graft_source_page_as_form(page, source_page)
            doc.xref_set_key(int(annot.xref), "AP", f"<</N {appearance_xref} 0 R>>")
            installed_mode = "embedded-font-form-v1"
        except Exception as graft_error:
            detail = f"outline={outline_error}; embedded={graft_error}"
            raise RuntimeError("삽입 문구 표시 스트림 생성에 실패했습니다: " + detail) from graft_error
        finally:
            if source_doc is not None:
                source_doc.close()

    metadata = get_vector_annotation_metadata(annot)
    metadata.update(
        {
            "font_size": float(font_size),
            "font_family": str(font_family or ""),
            "text_color": [float(v) for v in tuple(text_color or (0, 0, 0))[:3]],
            "align": int(align),
            "opacity": float(opacity),
            "rotate": semantic_rotation,
            "page_rotation": int(getattr(page, "rotation", 0) or 0) % 360,
            "appearance_rotation": appearance_rotation,
            "appearance_mode": installed_mode,
        }
    )
    if metadata_extra:
        metadata.update(dict(metadata_extra))
    set_vector_annotation_metadata(doc, int(annot.xref), metadata)

    current = page.load_annot(int(annot.xref))
    if current is None or not appearance_has_visible_pixels(current):
        raise RuntimeError("삽입 문구의 활성 표시 스트림이 실제 픽셀을 그리지 못했습니다.")
    return True

__all__ = [
    "VECTOR_ENGINE_ID",
    "normalize_insert_text",
    "resolve_insert_font_file",
    "estimate_text_rect",
    "install_vector_text_appearance",
    "refresh_vector_text_appearances",
    "set_vector_annotation_metadata",
    "get_vector_annotation_metadata",
    "is_vector_text_annotation",
    "appearance_has_visible_pixels",
    "_appearance_rotation_for_page",
]
