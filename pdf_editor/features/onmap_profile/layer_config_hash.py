from __future__ import annotations

from ...common import *
from ...widgets import *
from ...ribbon import *
from ...dialogs import *
from ...export import task_builder as export_task_builder
from ...document_profile import (
    pdf_profile_page_metrics_from_doc as _pdf_profile_page_metrics_from_doc,
    pdf_profile_reason as _pdf_profile_reason,
    initial_document_profile as _classify_initial_document_profile,
    classify_layer_scan_result as _classify_layer_scan_result,
    likely_onmap_filename as _likely_onmap_filename,
    normalize_profile_layer_name as _normalize_profile_layer_name,
    ONMAP_LAYER_HINTS as _ONMAP_LAYER_HINTS,
)
from ..onmap_workers import _LayerAtlasBuildWorker, _OnMapLayerScanWorker, _OnMapExportGuiBridge
from ...render_tasks import RenderTaskKind, get_render_task_supervisor

class OnMapProfileLayerConfigHashMixin:
    """Split section for OnMapProfileOpsMixin: layer_config_hash."""

    def _normalize_layer_name(self, value: str) -> str:
        return re.sub(r"\s+", "", str(value or "").strip().lower())

    def _get_layer_configs(self, work_doc: PdfWorkDocument | None = None, force: bool = False) -> list[dict]:
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return []
        if (not force) and getattr(work_doc, "layer_configs_cache", None):
            return [dict(x) for x in getattr(work_doc, "layer_configs_cache", [])]
        getter = getattr(work_doc.doc, "layer_ui_configs", None)
        if not callable(getter):
            return []
        try:
            configs = [dict(x) for x in list(getter() or [])]
            work_doc.layer_configs_cache = configs
            work_doc.layer_count = len(configs)
            work_doc.layer_configs_cache_generation = int(getattr(work_doc, "render_generation", 0))
            diag_event("layer_configs_loaded", doc=work_doc.file_name, count=len(configs), force=bool(force))
            return [dict(x) for x in configs]
        except Exception as exc:
            logging.exception("layer_ui_configs failed: %s", exc)
            diag_event("layer_configs_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))
            return [dict(x) for x in getattr(work_doc, "layer_configs_cache", [])]

    def _pdf_layer_state_hash_from_configs(
        self,
        work_doc: PdfWorkDocument | None,
        configs: list[dict] | None,
        pending_override: dict[int, bool] | None = None,
    ) -> str:
        """Compute a stable OCG layer-state hash without forcing a layer tree re-read.

        The [미리보기 갱신] pipeline uses this so
        layer commits do not immediately call layer_ui_configs() again after
        every batch.  The hash is based on the cached layer list plus the final
        committed target states.
        """
        if work_doc is None:
            return "no-doc"
        configs = list(configs or [])
        if not configs:
            return "no-layers"
        pending: dict[int, bool] = {}
        try:
            if pending_override:
                pending.update({int(k): bool(v) for k, v in dict(pending_override).items()})
            else:
                if getattr(work_doc, "onmap_mode", False):
                    pending.update(getattr(work_doc, "onmap_pending_layer_states", {}) or {})
                pending.update(getattr(work_doc, "pending_layer_states", {}) or {})
        except Exception:
            pending = {}
        payload = []
        for cfg in configs:
            try:
                number = int(cfg.get("number", -1))
            except Exception:
                number = -1
            on_value = pending.get(number, cfg.get("on"))
            payload.append(f"{number}:{cfg.get('text')}:{on_value}:{cfg.get('locked')}")
        value = hashlib.sha256("|".join(payload).encode("utf-8", errors="ignore")).hexdigest()[:16]
        try:
            work_doc.layer_state_hash = value
            if bool(ONMAP_LAYER_STATE_HASH_CACHE_ENABLED):
                cache = getattr(work_doc, "layer_state_hash_cache", None)
                if not isinstance(cache, dict):
                    cache = {}
                    work_doc.layer_state_hash_cache = cache
                cache[value] = value
                max_items = max(8, int(ONMAP_LAYER_STATE_HASH_CACHE_MAX_ITEMS))
                while len(cache) > max_items:
                    cache.pop(next(iter(cache)), None)
        except Exception:
            pass
        return value

    def _pdf_layer_state_hash(self, work_doc: PdfWorkDocument | None = None, force: bool = False) -> str:
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return "no-doc"
        started = time.monotonic()
        # During heavy layered rendering, repeatedly querying layer_ui_configs()
        # can be as expensive and risky as the render itself.  Prefer the stored
        # generation/hash unless a panel refresh explicitly asks for fresh state.
        if (not force) and (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False)):
            current = getattr(work_doc, "layer_state_hash", "")
            if current:
                if bool(ONMAP_LAYER_PREVIEW_TRACE_ENABLED):
                    diag_event("layer_state_hash_cache_hit", doc=work_doc.file_name, hash=str(current), elapsed_ms=int((time.monotonic() - started) * 1000))
                return str(current)
        if bool(ONMAP_LAYER_PREVIEW_TRACE_ENABLED):
            diag_event("layer_state_hash_begin", doc=work_doc.file_name, force=bool(force))
        configs = self._get_layer_configs(work_doc, force=force)
        value = self._pdf_layer_state_hash_from_configs(work_doc, configs)
        if bool(ONMAP_LAYER_PREVIEW_TRACE_ENABLED):
            diag_event("layer_state_hash_done", doc=work_doc.file_name, hash=str(value), count=len(configs or []), elapsed_ms=int((time.monotonic() - started) * 1000))
        return value

    def _clear_render_cache(self, work_doc: PdfWorkDocument | None = None) -> None:
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return
        try:
            work_doc.render_cache.clear()
            work_doc.render_cache_order.clear()
        except Exception:
            pass
        # Also release the alternate QtPdf preview document and its temporary PDF.
        # This prevents stale OCG states from being rendered after rapid layer
        # changes and avoids keeping large map PDFs locked on disk.
        try:
            if hasattr(self, "_qtpdf_close_preview_document"):
                self._qtpdf_close_preview_document(work_doc, remove_file=True)
        except Exception:
            pass
        # Invalidate worker-side snapshot/tile state.  The worker owns a separate
        # fitz.Document opened from this snapshot, so any OCG generation change must
        # discard the snapshot key and clear the worker queue.
        try:
            supervisor = get_render_task_supervisor(work_doc)
            cancelled = supervisor.cancel_many(
                (RenderTaskKind.CURRENT_VIEWPORT, RenderTaskKind.PREFETCH),
                reason="render_cache_clear",
            )
            work_doc.worker_preview_path = ""
            work_doc.worker_preview_key = ""
            work_doc.worker_render_request_id = ""
            work_doc.worker_render_inflight = False
            work_doc.onmap_prefetch_request_id = ""
            work_doc.onmap_prefetch_inflight = False
            work_doc.viewport_tile_key = ""
            work_doc.viewport_tile_rect = None
            if hasattr(self, "onmapRenderClearRequested"):
                self.onmapRenderClearRequested.emit()
            if cancelled:
                diag_event("render_task_supervisor_cache_clear_cancelled", doc=work_doc.file_name, count=len(cancelled), kinds=",".join(item.kind for item in cancelled))
        except Exception:
            pass

