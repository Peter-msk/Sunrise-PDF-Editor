from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable

from .image_finalize import force_image_file_dpi_metadata

DiagCallback = Callable[..., None]


def is_near_white_rgba(pixel: tuple[int, int, int, int] | tuple[int, int, int], threshold: int = 18) -> bool:
    try:
        r = int(pixel[0]); g = int(pixel[1]); b = int(pixel[2])
        a = int(pixel[3]) if len(pixel) >= 4 else 255
        min_rgb = max(0, 255 - int(threshold))
        return a >= 180 and r >= min_rgb and g >= min_rgb and b >= min_rgb
    except Exception:
        return False


def png_near_white_mask(rgba, threshold: int = 18):
    """Return a fast Pillow mask for pixels that are near white and opaque.

    HOTFIX5 intentionally avoids ImageDraw.floodfill for On-Map exports.  Large
    map sheets can contain tens of millions of pixels; repeated floodfill from
    many border seeds may keep the export dialog at "저장 마무리 중..." for a long
    time.  Channel point operations are implemented in Pillow's native loop and
    finish much more predictably.
    """
    try:
        from PIL import ImageChops
        r, g, b, a = rgba.split()
        min_rgb = max(0, 255 - int(threshold))
        r_mask = r.point(lambda v: 255 if int(v) >= min_rgb else 0)
        g_mask = g.point(lambda v: 255 if int(v) >= min_rgb else 0)
        b_mask = b.point(lambda v: 255 if int(v) >= min_rgb else 0)
        a_mask = a.point(lambda v: 255 if int(v) >= 180 else 0)
        mask = ImageChops.multiply(r_mask, g_mask)
        mask = ImageChops.multiply(mask, b_mask)
        mask = ImageChops.multiply(mask, a_mask)
        return mask
    except Exception:
        return None


def png_count_alpha_zero(rgba) -> int:
    try:
        alpha = rgba.getchannel("A")
        return int(alpha.histogram()[0])
    except Exception:
        return 0


def _fast_png_save_kwargs(dpi_int: int) -> dict:
    """Use a low compression level for responsive export finalization.

    Compression level 1 increases file size slightly compared with Pillow's
    default but prevents large On-Map exports from spending excessive time in the
    final PNG rewrite stage.  The source PDF remains the authoritative data; the
    export file is a rendered derivative where responsiveness is more important
    than maximum PNG compression.
    """
    return {"format": "PNG", "dpi": (dpi_int, dpi_int), "compress_level": 1, "optimize": False}


def apply_png_export_transparency_mode(
    path: str | Path,
    dpi: int,
    mode: str = "alpha",
    *,
    threshold: int = 12,
    context: str = "png_export",
    mode_alpha: str = "alpha",
    mode_edge_white: str = "edge_white",
    diag_callback: DiagCallback | None = None,
) -> bool:
    """Finalize PNG export transparency and DPI metadata.

    HOTFIX5 policy:
    - PNG A안(alpha): do not reopen/resave large PNGs.  The worker already calls
      Pixmap.set_dpi() before pix.save(), so a second Pillow rewrite is avoided.
    - PNG B안(edge_white): use one fast global near-white alpha mask.  Avoid
      repeated floodfill, which caused the progress dialog to stay at 100% in
      the "저장 마무리" phase on large On-Map sheets.
    """
    def diag(event: str, **payload) -> None:
        if diag_callback is not None:
            try:
                diag_callback(event, **payload)
            except Exception:
                pass

    p = Path(path)
    dpi_int = max(1, int(round(float(dpi))))
    normalized = str(mode or mode_alpha).strip().lower()
    if normalized not in {str(mode_alpha), str(mode_edge_white)}:
        normalized = str(mode_alpha)
    if p.suffix.lower() != ".png":
        return force_image_file_dpi_metadata(p, dpi_int, context=context, diag_callback=diag_callback)

    # A안은 원본 알파 보존 모드다.  PyMuPDF pixmap에 DPI를 이미 기록했으므로
    # 큰 PNG를 다시 열고 재압축하지 않는다.  이 변경이 100% 단계 장기 대기
    # 문제의 가장 큰 원인인 중복 PNG rewrite를 제거한다.
    if normalized == str(mode_alpha):
        diag("png_export_alpha_fast_finalize_skipped", path=str(p), dpi=dpi_int, mode=normalized, context=str(context))
        diag("png_export_transparency_mode_saved", path=str(p), dpi=dpi_int, mode=normalized, context=str(context), fast_path=True)
        return True

    try:
        from PIL import Image, ImageChops
        try:
            Image.MAX_IMAGE_PIXELS = None
        except Exception:
            pass
    except Exception as exc:
        diag("png_export_transparency_pillow_unavailable", path=str(p), dpi=dpi_int, mode=normalized, context=str(context), error=str(exc))
        # Avoid a second full PNG rewrite when Pillow is unavailable; the file is
        # already saved by PyMuPDF.  Return True so the worker can finish.
        return True

    tmp = p.with_name(p.name + ".png_tmp.png")
    try:
        if tmp.exists():
            tmp.unlink()
    except Exception:
        pass
    started = time.monotonic()
    try:
        with Image.open(str(p)) as img:
            rgba = img.convert("RGBA")
            w, h = rgba.size
            before_zero = png_count_alpha_zero(rgba)
            mask = png_near_white_mask(rgba, threshold=max(int(threshold), 4))
            changed = 0
            if mask is not None:
                alpha = rgba.getchannel("A")
                new_alpha = ImageChops.subtract(alpha, mask)
                rgba.putalpha(new_alpha)
                after_zero = png_count_alpha_zero(rgba)
                changed = max(0, int(after_zero) - int(before_zero))
            rgba.save(str(tmp), **_fast_png_save_kwargs(dpi_int))
        os.replace(str(tmp), str(p))
        elapsed_ms = int((time.monotonic() - started) * 1000)
        diag(
            "png_export_edge_white_fast_mask_saved",
            path=str(p), dpi=dpi_int, mode=normalized, width=int(w), height=int(h),
            threshold=int(threshold), transparent_added=int(changed), elapsed_ms=int(elapsed_ms), context=str(context),
        )
        diag("png_export_transparency_mode_saved", path=str(p), dpi=dpi_int, mode=normalized, context=str(context), fast_path=True)
        return True
    except Exception as exc:
        diag("png_export_transparency_mode_failed", path=str(p), dpi=dpi_int, mode=normalized, context=str(context), error=str(exc))
        # Do not risk another long full-file rewrite after a B안 failure.  Keep the
        # PyMuPDF-saved PNG and let the worker finish cleanly.
        return True
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
