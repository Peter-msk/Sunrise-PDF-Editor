from __future__ import annotations

"""Pure policy for validated On-Map layer-atlas lifecycle."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AtlasEligibility:
    eligible: bool
    mode: str
    reason: str
    start_delay_ms: int


def evaluate_atlas_eligibility(
    *,
    enabled_mode: str,
    confirmed_onmap: bool,
    vector_ocg_heavy: bool,
    page_count: int,
    layer_count: int,
    secure_direct: bool,
) -> AtlasEligibility:
    mode = str(enabled_mode or "auto").strip().lower()
    if mode in {"0", "off", "false", "disabled", "none"}:
        return AtlasEligibility(False, "off", "disabled_by_policy", 0)
    if secure_direct:
        return AtlasEligibility(False, mode, "secure_memory_only", 0)
    if not confirmed_onmap:
        return AtlasEligibility(False, mode, "not_confirmed_onmap", 0)
    if int(page_count or 0) != 1:
        return AtlasEligibility(False, mode, "single_page_only", 0)
    if int(layer_count or 0) < 5:
        return AtlasEligibility(False, mode, "insufficient_ocg_layers", 0)
    if mode in {"1", "on", "true", "force", "experimental"}:
        return AtlasEligibility(True, "forced", "explicit_enable", 1200)
    # Auto mode is intentionally narrower.  The expensive atlas build is useful
    # for the supplied 11-layer vector-heavy map, but should not run for ordinary
    # small layered reports.
    if vector_ocg_heavy and int(layer_count or 0) >= 8:
        return AtlasEligibility(True, "visible_region_auto", "vector_ocg_heavy", 2200)
    return AtlasEligibility(False, "auto", "auto_threshold_not_met", 0)


def atlas_build_can_start(
    *,
    worker_inflight: bool,
    continuous_zoom_active: bool,
    preview_dirty: bool,
    current_tile_available: bool,
) -> bool:
    """Do not let atlas preparation compete with the first interactive tile."""
    return bool(
        current_tile_available
        and not worker_inflight
        and not continuous_zoom_active
        and not preview_dirty
    )
