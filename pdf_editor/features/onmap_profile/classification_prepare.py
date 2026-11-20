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

class OnMapProfileClassificationPrepareMixin:
    """Split section for OnMapProfileOpsMixin: classification_prepare."""


    def _assign_document_profile(self, work_doc: PdfWorkDocument, profile: str, reason: str = "", metrics: dict[str, object] | None = None, standard_guard: bool | None = None) -> None:
        """Store the document profile and emit a trace when it changes."""
        if work_doc is None:
            return
        try:
            old_profile = str(getattr(work_doc, "document_profile", PDF_PROFILE_STANDARD) or PDF_PROFILE_STANDARD)
            old_guard = bool(getattr(work_doc, "standard_pdf_guard", True))
            work_doc.document_profile = str(profile or PDF_PROFILE_STANDARD)
            work_doc.document_profile_reason = str(reason or "")
            if metrics is not None:
                work_doc.profile_metrics = dict(metrics)
            if standard_guard is None:
                standard_guard = bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED and not has_onmap_or_heavy_flags(work_doc))
            work_doc.standard_pdf_guard = bool(standard_guard)
            if old_profile != str(work_doc.document_profile) or old_guard != bool(work_doc.standard_pdf_guard):
                diag_event(
                    "document_profile_assigned",
                    doc=work_doc.file_name,
                    profile=str(work_doc.document_profile),
                    previous_profile=str(old_profile),
                    standard_guard=bool(work_doc.standard_pdf_guard),
                    reason=str(work_doc.document_profile_reason),
                )
        except Exception as exc:
            diag_event("document_profile_assign_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _standard_pdf_guard_active(self, work_doc: PdfWorkDocument | None = None) -> bool:
        work_doc = work_doc or self.active_doc()
        return bool(is_standard_pdf_guarded(work_doc))

    def _recover_standard_guard_after_candidate_scan_failure(self, work_doc: PdfWorkDocument | None, reason: str = "scan_failed") -> None:
        """Return an unconfirmed drawing candidate to the standard PDF path.

        A filename-based On-Map candidate may still need the safe map path even if
        metadata scanning fails.  A large-canvas drawing_candidate, however, must
        not remain in heavy_layer_mode forever when OCG detection fails; otherwise
        a normal poster/drawing PDF can keep using On-Map fast-path behavior.
        """
        if work_doc is None:
            return
        try:
            profile = str(getattr(work_doc, "document_profile", PDF_PROFILE_STANDARD) or PDF_PROFILE_STANDARD)
            if profile != PDF_PROFILE_DRAWING_CANDIDATE:
                return
            try:
                size_bytes = int(getattr(work_doc, "effective_size_bytes", 0) or 0)
            except Exception:
                size_bytes = 0
            metrics = dict(getattr(work_doc, "profile_metrics", {}) or {})
            if not metrics:
                metrics = _pdf_profile_page_metrics_from_doc(getattr(work_doc, "doc", None))
            work_doc.onmap_mode = False
            work_doc.heavy_layer_mode = False
            work_doc.layer_configs_cache = []
            work_doc.layer_count = 0
            work_doc.layer_state_hash = "standard-guard"
            work_doc.layer_scan_deferred = False
            work_doc.layer_scan_async_running = False
            work_doc.onmap_preview_dirty = False
            work_doc.layer_preview_dirty = False
            work_doc.layer_preview_reason = ""
            work_doc.onmap_last_preview_error = ""
            work_doc.native_snapshot_required = False
            work_doc.native_original_preview_key = ""
            work_doc.auto_layer_preview_pending = False
            work_doc.auto_layer_preview_in_progress = False
            work_doc.auto_layer_preview_generation = 0
            self._assign_document_profile(
                work_doc,
                PDF_PROFILE_LARGE_STANDARD if size_bytes >= int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES) else PDF_PROFILE_STANDARD,
                _pdf_profile_reason(size_bytes, metrics, f"candidate_scan_recovered:{reason}"),
                metrics,
                bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED),
            )
            try:
                self._clear_render_cache(work_doc)
            except Exception:
                pass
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
            diag_event(
                "standard_pdf_guard_recovered_after_scan_failure",
                doc=getattr(work_doc, "file_name", None),
                profile=str(getattr(work_doc, "document_profile", "")),
                reason=str(reason),
            )
        except Exception as exc:
            diag_event("standard_pdf_guard_recovery_failed", doc=getattr(work_doc, "file_name", None), error=str(exc), reason=str(reason))

    def _initial_document_profile(self, work_doc: PdfWorkDocument, size_bytes: int, likely_onmap: bool) -> tuple[str, bool, dict[str, object], str]:
        """Delegate pre-scan document classification to document_profile.py."""
        return _classify_initial_document_profile(
            getattr(work_doc, "doc", None),
            int(size_bytes or 0),
            bool(likely_onmap),
            standard_guard_enabled=bool(STANDARD_PDF_REGRESSION_GUARD_ENABLED),
            lazy_scan_min_bytes=int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES),
        )


    def prepare_onmap_document(self, work_doc: PdfWorkDocument) -> None:
        """Initialize document profile and layer-aware metadata after opening a PDF.

        Document-profile recovery note:
        - Ordinary large reports must not be treated as On-Map only because their
          file size is high.  They keep the standard immediate-render path.
        - Only filename On-Map candidates or large-canvas map/CAD candidates enter
          the delayed OCG scan / viewport-tile path before the layer scan finishes.
        """
        try:
            size_bytes = int(getattr(work_doc, "effective_size_bytes", 0) or 0)
        except Exception:
            size_bytes = 0
        likely_onmap = _likely_onmap_filename(getattr(work_doc, "file_name", work_doc.path.name))
        profile, guard, metrics, reason = self._initial_document_profile(work_doc, size_bytes, likely_onmap)
        self._assign_document_profile(work_doc, profile, reason, metrics, guard)

        lazy_candidate = bool(profile in {PDF_PROFILE_ONMAP_CANDIDATE, PDF_PROFILE_DRAWING_CANDIDATE})

        if bool(
            STANDARD_PDF_REGRESSION_GUARD_ENABLED
            and guard
            and profile in {PDF_PROFILE_LARGE_STANDARD, PDF_PROFILE_STANDARD}
            and size_bytes >= int(ONMAP_LAZY_LAYER_SCAN_MIN_BYTES)
            and not bool(STANDARD_PDF_FORCE_LAYER_SCAN)
        ):
            try:
                work_doc.layer_configs_cache = []
                work_doc.layer_count = 0
                work_doc.onmap_mode = False
                work_doc.heavy_layer_mode = False
                work_doc.layer_state_hash = "standard-guard"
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
                diag_event(
                    "standard_pdf_guard_enabled",
                    doc=work_doc.file_name,
                    profile=str(profile),
                    size=int(size_bytes),
                    reason=str(reason),
                )
                return
            except Exception as guard_exc:
                diag_event("standard_pdf_guard_failed", doc=getattr(work_doc, "file_name", None), error=str(guard_exc))

        if bool(ONMAP_LAZY_LAYER_SCAN_ENABLED and lazy_candidate):
            try:
                work_doc.layer_configs_cache = []
                work_doc.layer_count = 0
                work_doc.onmap_mode = bool(profile == PDF_PROFILE_ONMAP_CANDIDATE)
                work_doc.heavy_layer_mode = bool(profile == PDF_PROFILE_DRAWING_CANDIDATE)
                work_doc.layer_state_hash = f"lazy-layer-scan-{int(time.time() * 1000)}"
                work_doc.layer_scan_deferred = True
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
                delay = max(250, int(ONMAP_LAZY_LAYER_SCAN_DELAY_MS))
                if bool(ONMAP_ASYNC_LAYER_SCAN_ENABLED):
                    QTimer.singleShot(delay, lambda wd=work_doc, sz=size_bytes, lm=likely_onmap: self._start_async_onmap_layer_scan(wd, sz, lm))
                    diag_event(
                        "onmap_layer_scan_deferred",
                        doc=work_doc.file_name,
                        likely_onmap=bool(likely_onmap),
                        likely_heavy=bool(profile == PDF_PROFILE_DRAWING_CANDIDATE),
                        profile=str(profile),
                        standard_guard=bool(guard),
                        size=int(size_bytes),
                        delay_ms=int(delay),
                        async_scan=True,
                    )
                else:
                    QTimer.singleShot(delay, lambda wd=work_doc: self._finish_deferred_onmap_layer_scan(wd))
                    diag_event(
                        "onmap_layer_scan_deferred",
                        doc=work_doc.file_name,
                        likely_onmap=bool(likely_onmap),
                        likely_heavy=bool(profile == PDF_PROFILE_DRAWING_CANDIDATE),
                        profile=str(profile),
                        standard_guard=bool(guard),
                        size=int(size_bytes),
                        delay_ms=int(delay),
                        async_scan=False,
                    )
                return
            except Exception as lazy_exc:
                diag_event("onmap_layer_scan_defer_failed", doc=getattr(work_doc, "file_name", None), error=str(lazy_exc))
        try:
            self._finish_deferred_onmap_layer_scan(work_doc, immediate=True)
        except Exception as exc:
            logging.exception("prepare_onmap_document failed: %s", exc)

