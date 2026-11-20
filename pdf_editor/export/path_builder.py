from __future__ import annotations

import re
from pathlib import Path


def build_unique_export_path(out_dir: str | Path, stem: str, suffix: str, ext: str, reserved: set[str] | None = None) -> Path:
    """Return a collision-safe output path for batch image export."""
    directory = Path(out_dir)
    safe_stem = re.sub(r"[<>:\"/\\|?*]+", "_", str(stem or "document")).strip(" ._") or "document"
    safe_suffix = str(suffix or "")
    safe_ext = ".jpg" if str(ext or "png").lower().lstrip(".") in {"jpg", "jpeg"} else ".png"
    reserved = reserved if reserved is not None else set()
    base = directory / f"{safe_stem}{safe_suffix}{safe_ext}"
    candidate = base
    n = 2
    while str(candidate).lower() in reserved or candidate.exists():
        candidate = directory / f"{safe_stem}{safe_suffix}_{n}{safe_ext}"
        n += 1
    reserved.add(str(candidate).lower())
    return candidate
