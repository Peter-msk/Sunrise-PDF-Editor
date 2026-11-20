from __future__ import annotations

import sys
from pathlib import Path

from ..config_env import explicit_native_render_host_path

def _find_native_render_host() -> str:
    """Locate SunriseRenderHost.exe when bundled with the application."""
    explicit = explicit_native_render_host_path()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    try:
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
        else:
            base = Path(__file__).resolve().parents[1]
        candidates.extend([
            base / "SunriseRenderHost.exe",
            base / "render_host" / "SunriseRenderHost.exe",
            base / "native" / "SunriseRenderHost.exe",
            base / "native" / "SunriseRenderHost" / "SunriseRenderHost.exe",
            Path.cwd() / "native" / "SunriseRenderHost" / "bin" / "SunriseRenderHost.exe",
            Path.cwd() / "tools" / "SunriseRenderHost.exe",
        ])
    except Exception:
        pass
    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate)
        except Exception:
            continue
    return ""
