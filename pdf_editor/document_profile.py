from __future__ import annotations

import hashlib
import re
from typing import Any

try:
    import fitz  # PyMuPDF
except Exception:  # pragma: no cover - imported in the main app environment
    fitz = None  # type: ignore[assignment]

from .config_env import (
    STANDARD_PDF_REGRESSION_GUARD_ENABLED,
    PDF_PROFILE_PAGE_SAMPLE_LIMIT,
    PDF_PROFILE_LARGE_CANVAS_MAX_PAGES,
    PDF_PROFILE_LARGE_CANVAS_MIN_EDGE_PT,
    PDF_PROFILE_LARGE_CANVAS_MIN_AREA_PT2,
    ONMAP_LAZY_LAYER_SCAN_MIN_BYTES,
)

# ---------------------------------------------------------------------------
# Document-profile classification boundary
# ---------------------------------------------------------------------------
# Keep these symbolic strings in one lightweight module so the standard PDF guard
# and On-Map/heavy-layer fast path cannot drift across common.py/onmap_ops.py.
PDF_PROFILE_STANDARD = "standard"
PDF_PROFILE_LARGE_STANDARD = "large_standard"
PDF_PROFILE_ONMAP_CANDIDATE = "onmap_candidate"
PDF_PROFILE_DRAWING_CANDIDATE = "drawing_candidate"
PDF_PROFILE_ONMAP = "onmap"
PDF_PROFILE_HEAVY_LAYERED = "heavy_layered"

PDF_PROFILE_STANDARD_SET = {PDF_PROFILE_STANDARD, PDF_PROFILE_LARGE_STANDARD}
PDF_PROFILE_CANDIDATE_SET = {PDF_PROFILE_ONMAP_CANDIDATE, PDF_PROFILE_DRAWING_CANDIDATE}
PDF_PROFILE_FAST_PATH_SET = {PDF_PROFILE_ONMAP, PDF_PROFILE_HEAVY_LAYERED}

ONMAP_LAYER_HINTS = (
    "기본",
    "항공영상",
    "구역",
    "수계",
    "식생",
    "지형",
    "건물",
    "교통",
    "명칭",
    "경계",
    "도곽",
)


def normalize_profile_layer_name(value: str) -> str:
    """Normalize OCG layer names for On-Map hint matching."""
    return re.sub(r"\s+", "", str(value or "").strip().lower())


def likely_onmap_filename(file_name: str | None) -> bool:
    """Cheap filename-level On-Map signal used before OCG scanning."""
    name_l = str(file_name or "").lower()
    return ("온맵" in name_l) or ("onmap" in name_l)


def pdf_profile_page_metrics_from_doc(pdf_doc: Any | None) -> dict[str, object]:
    """Return cheap page geometry metrics used by the standard-PDF guard.

    The function intentionally samples only a few pages. It must stay safe to run
    during file-open and async OCG scan; detailed page analysis belongs to a later
    diagnostic tool, not the hot path.
    """
    metrics: dict[str, object] = {
        "page_count": 0,
        "sampled_pages": 0,
        "max_width_pt": 0.0,
        "max_height_pt": 0.0,
        "max_edge_pt": 0.0,
        "max_area_pt2": 0.0,
        "large_canvas": False,
    }
    try:
        if pdf_doc is None:
            return metrics
        page_count = int(getattr(pdf_doc, "page_count", 0) or 0)
        metrics["page_count"] = page_count
        limit = max(1, min(page_count, int(PDF_PROFILE_PAGE_SAMPLE_LIMIT)))
        for idx in range(limit):
            try:
                page = pdf_doc.load_page(idx)
                rect = page.rect
                w = float(abs(rect.width))
                h = float(abs(rect.height))
                area = max(0.0, w * h)
                metrics["max_width_pt"] = max(float(metrics.get("max_width_pt", 0.0) or 0.0), w)
                metrics["max_height_pt"] = max(float(metrics.get("max_height_pt", 0.0) or 0.0), h)
                metrics["max_edge_pt"] = max(float(metrics.get("max_edge_pt", 0.0) or 0.0), w, h)
                metrics["max_area_pt2"] = max(float(metrics.get("max_area_pt2", 0.0) or 0.0), area)
                metrics["sampled_pages"] = int(metrics.get("sampled_pages", 0) or 0) + 1
            except Exception:
                continue
        large_canvas = bool(
            page_count > 0
            and page_count <= int(PDF_PROFILE_LARGE_CANVAS_MAX_PAGES)
            and (
                float(metrics.get("max_edge_pt", 0.0) or 0.0) >= float(PDF_PROFILE_LARGE_CANVAS_MIN_EDGE_PT)
                or float(metrics.get("max_area_pt2", 0.0) or 0.0) >= float(PDF_PROFILE_LARGE_CANVAS_MIN_AREA_PT2)
            )
        )
        metrics["large_canvas"] = large_canvas
    except Exception:
        pass
    return metrics


def pdf_profile_reason(size_bytes: int, metrics: dict[str, object], extra: str = "") -> str:
    """Build a compact trace reason for profile assignment logs."""
    try:
        mb = float(size_bytes or 0) / 1024.0 / 1024.0
        reason = (
            f"size={mb:.1f}MB;"
            f"pages={int(metrics.get('page_count', 0) or 0)};"
            f"max_edge_pt={float(metrics.get('max_edge_pt', 0.0) or 0.0):.0f};"
            f"max_area_pt2={float(metrics.get('max_area_pt2', 0.0) or 0.0):.0f};"
            f"large_canvas={bool(metrics.get('large_canvas', False))}"
        )
        return f"{reason};{extra}" if extra else reason
    except Exception:
        return str(extra or "profile-metrics-unavailable")


