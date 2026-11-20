from __future__ import annotations

"""Pure, bounded prefetch policy for On-Map viewport tiles.

Only one directional neighbor may be requested, and only when the interactive
queue is idle.  This prevents the 88 MB vector/OCG sample from starting four
expensive parses around the current viewport.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PrefetchDecision:
    allowed: bool
    direction: str
    reason: str


def dominant_direction(dx: int, dy: int, threshold: int = 24) -> str:
    ax, ay = abs(int(dx)), abs(int(dy))
    if max(ax, ay) < int(threshold):
        return "none"
    if ax >= ay:
        return "right" if dx > 0 else "left"
    return "down" if dy > 0 else "up"


def decide_prefetch(
    *,
    enabled: bool,
    idle_ms: int,
    current_tile_ready: bool,
    worker_inflight: bool,
    cpu_percent: float | None,
    memory_pressure: bool,
    dx: int,
    dy: int,
) -> PrefetchDecision:
    if not enabled:
        return PrefetchDecision(False, "none", "disabled")
    if idle_ms < 350:
        return PrefetchDecision(False, "none", "not_idle")
    if not current_tile_ready:
        return PrefetchDecision(False, "none", "current_tile_not_ready")
    if worker_inflight:
        return PrefetchDecision(False, "none", "interactive_worker_busy")
    if memory_pressure:
        return PrefetchDecision(False, "none", "memory_pressure")
    if cpu_percent is not None and float(cpu_percent) > 65.0:
        return PrefetchDecision(False, "none", "cpu_busy")
    direction = dominant_direction(dx, dy)
    if direction == "none":
        return PrefetchDecision(False, "none", "no_stable_direction")
    return PrefetchDecision(True, direction, "idle_single_direction")


def neighbor_tile_rect(
    tile_rect: tuple[int, int, int, int],
    direction: str,
    canvas_width: int,
    canvas_height: int,
    overlap_px: int = 96,
) -> tuple[int, int, int, int] | None:
    x0, y0, x1, y1 = (int(v) for v in tile_rect)
    width, height = max(1, x1 - x0), max(1, y1 - y0)
    overlap = max(0, min(int(overlap_px), width // 3, height // 3))
    if direction == "right":
        nx0, ny0 = x1 - overlap, y0
    elif direction == "left":
        nx0, ny0 = x0 - width + overlap, y0
    elif direction == "down":
        nx0, ny0 = x0, y1 - overlap
    elif direction == "up":
        nx0, ny0 = x0, y0 - height + overlap
    else:
        return None
    nx0 = max(0, min(max(0, int(canvas_width) - width), nx0))
    ny0 = max(0, min(max(0, int(canvas_height) - height), ny0))
    rect = (nx0, ny0, min(int(canvas_width), nx0 + width), min(int(canvas_height), ny0 + height))
    return rect if rect != (x0, y0, x1, y1) else None
