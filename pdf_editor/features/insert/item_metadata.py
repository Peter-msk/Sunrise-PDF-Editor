from __future__ import annotations

"""Persistent PDF metadata for editable Sunrise insert items.

The data is stored on annotations as base64-encoded JSON in custom PDF keys.
It survives save/reopen without changing page /Contents streams.
"""

import base64
import json
from typing import Any

import fitz

INSERT_ITEM_META_KEY = "SunriseInsertItemMeta"
TABLE_MODEL_META_KEY = "SunriseTableModel"
INSERT_META_SCHEMA = 1
TABLE_META_SCHEMA = 1


def _encode(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        raw = base64.urlsafe_b64decode(str(value).encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _set_dict_key(doc: fitz.Document, xref: int, key: str, payload: dict[str, Any]) -> None:
    doc.xref_set_key(int(xref), key, f"({_encode(payload)})")


def _get_dict_key(annot, key: str) -> dict[str, Any]:
    try:
        doc = annot.parent.parent
        kind, value = doc.xref_get_key(int(annot.xref), key)
        if kind != "string":
            return {}
        return _decode(value)
    except Exception:
        return {}


def set_insert_item_metadata(annot, metadata: dict[str, Any]) -> None:
    payload = dict(metadata or {})
    payload["schema"] = INSERT_META_SCHEMA
    _set_dict_key(annot.parent.parent, int(annot.xref), INSERT_ITEM_META_KEY, payload)


def get_insert_item_metadata(annot) -> dict[str, Any]:
    return _get_dict_key(annot, INSERT_ITEM_META_KEY)


def infer_insert_kind(subject: str | None) -> str:
    value = str(subject or "")
    if value.startswith("SunrisePDFEditorInsert:"):
        parts = value.split(":")
        if len(parts) >= 2:
            return parts[1]
    if value.startswith("PDFEditorTable:"):
        return "Table"
    return ""


def _json_color(value) -> list[float]:
    try:
        return [float(v) for v in tuple(value or (0, 0, 0))[:3]]
    except Exception:
        return [0.0, 0.0, 0.0]


def serialize_table_model(subject: str, model: dict[str, Any]) -> dict[str, Any]:
    rect = fitz.Rect(model.get("display_rect") or (0, 0, 1, 1))
    rows = max(1, int(model.get("rows") or 1))
    cols = max(1, int(model.get("cols") or 1))
    cells: list[list[str]] = []
    source = model.get("cell_texts") or []
    for r in range(rows):
        row: list[str] = []
        for c in range(cols):
            value = ""
            if r < len(source) and c < len(source[r]):
                value = str(source[r][c]).replace("\r\n", "\n").replace("\r", "\n")
            row.append(value)
        cells.append(row)
    return {
        "schema": TABLE_META_SCHEMA,
        "subject": str(subject),
        "rows": rows,
        "cols": cols,
        "cell_texts": cells,
        "font_size": float(model.get("font_size") or 9.0),
        "font_family": str(model.get("font_family") or "Malgun Gothic"),
        "text_color": _json_color(model.get("text_color")),
        "line_width": float(model.get("line_width") or 0.7),
        "show_vertical_lines": bool(model.get("show_vertical_lines", True)),
        "show_horizontal_lines": bool(model.get("show_horizontal_lines", True)),
        "display_rect": [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)],
        "width": float(model.get("width") or rect.width),
        "height": float(model.get("height") or rect.height),
        "top_margin": float(model.get("top_margin") or rect.y0),
        "right_margin": float(model.get("right_margin") or 0.0),
    }


def deserialize_table_model(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or not payload:
        return {}
    try:
        rect_values = payload.get("display_rect") or [0, 0, 1, 1]
        rect = fitz.Rect(rect_values)
        rows = max(1, int(payload.get("rows") or 1))
        cols = max(1, int(payload.get("cols") or 1))
        return {
            "rows": rows,
            "cols": cols,
            "cell_texts": [
                [str(value).replace("\r\n", "\n").replace("\r", "\n") for value in row]
                for row in (payload.get("cell_texts") or [])
            ],
            "font_size": float(payload.get("font_size") or 9.0),
            "font_family": str(payload.get("font_family") or "Malgun Gothic"),
            "text_color": tuple(float(v) for v in (payload.get("text_color") or (0, 0, 0))[:3]),
            "line_width": float(payload.get("line_width") or 0.7),
            "show_vertical_lines": bool(payload.get("show_vertical_lines", True)),
            "show_horizontal_lines": bool(payload.get("show_horizontal_lines", True)),
            "display_rect": rect,
            "width": float(payload.get("width") or rect.width),
            "height": float(payload.get("height") or rect.height),
            "top_margin": float(payload.get("top_margin") or rect.y0),
            "right_margin": float(payload.get("right_margin") or 0.0),
        }
    except Exception:
        return {}


def set_table_model_metadata(annot, subject: str, model: dict[str, Any]) -> None:
    _set_dict_key(
        annot.parent.parent,
        int(annot.xref),
        TABLE_MODEL_META_KEY,
        serialize_table_model(subject, model),
    )


def get_table_model_metadata(annot) -> dict[str, Any]:
    return deserialize_table_model(_get_dict_key(annot, TABLE_MODEL_META_KEY))


__all__ = [
    "INSERT_ITEM_META_KEY",
    "TABLE_MODEL_META_KEY",
    "set_insert_item_metadata",
    "get_insert_item_metadata",
    "infer_insert_kind",
    "serialize_table_model",
    "deserialize_table_model",
    "set_table_model_metadata",
    "get_table_model_metadata",
]
