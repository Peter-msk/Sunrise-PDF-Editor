from __future__ import annotations

from ._imports import *

class PageWorkerLowResPreviewMixin:
    def _try_apply_low_res_viewport_preview(
        self,
        doc: PdfWorkDocument,
        page: fitz.Page,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        tile_rect: tuple[int, int, int, int],
        base_key: str,
    ) -> bool:
        """Apply a low-resolution temporary On-Map tile before high-res worker replacement.

        This path is intentionally local and preview-only.  It is guarded by the
        same document fast-path rules as high-res viewport tiles, and it never
        stores its result in the high-res tile cache.
        """
        try:
            if not bool(ONMAP_LOW_RES_PREVIEW_ENABLED):
                return False
            if not is_viewport_tile_allowed(doc):
                return False
            label = getattr(self.viewer, "page_label", None)
            if label is None or not hasattr(label, "set_viewport_tile_scaled"):
                return False
            tx0, ty0, tx1, ty1 = tuple(int(v) for v in tile_rect)
            logical_w = max(1, tx1 - tx0)
            logical_h = max(1, ty1 - ty0)
            logical_pixels = int(logical_w) * int(logical_h)
            if logical_pixels < int(ONMAP_LOW_RES_PREVIEW_MIN_TILE_PIXELS):
                return False
            low_res_key = f"{base_key}|lowres|{tx0},{ty0},{tx1},{ty1}"
            try:
                now = time.monotonic()
                last_key = str(getattr(doc, "low_res_preview_last_key", "") or "")
                last_ts = float(getattr(doc, "low_res_preview_last_ts", 0.0) or 0.0)
                cooldown_ms = int(ONMAP_LOW_RES_PREVIEW_COOLDOWN_MS)
                if cooldown_ms > 0 and last_key == low_res_key and (now - last_ts) * 1000.0 < float(cooldown_ms):
                    diag_event(
                        "onmap_low_res_preview_throttled",
                        doc=doc.file_name,
                        page_index=int(page_index),
                        cooldown_ms=int(cooldown_ms),
                        key=low_res_key,
                    )
                    return False
            except Exception:
                pass
            scale = float(ONMAP_LOW_RES_PREVIEW_SCALE or 0.34)
            max_pixels = int(ONMAP_LOW_RES_PREVIEW_MAX_PIXELS)
            estimated = max(1, int(logical_pixels * scale * scale))
            if estimated > max_pixels:
                scale = max(0.10, min(scale, math.sqrt(float(max_pixels) / float(max(1, logical_pixels)))))
            low_w = max(1, int(round(logical_w * scale)))
            low_h = max(1, int(round(logical_h * scale)))
            low_pixels = int(low_w) * int(low_h)
            if low_pixels >= logical_pixels or scale >= 0.92:
                return False
            clip = fitz.Rect(float(tx0) / zoom, float(ty0) / zoom, float(tx1) / zoom, float(ty1) / zoom)
            low_zoom = max(0.02, float(zoom) * float(scale))
            started = time.monotonic()
            diag_event(
                "onmap_low_res_preview_begin",
                doc=doc.file_name,
                page_index=int(page_index),
                zoom=float(zoom),
                low_zoom=float(low_zoom),
                scale=float(scale),
                tile=str(tile_rect),
                low_pixels=int(low_pixels),
            )
            pix = page.get_pixmap(matrix=fitz.Matrix(low_zoom, low_zoom), clip=clip, alpha=False)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            try:
                del pix
            except Exception:
                pass
            pixmap = QPixmap.fromImage(image)
            label.set_viewport_tile_scaled(
                pixmap,
                tx0,
                ty0,
                logical_w,
                logical_h,
                canvas_width,
                canvas_height,
                status_text="저해상도 온맵 미리보기 표시 중...",
                low_res=True,
            )
            self._rendered_pixmap = None
            page_w, page_h = self._page_size_for_doc(doc, int(page_index))
            self._render_layout = [{
                "page_index": int(page_index),
                "x": 0,
                "y": 0,
                "width": int(canvas_width),
                "height": int(canvas_height),
                "zoom": float(zoom),
                "page_width": float(page_w),
                "page_height": float(page_h),
                "viewport_tile": True,
                "tile_rect": tuple(int(v) for v in tile_rect),
                "low_res_preview": True,
            }]
            doc.viewport_tile_key = str(base_key) + "|lowres"
            doc.viewport_tile_rect = tuple(int(v) for v in tile_rect)
            doc.viewport_tile_page_index = int(page_index)
            doc.viewport_tile_zoom = float(zoom)
            doc.low_res_preview_active = True
            try:
                doc.low_res_preview_last_key = str(low_res_key)
                doc.low_res_preview_last_ts = float(time.monotonic())
            except Exception:
                pass
            try:
                self._finalize_page_status_after_render(doc, [int(page_index)])
            except Exception:
                pass
            diag_event(
                "onmap_low_res_preview_applied",
                doc=doc.file_name,
                page_index=int(page_index),
                elapsed_ms=int((time.monotonic() - started) * 1000),
                low_width=int(pixmap.width()),
                low_height=int(pixmap.height()),
                display_width=int(logical_w),
                display_height=int(logical_h),
                scale=float(scale),
            )
            return True
        except Exception as exc:
            diag_event("onmap_low_res_preview_failed", doc=getattr(doc, "file_name", None), page_index=int(page_index), error=str(exc))
            return False