def initial_document_profile(
    pdf_doc: Any | None,
    size_bytes: int,
    likely_onmap: bool,
    *,
    standard_guard_enabled: bool | None = None,
    lazy_scan_min_bytes: int | None = None,
) -> tuple[str, bool, dict[str, object], str]:
    """Classify a PDF before OCG scan using cheap filename + page geometry signals."""
    try:
        metrics = pdf_profile_page_metrics_from_doc(pdf_doc)
        large_canvas = bool(metrics.get("large_canvas", False))
        guard_enabled = bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED if standard_guard_enabled is None else standard_guard_enabled)
        min_bytes = int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES if lazy_scan_min_bytes is None else lazy_scan_min_bytes)
        if likely_onmap:
            profile = PDF_PROFILE_ONMAP_CANDIDATE
            guard = False
            extra = "filename_onmap_candidate"
        elif int(size_bytes or 0) >= min_bytes and large_canvas:
            profile = PDF_PROFILE_DRAWING_CANDIDATE
            guard = False
            extra = "large_canvas_candidate"
        elif int(size_bytes or 0) >= min_bytes:
            profile = PDF_PROFILE_LARGE_STANDARD
            guard = guard_enabled
            extra = "large_file_standard_guard"
        else:
            profile = PDF_PROFILE_STANDARD
            guard = guard_enabled
            extra = "standard_size"
        return profile, bool(guard), metrics, pdf_profile_reason(int(size_bytes or 0), metrics, extra)
    except Exception as exc:
        return PDF_PROFILE_STANDARD, bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED), {}, f"profile_failed:{exc}"


def classify_layer_scan_result(
    pdf_doc: Any | None,
    configs: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None,
    size_bytes: int,
    likely_onmap: bool,
    *,
    heavy_layer_force_count_threshold: int,
    heavy_layer_count_threshold: int,
    heavy_layer_file_bytes: int,
    reason_suffix: str = "worker_scan",
) -> dict[str, object]:
    """Classify a PDF after OCG layer scan.

    This is the authoritative R3 post-scan classifier.  It returns only
    serializable fields so it can be used by both GUI-thread and QThread scan
    paths without importing GUI classes.
    """
    cfgs = [dict(x) for x in list(configs or [])]
    metrics = pdf_profile_page_metrics_from_doc(pdf_doc)
    large_canvas = bool(metrics.get("large_canvas", False))
    onmap_names = {normalize_profile_layer_name(v) for v in ONMAP_LAYER_HINTS}
    layer_names = {normalize_profile_layer_name(str(cfg.get("text", ""))) for cfg in cfgs}
    hit_count = len(layer_names & onmap_names)
    layer_count = len(cfgs)
    is_onmap = bool(likely_onmap or (hit_count >= 5))
    is_heavy = bool(
        (not is_onmap)
        and (
            layer_count >= int(heavy_layer_force_count_threshold)
            or (
                layer_count >= int(heavy_layer_count_threshold)
                and (int(size_bytes or 0) >= int(heavy_layer_file_bytes) or large_canvas)
            )
        )
    )
    if is_onmap:
        profile = PDF_PROFILE_ONMAP
    elif is_heavy:
        profile = PDF_PROFILE_HEAVY_LAYERED
    elif large_canvas and int(size_bytes or 0) >= int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES):
        profile = PDF_PROFILE_DRAWING_CANDIDATE
    elif int(size_bytes or 0) >= int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES):
        profile = PDF_PROFILE_LARGE_STANDARD
    else:
        profile = PDF_PROFILE_STANDARD
    standard_guard = bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED and not (is_onmap or is_heavy))
    reason = pdf_profile_reason(int(size_bytes or 0), metrics, f"layers={layer_count};onmap_hits={hit_count};{reason_suffix}")
    payload = []
    for cfg in cfgs:
        try:
            number = int(cfg.get("number", -1))
        except Exception:
            number = -1
        payload.append(f"{number}:{cfg.get('text')}:{cfg.get('on')}:{cfg.get('locked')}")
    state_hash = hashlib.sha256("|".join(payload).encode("utf-8", errors="ignore")).hexdigest()[:16] if cfgs else "no-layers"
    return {
        "configs": cfgs,
        "layer_count": int(layer_count),
        "onmap_mode": bool(is_onmap),
        "heavy_layer_mode": bool(is_heavy),
        "document_profile": str(profile),
        "document_profile_reason": str(reason),
        "standard_pdf_guard": bool(standard_guard),
        "profile_metrics": dict(metrics),
        "layer_state_hash": str(state_hash),
        "hit_count": int(hit_count),
    }


def profile_from_scan_flags(size_bytes: int, metrics: dict[str, object], onmap_mode: bool, heavy_layer_mode: bool) -> str:
    """Return the post-scan profile from confirmed flags + cheap metrics."""
    if bool(onmap_mode):
        return PDF_PROFILE_ONMAP
    if bool(heavy_layer_mode):
        return PDF_PROFILE_HEAVY_LAYERED
    if int(size_bytes or 0) >= int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES):
        return PDF_PROFILE_DRAWING_CANDIDATE if bool(metrics.get("large_canvas", False)) else PDF_PROFILE_LARGE_STANDARD
    return PDF_PROFILE_STANDARD
