from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *
from ..tile_cache import TileCacheEntry
from ..worker_transport import release_worker_payload, worker_result_samples
from ..viewport import geometry as viewport_geometry
from ..viewport import snapshot_manager as viewport_snapshot_manager
from ..viewport import tile_result as viewport_tile_result
from ..viewport import tile_pipeline as viewport_tile_pipeline
from ..viewport.onmap_render_plan import nearest_zoom_bucket

class PageTileCacheOpsMixin:
    def _page_size_for_doc(self, doc: PdfWorkDocument, page_index: int, page: fitz.Page | None = None) -> tuple[float, float]:
        """Return page size with a small cache to avoid main-thread fitz work during panning."""
        try:
            idx = int(page_index)
            cache = getattr(doc, "page_size_cache", None)
            if cache is None:
                doc.page_size_cache = {}
                cache = doc.page_size_cache
            if idx in cache:
                w, h = cache[idx]
                return float(w), float(h)
            if page is None:
                page = doc.doc.load_page(idx)
            w = float(page.rect.width)
            h = float(page.rect.height)
            cache[idx] = (w, h)
            return w, h
        except Exception:
            return 595.0, 842.0

    def _onmap_worker_preview_allowed(self, doc: PdfWorkDocument | None) -> bool:
        if doc is None:
            return False
        if not bool(onmap_worker_render_enabled()):
            return False
        if not is_native_worker_allowed(doc):
            return False
        try:
            if int(getattr(doc, "effective_size_bytes", 0) or 0) < int(ONMAP_WORKER_RENDER_MIN_FILE_BYTES) and str(ONMAP_WORKER_RENDER_MODE) == "auto":
                return False
        except Exception:
            pass
        if getattr(self, "_onmap_render_worker", None) is None:
            ensure = getattr(self, "_ensure_onmap_render_worker", None)
            if not callable(ensure) or not bool(ensure()):
                return False
        return True

    def _ensure_worker_preview_snapshot_pdf(self, work_doc: PdfWorkDocument) -> tuple[str, str]:
        """Delegate worker snapshot materialization to the snapshot manager."""
        return viewport_snapshot_manager.ensure_worker_preview_snapshot_pdf(self, work_doc)

    def _onmap_document_cache_key(self, doc: PdfWorkDocument) -> str:
        return viewport_geometry.document_cache_key(doc)

    def _onmap_tile_cache_key(self, base_key: str, tile_rect: tuple[int, int, int, int]) -> str:
        return viewport_geometry.tile_cache_key(base_key, tile_rect)

    def _try_apply_cached_viewport_tile(
        self,
        doc: PdfWorkDocument,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        tile_rect: tuple[int, int, int, int],
        base_key: str,
    ) -> bool:
        if not is_viewport_tile_allowed(doc):
            diag_event("viewport_tile_cache_guard_blocked", doc=getattr(doc, "file_name", None), profile=str(getattr(doc, "document_profile", "") or ""), standard_guard=bool(is_standard_pdf_guarded(doc)))
            return False
        cache = getattr(self, "_onmap_tile_cache", None)
        if cache is None and bool(ONMAP_TILE_CACHE_ENABLED):
            ensure = getattr(self, "_ensure_onmap_tile_caches", None)
            if callable(ensure):
                ensure()
            cache = getattr(self, "_onmap_tile_cache", None)
        if cache is None or not bool(ONMAP_TILE_CACHE_ENABLED):
            return False
        cache_key = self._onmap_tile_cache_key(base_key, tile_rect)
        entry = cache.get(cache_key)
        if entry is None:
            disk_cache = getattr(self, "_onmap_disk_tile_cache", None)
            if disk_cache is not None and bool(ONMAP_DISK_TILE_CACHE_ENABLED) and not bool(getattr(doc, "is_secure_direct", False)):
                entry = disk_cache.get(cache_key)
                if entry is not None:
                    try:
                        cache.put(cache_key, entry)
                    except Exception:
                        pass
                    diag_event("tile_disk_cache_hit", doc=doc.file_name, key=cache_key)
            if entry is None and bool(ONMAP_TILE_COVERING_CACHE_LOOKUP_ENABLED):
                try:
                    visible_rect = self._current_viewport_rect_px(canvas_width, canvas_height)
                    covering = cache.find_covering(
                        base_key,
                        visible_rect,
                        page_index=int(page_index),
                        zoom=float(zoom),
                        canvas_width=int(canvas_width),
                        canvas_height=int(canvas_height),
                        zoom_tolerance=float(ONMAP_TILE_CACHE_NEAR_ZOOM_TOLERANCE),
                    ) if hasattr(cache, "find_covering") else None
                    if covering is not None:
                        cache_key, entry = covering
                        diag_event("tile_cache_covering_hit", doc=doc.file_name, key=cache_key, visible=str(visible_rect))
                except Exception as cover_exc:
                    diag_event("tile_cache_covering_lookup_failed", doc=doc.file_name, key=cache_key, error=str(cover_exc))
            if entry is None:
                diag_event("tile_cache_miss", doc=doc.file_name, key=cache_key)
                return False
        try:
            tx0, ty0, tx1, ty1 = entry.tile_rect
            self.viewer.page_label.set_viewport_tile(entry.pixmap, tx0, ty0, int(entry.canvas_width), int(entry.canvas_height), status_text="")
            self._rendered_pixmap = None
            page_w, page_h = self._page_size_for_doc(doc, int(page_index))
            self._render_layout = [{
                "page_index": int(page_index),
                "x": 0,
                "y": 0,
                "width": int(entry.canvas_width),
                "height": int(entry.canvas_height),
                "zoom": float(entry.zoom),
                "page_width": float(page_w),
                "page_height": float(page_h),
                "viewport_tile": True,
                "tile_rect": entry.tile_rect,
            }]
            doc.viewport_tile_key = str(base_key)
            try:
                doc.low_res_preview_active = False
            except Exception:
                pass
            doc.viewport_tile_rect = entry.tile_rect
            doc.viewport_tile_page_index = int(page_index)
            doc.viewport_tile_zoom = float(zoom)
            doc.worker_render_inflight = False
            self._finalize_page_status_after_render(doc, [int(page_index)])
            diag_event("tile_cache_hit", doc=doc.file_name, key=cache_key, cache_items=int(len(cache)), cache_bytes=int(getattr(cache, "current_bytes", 0)))
            return True
        except Exception as exc:
            diag_event("tile_cache_apply_failed", doc=doc.file_name, key=cache_key, error=str(exc))
            return False

    def _try_apply_near_zoom_viewport_placeholder(
        self,
        doc: PdfWorkDocument,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        visible_rect: tuple[int, int, int, int],
        base_key: str,
    ) -> bool:
        """Paint a nearby cached zoom immediately, then keep exact render queued."""
        if not bool(ONMAP_NEAR_ZOOM_PLACEHOLDER_ENABLED) or not is_viewport_tile_allowed(doc):
            return False
        cache = getattr(self, "_onmap_tile_cache", None)
        if cache is None or not hasattr(cache, "find_nearest_zoom"):
            return False
        try:
            reuse_scope = self._viewport_reuse_scope(doc, int(page_index))
            found = cache.find_nearest_zoom(
                reuse_scope,
                tuple(int(v) for v in visible_rect),
                page_index=int(page_index),
                target_zoom=float(zoom),
                min_scale=float(ONMAP_NEAR_ZOOM_MIN_SCALE),
                max_scale=float(ONMAP_NEAR_ZOOM_MAX_SCALE),
            )
            if found is None:
                return False
            cache_key, entry, mapped_rect, scale = found
            mx0, my0, mx1, my1 = tuple(int(v) for v in mapped_rect)
            self.viewer.page_label.set_viewport_tile_scaled(
                entry.pixmap,
                mx0,
                my0,
                max(1, mx1 - mx0),
                max(1, my1 - my0),
                int(canvas_width),
                int(canvas_height),
                status_text="정밀 온맵 렌더링 중",
                low_res=True,
            )
            page_w, page_h = self._page_size_for_doc(doc, int(page_index))
            self._rendered_pixmap = None
            self._render_layout = [{
                "page_index": int(page_index),
                "x": 0, "y": 0,
                "width": int(canvas_width), "height": int(canvas_height),
                "zoom": float(zoom),
                "page_width": float(page_w), "page_height": float(page_h),
                "viewport_tile": True,
                "tile_rect": mapped_rect,
                "near_zoom_placeholder": True,
            }]
            doc.viewport_tile_key = f"{base_key}|near:{float(entry.zoom):.5f}"
            doc.viewport_tile_rect = mapped_rect
            doc.viewport_tile_page_index = int(page_index)
            doc.viewport_tile_zoom = float(zoom)
            doc.low_res_preview_active = True
            doc.onmap_zoom_cache_bucket = float(nearest_zoom_bucket(float(zoom)))
            diag_event(
                "onmap_near_zoom_placeholder_applied",
                doc=doc.file_name,
                source_zoom=float(entry.zoom),
                target_zoom=float(zoom),
                scale=float(scale),
                key=str(cache_key),
                mapped_rect=str(mapped_rect),
            )
            return True
        except Exception as exc:
            diag_event("onmap_near_zoom_placeholder_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            return False

    def _store_viewport_tile_cache(
        self,
        doc: PdfWorkDocument,
        base_key: str,
        pixmap: QPixmap,
        tile_rect: tuple[int, int, int, int],
        canvas_width: int,
        canvas_height: int,
        page_index: int,
        zoom: float,
        meta: dict | None = None,
    ) -> None:
        if not is_viewport_tile_allowed(doc):
            diag_event("tile_cache_store_guard_blocked", doc=getattr(doc, "file_name", None), profile=str(getattr(doc, "document_profile", "") or ""), standard_guard=bool(is_standard_pdf_guarded(doc)))
            return
        cache = getattr(self, "_onmap_tile_cache", None)
        if cache is None and bool(ONMAP_TILE_CACHE_ENABLED):
            ensure = getattr(self, "_ensure_onmap_tile_caches", None)
            if callable(ensure):
                ensure()
            cache = getattr(self, "_onmap_tile_cache", None)
        if cache is None or not bool(ONMAP_TILE_CACHE_ENABLED):
            return
        try:
            cache_key = self._onmap_tile_cache_key(base_key, tile_rect)
            nbytes = max(1, int(pixmap.width()) * int(pixmap.height()) * 4)
            entry_meta = dict(meta or {})
            try:
                entry_meta.setdefault("reuse_scope", self._viewport_reuse_scope(doc, int(page_index)))
                entry_meta.setdefault("render_zoom_bucket", float(nearest_zoom_bucket(float(zoom))))
                entry_meta.setdefault("exact_zoom", float(zoom))
            except Exception:
                pass
            entry = TileCacheEntry(
                pixmap=pixmap,
                tile_rect=tuple(int(v) for v in tile_rect),
                canvas_width=int(canvas_width),
                canvas_height=int(canvas_height),
                page_index=int(page_index),
                zoom=float(zoom),
                nbytes=int(nbytes),
                meta=entry_meta,
            )
            cache.put(cache_key, entry)
            diag_event("tile_cache_store", doc=doc.file_name, key=cache_key, nbytes=int(nbytes), cache_items=int(len(cache)), cache_bytes=int(getattr(cache, "current_bytes", 0)))
            disk_cache = getattr(self, "_onmap_disk_tile_cache", None)
            if disk_cache is not None and bool(ONMAP_DISK_TILE_CACHE_ENABLED) and not bool(getattr(doc, "is_secure_direct", False)):
                if disk_cache.put(cache_key, entry):
                    diag_event("tile_disk_cache_store", doc=doc.file_name, key=cache_key)
                else:
                    diag_event("tile_disk_cache_store_skipped", doc=doc.file_name, key=cache_key)
        except Exception as exc:
            diag_event("tile_cache_store_failed", doc=getattr(doc, "file_name", None), error=str(exc))
