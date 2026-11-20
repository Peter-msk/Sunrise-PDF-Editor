from __future__ import annotations

from ._imports import *
from ._constants import *
from ._documents import PdfWorkDocument

def is_standard_pdf_guarded(work_doc: object | None) -> bool:
    """Return True when ordinary-PDF protection must win over fast paths.

    This is intentionally a *hard* guard: when ``standard_pdf_guard`` is true,
    worker/viewport/native fast paths must not run even if a stale
    ``onmap_mode`` or ``heavy_layer_mode`` flag remains during async scan
    recovery.  That prevents over-optimization from leaking into reports,
    manuals, scanned PDFs, and non-OnMap drawings.
    """
    if work_doc is None:
        return False
    return bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED and getattr(work_doc, "standard_pdf_guard", False))


def has_onmap_or_heavy_flags(work_doc: object | None) -> bool:
    """Return whether the document currently carries On-Map/heavy flags."""
    if work_doc is None:
        return False
    return bool(getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False))


def is_onmap_or_heavy_confirmed(work_doc: object | None) -> bool:
    """Return whether On-Map/heavy optimized behavior is allowed for the doc."""
    if work_doc is None:
        return False
    if is_standard_pdf_guarded(work_doc):
        return False
    return has_onmap_or_heavy_flags(work_doc)


def is_onmap_document(work_doc: object | None) -> bool:
    """Return True for On-Map behavior after applying the standard PDF guard."""
    if work_doc is None or is_standard_pdf_guarded(work_doc):
        return False
    return bool(getattr(work_doc, "onmap_mode", False))


def is_heavy_layer_document(work_doc: object | None) -> bool:
    """Return True for heavy-layer behavior after applying the standard PDF guard."""
    if work_doc is None or is_standard_pdf_guarded(work_doc):
        return False
    return bool(getattr(work_doc, "heavy_layer_mode", False))


def is_viewport_tile_allowed(work_doc: object | None) -> bool:
    """Doc-level permission for viewport tile rendering.

    Callers may still add UI/runtime checks such as page count, worker presence,
    or global feature flags.  This helper only answers whether the document type
    is allowed to use the On-Map viewport path.
    """
    if not is_onmap_or_heavy_confirmed(work_doc):
        return False
    return bool(getattr(work_doc, "viewport_render_enabled", True))


def is_native_worker_allowed(work_doc: object | None) -> bool:
    """Doc-level permission for Native/Python worker tile rendering."""
    if not is_onmap_or_heavy_confirmed(work_doc):
        return False
    return not bool(getattr(work_doc, "_worker_render_failed", False))


def pdf_fast_path_label(work_doc: object | None) -> str:
    """Human-readable label for guarded On-Map/heavy UI messages."""
    return "온맵" if is_onmap_document(work_doc) else "대용량 레이어 PDF"


def onmap_fast_mode_status(work_doc: object | None) -> tuple[str, str]:
    """Return a UI-safe On-Map fast-mode status pair: (state, message).

    Atlas uses the guarded auto policy: only eligible On-Map documents
    pass per-file structure and pixel self-validation before activation. This helper keeps
    layer-panel and statusbar text consistent without querying PDF internals.
    """
    if work_doc is None or not is_onmap_document(work_doc):
        return "not_onmap", "온맵 고속 모드: 해당 없음"
    if not bool(ONMAP_LAYER_ATLAS_ENABLED):
        return "disabled", "온맵 고속 모드: 꺼짐"
    status = str(getattr(work_doc, "layer_atlas_status", "unknown") or "unknown").lower()
    reason = str(getattr(work_doc, "layer_atlas_reason", "") or "").strip()
    page_map = list(getattr(work_doc, "layer_atlas_page_map", []) or [])
    if status == "ready":
        count_text = f" / segment {len(page_map)}개" if page_map else ""
        return "ready", f"온맵 고속 모드: 사용 중{count_text}"
    if status == "building":
        return "building", "온맵 고속 모드: 준비 중"
    if status == "unsupported":
        suffix = f" / 사유: {reason}" if reason else ""
        return "unsupported", f"온맵 고속 모드: 폴백됨{suffix}"
    return "unknown", "온맵 고속 모드: 준비 대기"


def onmap_fast_mode_status_text(work_doc: object | None) -> str:
    return onmap_fast_mode_status(work_doc)[1]

__all__ = [name for name in globals() if not name.startswith('_')]
