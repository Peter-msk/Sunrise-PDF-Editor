from __future__ import annotations

import sys
from pathlib import Path

from ..config_env import explicit_inprocess_render_core_path


def application_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def find_inprocess_render_core() -> str:
    explicit = explicit_inprocess_render_core_path()
    base = application_base_dir()
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    candidates.extend(
        [
            base / "SunriseRenderCore.dll",
            base / "render_core" / "SunriseRenderCore.dll",
            base / "render_host" / "SunriseRenderCore.dll",
            base / "native" / "SunriseRenderHost" / "bin" / "SunriseRenderCore.dll",
            Path.cwd() / "native" / "SunriseRenderHost" / "bin" / "SunriseRenderCore.dll",
            Path.cwd() / "prebuilt" / "render_host" / "SunriseRenderCore.dll",
        ]
    )
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return ""
