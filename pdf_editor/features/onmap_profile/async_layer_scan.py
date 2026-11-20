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
from ...secure_io import document_descriptor
from ...viewport.onmap_render_plan import build_onmap_render_plan, nearest_zoom_bucket

class OnMapProfileAsyncLayerScanMixin:
    """Split section for OnMapProfileOpsMixin: async_layer_scan."""

    def _apply_onmap_render_plan(self, work_doc: PdfWorkDocument) -> None:
        """Attach one deterministic render plan after cheap/OCG classification."""
        metrics = dict(getattr(work_doc, "profile_metrics", {}) or {})
        plan = build_onmap_render_plan(
            confirmed_onmap=bool(getattr(work_doc, "onmap_mode", False)),
            page_count=int(getattr(work_doc, "page_count", 0) or 0),
            layer_count=int(getattr(work_doc, "layer_count", 0) or 0),
            size_bytes=int(getattr(work_doc, "effective_size_bytes", 0) or 0),
            large_canvas=bool(metrics.get("large_canvas", False)),
            secure_direct=bool(getattr(work_doc, "is_secure_direct", False)),
        )
        work_doc.onmap_render_plan = str(plan.profile)
        work_doc.onmap_render_plan_reason = ";".join(plan.reasons)
        work_doc.onmap_vector_ocg_heavy = bool(plan.vector_ocg_heavy)
        work_doc.onmap_zoom_cache_bucket = float(nearest_zoom_bucket(float(getattr(work_doc, "zoom", 1.0) or 1.0)))
        work_doc.onmap_atlas_policy = str(plan.atlas_mode)
        work_doc.onmap_prefetch_policy = str(plan.prefetch_mode)
        diag_event(
            "onmap_render_plan_applied",
            doc=getattr(work_doc, "file_name", None),
            plan=str(plan.profile),
            vector_ocg_heavy=bool(plan.vector_ocg_heavy),
            atlas=str(plan.atlas_mode),
            prefetch=str(plan.prefetch_mode),
            reasons=list(plan.reasons),
        )

    def _start_async_onmap_layer_scan(self, work_doc: PdfWorkDocument, size_bytes: int = 0, likely_onmap: bool = False) -> None:
        """Start non-blocking OCG metadata scan for large On-Map files."""
        if work_doc is None:
            return
        try:
            # The document may have been closed or another scan may already be running.
            if bool(getattr(work_doc, "layer_scan_async_running", False)):
                diag_event("onmap_layer_scan_async_skip_running", doc=getattr(work_doc, "file_name", None))
                return
            if not bool(getattr(work_doc, "is_secure_direct", False)) and not Path(work_doc.path).exists():
                return
            token = f"{id(work_doc)}:{int(time.time() * 1000)}"
            work_doc.layer_scan_async_token = token
            work_doc.layer_scan_async_running = True
            thread = QThread(self)
            worker = _OnMapLayerScanWorker(
                str(work_doc.path), token, work_doc.file_name, int(size_bytes), bool(likely_onmap),
                document_descriptor=document_descriptor(getattr(work_doc, "secure_source", None)),
            )
            worker.moveToThread(thread)
            thread.started.connect(worker.run)
            worker.finished.connect(self._handle_async_onmap_layer_scan_done)
            worker.failed.connect(self._handle_async_onmap_layer_scan_failed)
            worker.finished.connect(thread.quit)
            worker.failed.connect(thread.quit)
            worker.finished.connect(worker.deleteLater)
            worker.failed.connect(worker.deleteLater)
            thread.finished.connect(thread.deleteLater)
            # Keep references until finished; otherwise Python GC may collect them.
            if not hasattr(self, "_onmap_layer_scan_threads"):
                self._onmap_layer_scan_threads = []
            self._onmap_layer_scan_threads.append((thread, worker, token))
            def _cleanup_thread_ref(tok=token):
                try:
                    self._onmap_layer_scan_threads = [x for x in getattr(self, "_onmap_layer_scan_threads", []) if str(x[2]) != str(tok)]
                except Exception:
                    pass
            thread.finished.connect(_cleanup_thread_ref)
            diag_event("onmap_layer_scan_async_start", doc=work_doc.file_name, token=token, path=str(work_doc.path))
            thread.start()
        except Exception as exc:
            try:
                work_doc.layer_scan_async_running = False
            except Exception:
                pass
            diag_event("onmap_layer_scan_async_start_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))
            QTimer.singleShot(0, lambda wd=work_doc: self._finish_deferred_onmap_layer_scan(wd))

    def _find_doc_by_layer_scan_token(self, token: str) -> PdfWorkDocument | None:
        try:
            for wd in list(getattr(self, "work_docs", []) or []):
                if str(getattr(wd, "layer_scan_async_token", "")) == str(token):
                    return wd
        except Exception:
            pass
        return None

    def _handle_async_onmap_layer_scan_done(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("doc_token", ""))
        work_doc = self._find_doc_by_layer_scan_token(token)
        if work_doc is None:
            diag_event("onmap_layer_scan_async_stale", token=token)
            return
        try:
            configs = [dict(x) for x in list(data.get("configs") or [])]
            work_doc.layer_configs_cache = configs
            work_doc.layer_count = int(data.get("layer_count", len(configs)) or len(configs))
            work_doc.onmap_mode = bool(data.get("onmap_mode", False))
            work_doc.heavy_layer_mode = bool(data.get("heavy_layer_mode", False))
            self._assign_document_profile(
                work_doc,
                str(data.get("document_profile", PDF_PROFILE_ONMAP if work_doc.onmap_mode else PDF_PROFILE_HEAVY_LAYERED if work_doc.heavy_layer_mode else PDF_PROFILE_STANDARD)),
                str(data.get("document_profile_reason", "") or ""),
                dict(data.get("profile_metrics", {}) or {}),
                bool(data.get("standard_pdf_guard", not (work_doc.onmap_mode or work_doc.heavy_layer_mode))),
            )
            if self._standard_pdf_guard_active(work_doc):
                work_doc.onmap_mode = False
                work_doc.heavy_layer_mode = False
            work_doc.layer_state_hash = str(data.get("layer_state_hash", "no-layers") or "no-layers")
            work_doc.layer_configs_cache_generation = int(getattr(work_doc, "render_generation", 0))
            work_doc.layer_scan_deferred = False
            work_doc.layer_scan_async_running = False
            work_doc.onmap_preview_dirty = False
            work_doc.layer_preview_dirty = False
            work_doc.layer_preview_reason = ""
            work_doc.onmap_last_preview_error = ""
            work_doc.native_snapshot_required = False
            work_doc.native_original_preview_key = ""
            if work_doc.onmap_mode or work_doc.heavy_layer_mode:
                work_doc.fit_width = True
                work_doc.fit_page = False
                work_doc.pages_per_view = 1
                diag_event("layer_safe_mode_enabled", doc=work_doc.file_name, onmap=bool(work_doc.onmap_mode), heavy=bool(work_doc.heavy_layer_mode), layers=int(work_doc.layer_count), size=int(getattr(work_doc, "effective_size_bytes", 0) or 0), deferred=True, async_scan=True, elapsed_ms=int(data.get("elapsed_ms", 0) or 0))
            if self.active_doc() is work_doc:
                try:
                    self.layer_panel.update_for_doc(work_doc)
                    if hasattr(self, "left_layer_panel"):
                        self.left_layer_panel.update_for_doc(work_doc)
                except Exception:
                    pass
                try:
                    self.update_info_panel()
                except Exception:
                    pass
                try:
                    self._update_actions()
                except Exception:
                    pass
            self._apply_onmap_render_plan(work_doc)
            diag_event("onmap_layer_scan_async_done", doc=work_doc.file_name, layers=int(work_doc.layer_count), elapsed_ms=int(data.get("elapsed_ms", 0) or 0), hit_count=int(data.get("hit_count", 0) or 0), profile=str(getattr(work_doc, "document_profile", "")), standard_guard=bool(getattr(work_doc, "standard_pdf_guard", False)), render_plan=str(getattr(work_doc, "onmap_render_plan", "")))
            self._maybe_start_async_layer_atlas_build(work_doc)
        except Exception as exc:
            try:
                work_doc.layer_scan_async_running = False
            except Exception:
                pass
            try:
                self._recover_standard_guard_after_candidate_scan_failure(work_doc, reason="async_apply_failed")
            except Exception:
                pass
            diag_event("onmap_layer_scan_async_apply_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _handle_async_onmap_layer_scan_failed(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("doc_token", ""))
        work_doc = self._find_doc_by_layer_scan_token(token)
        if work_doc is not None:
            try:
                work_doc.layer_scan_async_running = False
                work_doc.layer_scan_deferred = False
            except Exception:
                pass
            try:
                self._recover_standard_guard_after_candidate_scan_failure(work_doc, reason="async_scan_failed")
            except Exception:
                pass
        diag_event("onmap_layer_scan_async_failed", doc=data.get("file_name", None), error=str(data.get("error", "")))

    def _finish_deferred_onmap_layer_scan(self, work_doc: PdfWorkDocument, immediate: bool = False) -> None:
        """Load OCG layer metadata after the PDF has appeared in the UI."""
        if work_doc is None:
            return
        try:
            configs = self._get_layer_configs(work_doc, force=True)
            try:
                size_bytes = int(getattr(work_doc, "effective_size_bytes", 0) or 0)
            except Exception:
                size_bytes = 0
            profile_data = _classify_layer_scan_result(
                work_doc.doc,
                configs,
                int(size_bytes),
                _likely_onmap_filename(getattr(work_doc, "file_name", work_doc.path.name)),
                heavy_layer_force_count_threshold=int(HEAVY_LAYER_FORCE_COUNT_THRESHOLD),
                heavy_layer_count_threshold=int(HEAVY_LAYER_COUNT_THRESHOLD),
                heavy_layer_file_bytes=int(HEAVY_LAYER_FILE_BYTES),
                reason_suffix="finish_scan",
            )
            work_doc.layer_count = int(profile_data.get("layer_count", len(configs)) or len(configs))
            work_doc.onmap_mode = bool(profile_data.get("onmap_mode", False))
            work_doc.heavy_layer_mode = bool(profile_data.get("heavy_layer_mode", False))
            metrics = dict(profile_data.get("profile_metrics", {}) or {})
            self._assign_document_profile(
                work_doc,
                str(profile_data.get("document_profile", PDF_PROFILE_STANDARD)),
                str(profile_data.get("document_profile_reason", "") or ""),
                metrics,
                bool(profile_data.get("standard_pdf_guard", True)),
            )
            if self._standard_pdf_guard_active(work_doc):
                work_doc.onmap_mode = False
                work_doc.heavy_layer_mode = False
            work_doc.layer_state_hash = str(self._pdf_layer_state_hash(work_doc, force=True))
            work_doc.layer_scan_deferred = False
            work_doc.onmap_preview_dirty = False
            work_doc.layer_preview_dirty = False
            work_doc.layer_preview_reason = ""
            work_doc.onmap_last_preview_error = ""
            work_doc.native_snapshot_required = False
            work_doc.native_original_preview_key = ""
            work_doc.auto_layer_preview_pending = False
            work_doc.auto_layer_preview_in_progress = False
            work_doc.auto_layer_preview_generation = 0
            self._clear_render_cache(work_doc)
            if work_doc.onmap_mode or work_doc.heavy_layer_mode:
                work_doc.fit_width = True
                work_doc.fit_page = False
                work_doc.pages_per_view = 1
                diag_event(
                    "layer_safe_mode_enabled",
                    doc=work_doc.file_name,
                    onmap=bool(work_doc.onmap_mode),
                    heavy=bool(work_doc.heavy_layer_mode),
                    layers=int(work_doc.layer_count),
                    size=int(getattr(work_doc, "effective_size_bytes", 0) or 0),
                    deferred=not bool(immediate),
                    profile=str(getattr(work_doc, "document_profile", "")),
                    standard_guard=bool(getattr(work_doc, "standard_pdf_guard", False)),
                )
            if self.active_doc() is work_doc:
                try:
                    self.layer_panel.update_for_doc(work_doc)
                    if hasattr(self, "left_layer_panel"):
                        self.left_layer_panel.update_for_doc(work_doc)
                except Exception:
                    pass
                try:
                    self._update_actions()
                except Exception:
                    pass
            self._apply_onmap_render_plan(work_doc)
            self._maybe_start_async_layer_atlas_build(work_doc)
        except Exception as exc:
            try:
                work_doc.layer_scan_deferred = False
            except Exception:
                pass
            try:
                self._recover_standard_guard_after_candidate_scan_failure(work_doc, reason="finish_scan_failed")
            except Exception:
                pass
            logging.exception("finish deferred onmap layer scan failed: %s", exc)
            diag_event("onmap_layer_scan_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

