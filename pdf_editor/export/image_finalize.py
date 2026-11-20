from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

DiagCallback = Callable[..., None]


def force_image_file_dpi_metadata(path: str | Path, dpi: int, *, context: str = "image_export", diag_callback: DiagCallback | None = None) -> bool:
    """Force DPI metadata into a saved PNG/JPEG file using Pillow."""
    def diag(event: str, **payload) -> None:
        if diag_callback is not None:
            try:
                diag_callback(event, **payload)
            except Exception:
                pass
    try:
        dpi_int = max(1, int(round(float(dpi))))
        p = Path(path)
        if not p.exists() or not p.is_file():
            diag("image_file_dpi_metadata_missing", path=str(p), dpi=int(dpi_int), context=str(context))
            return False
        try:
            from PIL import Image
        except Exception as exc:
            diag("image_file_dpi_metadata_pillow_unavailable", path=str(p), dpi=int(dpi_int), context=str(context), error=str(exc))
            return False

        suffix = p.suffix.lower()
        tmp = p.with_name(p.name + ".dpi_tmp" + (suffix or ".png"))
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        try:
            with Image.open(str(p)) as img:
                fmt = (img.format or "").upper()
                if not fmt:
                    fmt = "JPEG" if suffix in {".jpg", ".jpeg"} else "PNG"
                if fmt == "JPG":
                    fmt = "JPEG"
                save_kwargs = {"dpi": (dpi_int, dpi_int)}
                save_img = img
                if fmt == "JPEG":
                    save_kwargs.update({"quality": 95, "subsampling": 0})
                    if save_img.mode not in {"RGB", "L"}:
                        save_img = save_img.convert("RGB")
                save_img.save(str(tmp), format=fmt, **save_kwargs)
            os.replace(str(tmp), str(p))
            diag("image_file_dpi_metadata_forced", path=str(p), dpi=int(dpi_int), context=str(context))
            return True
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
    except Exception as exc:
        diag("image_file_dpi_metadata_force_failed", path=str(path), dpi=int(dpi or 0), context=str(context), error=str(exc))
        return False
