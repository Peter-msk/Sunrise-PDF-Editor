from __future__ import annotations

import base64
import json
from typing import Any

import fitz

VECTOR_AP_KEY = "SunriseInsertAP"
VECTOR_META_KEY = "SunriseInsertMeta"
VECTOR_AP_NAME = "/VectorTextV1"
VECTOR_ENGINE_ID = "vector-text-v1"

def encode_vector_metadata(metadata: dict[str, Any]) -> str:
    raw = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")

def decode_vector_metadata(encoded: str | None) -> dict[str, Any]:
    if not encoded:
        return {}
    try:
        raw = base64.urlsafe_b64decode(str(encoded).encode("ascii"))
        value = json.loads(raw.decode("utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}

def set_vector_annotation_metadata(doc: fitz.Document, annot_xref: int, metadata: dict[str, Any]) -> None:
    payload = dict(metadata or {})
    payload["engine"] = VECTOR_ENGINE_ID
    doc.xref_set_key(int(annot_xref), VECTOR_AP_KEY, VECTOR_AP_NAME)
    doc.xref_set_key(int(annot_xref), VECTOR_META_KEY, f"({encode_vector_metadata(payload)})")

def get_vector_annotation_metadata(annot) -> dict[str, Any]:
    try:
        page = annot.parent
        doc = page.parent
        kind, encoded = doc.xref_get_key(int(annot.xref), VECTOR_META_KEY)
        if kind != "string":
            return {}
        return decode_vector_metadata(encoded)
    except Exception:
        return {}

def is_vector_text_annotation(annot) -> bool:
    try:
        page = annot.parent
        doc = page.parent
        kind, value = doc.xref_get_key(int(annot.xref), VECTOR_AP_KEY)
        if kind == "name" and value == VECTOR_AP_NAME:
            return True
    except Exception:
        pass
    return get_vector_annotation_metadata(annot).get("engine") == VECTOR_ENGINE_ID


__all__ = [
    "VECTOR_ENGINE_ID", "set_vector_annotation_metadata",
    "get_vector_annotation_metadata", "is_vector_text_annotation",
]
