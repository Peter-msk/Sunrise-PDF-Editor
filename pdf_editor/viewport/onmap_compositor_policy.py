from __future__ import annotations

"""Pure safety gate for optional GPU tile composition.

PDF parsing remains in the native worker.  This policy controls only how an
already-rendered tile is moved/scaled in the Qt preview canvas.  Auto mode is
conservative and refuses remote/software OpenGL sessions; explicit ``on`` still
requires the Qt OpenGL widget to exist.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CompositorDecision:
    enabled: bool
    mode: str
    reason: str


def decide_compositor(
    *,
    mode: str,
    qopengl_available: bool,
    windows_runtime: bool,
    remote_session: bool,
    software_opengl: bool,
) -> CompositorDecision:
    normalized = str(mode or "off").strip().lower()
    if normalized in {"0", "off", "false", "none", "raster", "software"}:
        return CompositorDecision(False, normalized, "disabled_by_policy")
    if not qopengl_available:
        return CompositorDecision(False, normalized, "qopengl_unavailable")
    if normalized in {"1", "on", "true", "force", "opengl", "gpu"}:
        return CompositorDecision(True, "forced", "explicit_enable")
    if normalized in {"auto", "safe"}:
        if not windows_runtime:
            return CompositorDecision(False, normalized, "non_windows_runtime")
        if remote_session:
            return CompositorDecision(False, normalized, "remote_session")
        if software_opengl:
            return CompositorDecision(False, normalized, "software_opengl")
        return CompositorDecision(True, normalized, "local_windows_hardware_candidate")
    return CompositorDecision(False, normalized, "unknown_mode")
