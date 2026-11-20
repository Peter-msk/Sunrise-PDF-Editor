from __future__ import annotations

"""Pure policy for automatic On-Map layer preview commits.

The UI may emit several checkbox changes in quick succession.  This module
keeps the decision separate from Qt so the release gate can verify that layer
changes are automatically reflected without returning to the old one-click /
one-render storm that caused Windows "Not Responding" states.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class OnMapAutoLayerDecision:
    enabled: bool
    delay_ms: int
    mode: str
    reason: str


def _bounded_delay(value: int, *, minimum: int = 180, maximum: int = 3000) -> int:
    return max(int(minimum), min(int(maximum), int(value)))


def decide_onmap_auto_layer_preview(
    *,
    enabled: bool,
    confirmed_heavy: bool,
    atlas_enabled: bool,
    atlas_status: str,
    default_delay_ms: int,
    atlas_ready_delay_ms: int,
    atlas_building_delay_ms: int,
    fallback_delay_ms: int,
    requested_delay_ms: int | None = None,
) -> OnMapAutoLayerDecision:
    """Return the safe debounce policy for one layer transaction.

    ``requested_delay_ms`` is used by retry paths.  Normal checkbox activity is
    coalesced by restarting the per-document single-shot timer, so the final
    layer state produces one commit and one current-viewport render.
    """

    if not bool(enabled):
        return OnMapAutoLayerDecision(False, 0, "manual", "disabled_by_policy")
    if not bool(confirmed_heavy):
        return OnMapAutoLayerDecision(False, 0, "manual", "not_onmap_or_heavy")
    if requested_delay_ms is not None:
        return OnMapAutoLayerDecision(
            True,
            _bounded_delay(int(requested_delay_ms)),
            "retry",
            "explicit_retry_delay",
        )

    status = str(atlas_status or "unknown").strip().lower()
    if bool(atlas_enabled) and status == "ready":
        return OnMapAutoLayerDecision(
            True,
            _bounded_delay(int(atlas_ready_delay_ms), maximum=1500),
            "atlas_ready",
            "validated_atlas_ready",
        )
    if bool(atlas_enabled) and status in {"queued", "building"}:
        return OnMapAutoLayerDecision(
            True,
            _bounded_delay(int(atlas_building_delay_ms), minimum=250, maximum=2500),
            "atlas_building",
            "atlas_preparation_in_progress",
        )
    if bool(atlas_enabled) and status in {"unsupported", "failed"}:
        return OnMapAutoLayerDecision(
            True,
            _bounded_delay(int(fallback_delay_ms), minimum=300),
            "native_fallback",
            "atlas_unavailable_native_snapshot_path",
        )
    return OnMapAutoLayerDecision(
        True,
        _bounded_delay(int(default_delay_ms), minimum=220),
        "native_default",
        "native_snapshot_or_atlas_pending",
    )


__all__ = ["OnMapAutoLayerDecision", "decide_onmap_auto_layer_preview"]
