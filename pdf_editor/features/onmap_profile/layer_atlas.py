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
from ...viewport.onmap_atlas_policy import atlas_build_can_start, evaluate_atlas_eligibility
from ...render_tasks import RenderTaskKind, get_render_task_supervisor

class OnMapProfileLayerAtlasMixin:
    """Split section for OnMapProfileOpsMixin: layer_atlas."""

    def _find_doc_by_atlas_token(self, token: str) -> PdfWorkDocument | None:
        try:
            for wd in list(getattr(self, "work_docs", []) or []):
                if str(getattr(wd, "layer_atlas_token", "")) == str(token):
                    return wd
        except Exception:
            pass
        return None

    def _layer_atlas_backend_eligible(self) -> bool:
        try:
            mode = onmap_render_backend_mode() if "onmap_render_backend_mode" in globals() else "pdfium_native"
        except Exception:
            mode = "pdfium_native"
        # When SPE_ONMAP_LAYER_ATLAS=1, build the atlas for eligible
        # single-page On-Map documents regardless of the global backend mode.
        # The render controller now routes atlas-ready tile requests directly
        # to the MuPDF process, so users do not also have to set
        # SPE_ONMAP_RENDER_BACKEND=mupdf.
        diag_event("layer_atlas_backend_eligible", backend=str(mode))
        return True

    def _maybe_start_async_layer_atlas_build(self, work_doc: PdfWorkDocument | None) -> None:
        """Queue Atlas preparation only after the first interactive tile is usable."""
        if work_doc is None:
            return
        eligibility = evaluate_atlas_eligibility(
            enabled_mode=str(ONMAP_LAYER_ATLAS_MODE),
            confirmed_onmap=bool(getattr(work_doc, "onmap_mode", False)),
            vector_ocg_heavy=bool(getattr(work_doc, "onmap_vector_ocg_heavy", False)),
            page_count=int(getattr(work_doc, "page_count", 0) or 0),
            layer_count=int(getattr(work_doc, "layer_count", 0) or 0),
            secure_direct=bool(getattr(work_doc, "is_secure_direct", False)),
        )
        work_doc.onmap_atlas_policy = str(eligibility.mode)
        if not eligibility.eligible:
            if eligibility.reason not in {"auto_threshold_not_met", "not_confirmed_onmap"}:
                work_doc.layer_atlas_status = "unsupported"
                work_doc.layer_atlas_reason = str(eligibility.reason)
            diag_event("layer_atlas_policy_skip", doc=work_doc.file_name, mode=eligibility.mode, reason=eligibility.reason)
            return
        if str(getattr(work_doc, "layer_atlas_status", "unknown")) in {"queued", "building", "ready", "unsupported"}:
            return
        work_doc.layer_atlas_status = "queued"
        work_doc.layer_atlas_reason = "waiting_for_interactive_idle"
        work_doc.layer_atlas_idle_attempts = 0
        delay = max(500, int(eligibility.start_delay_ms))
        diag_event("layer_atlas_idle_queue", doc=work_doc.file_name, delay_ms=delay, mode=eligibility.mode)
        QTimer.singleShot(delay, lambda wd=work_doc: self._attempt_async_layer_atlas_build(wd))

    def _attempt_async_layer_atlas_build(self, work_doc: PdfWorkDocument | None) -> None:
        if work_doc is None or work_doc not in list(getattr(self, "work_docs", []) or []):
            return
        if str(getattr(work_doc, "layer_atlas_status", "")) != "queued":
            return
        current_tile_available = bool(getattr(work_doc, "viewport_tile_rect", None))
        supervisor = get_render_task_supervisor(work_doc)
        supervisor_allowed, supervisor_reason = supervisor.can_start(RenderTaskKind.ATLAS_BUILD)
        can_start = atlas_build_can_start(
            worker_inflight=bool(getattr(work_doc, "worker_render_inflight", False) or getattr(work_doc, "onmap_prefetch_inflight", False)),
            continuous_zoom_active=bool(getattr(work_doc, "continuous_zoom_active", False)),
            preview_dirty=bool(getattr(work_doc, "onmap_preview_dirty", False) or getattr(work_doc, "layer_preview_dirty", False)),
            current_tile_available=current_tile_available,
        ) and bool(supervisor_allowed)
        if not can_start:
            attempts = int(getattr(work_doc, "layer_atlas_idle_attempts", 0) or 0) + 1
            work_doc.layer_atlas_idle_attempts = attempts
            if attempts <= 12:
                QTimer.singleShot(500, lambda wd=work_doc: self._attempt_async_layer_atlas_build(wd))
                diag_event("layer_atlas_idle_deferred", doc=work_doc.file_name, attempt=attempts, tile_ready=current_tile_available, worker_inflight=bool(getattr(work_doc, "worker_render_inflight", False)), supervisor_reason=str(supervisor_reason))
            else:
                work_doc.layer_atlas_status = "unknown"
                work_doc.layer_atlas_reason = "deferred_until_next_idle_session"
                diag_event("layer_atlas_idle_retry_exhausted", doc=work_doc.file_name, attempts=attempts)
            return
        work_doc.layer_atlas_status = "unknown"
        work_doc.layer_atlas_reason = ""
        self._start_async_layer_atlas_build_now(work_doc)

    def _start_async_layer_atlas_build_now(self, work_doc: PdfWorkDocument | None) -> None:
        if work_doc is None or not bool(ONMAP_LAYER_ATLAS_ENABLED):
            return
        if not bool(getattr(work_doc, "onmap_mode", False)):
            return
        if bool(getattr(work_doc, "is_secure_direct", False)):
            # The atlas builder emits a derivative PDF under AppData.  Secure
            # documents use the memory-snapshot renderer instead so protected
            # content is never copied to a local atlas file.  Normal On-Map
            # documents retain the existing atlas acceleration path.
            work_doc.layer_atlas_status = "unsupported"
            work_doc.layer_atlas_reason = "secure_memory_only"
            diag_event("layer_atlas_skip_secure_storage", doc=work_doc.file_name)
            return
        if str(getattr(work_doc, "layer_atlas_status", "unknown")) in {"building", "ready", "unsupported"}:
            return
        if not self._layer_atlas_backend_eligible():
            diag_event("layer_atlas_skip_backend", doc=work_doc.file_name)
            return
        try:
            if int(getattr(work_doc, "page_count", 0) or 0) != 1:
                work_doc.layer_atlas_status = "unsupported"
                work_doc.layer_atlas_reason = "multi_page_source_not_supported"
                diag_event("layer_atlas_skip_page_count", doc=work_doc.file_name, pages=int(getattr(work_doc, "page_count", 0) or 0))
                return
        except Exception:
            return
        supervisor = get_render_task_supervisor(work_doc)
        atlas_ticket = None
        try:
            if not Path(work_doc.path).exists():
                return
            start_decision = supervisor.begin(
                RenderTaskKind.ATLAS_BUILD,
                priority=10,
                key=str(Path(work_doc.path).resolve()),
                request_prefix="atlas",
                metadata={"layer_count": int(getattr(work_doc, "layer_count", 0) or 0)},
            )
            if not start_decision.allowed or start_decision.ticket is None:
                work_doc.layer_atlas_status = "queued"
                work_doc.layer_atlas_reason = f"supervisor:{start_decision.reason}"
                diag_event("layer_atlas_supervisor_blocked", doc=work_doc.file_name, reason=str(start_decision.reason))
                QTimer.singleShot(500, lambda wd=work_doc: self._attempt_async_layer_atlas_build(wd))
                return
            atlas_ticket = start_decision.ticket
            work_doc.layer_atlas_supervisor_request_id = str(atlas_ticket.request_id)
            cache_dir = app_data_dir() / "render_cache" / "worker"
            cache_dir.mkdir(parents=True, exist_ok=True)
            sig = f"{Path(work_doc.path).resolve()}|{work_doc.path.stat().st_size}|{int(work_doc.path.stat().st_mtime_ns)}"
            digest = hashlib.sha256(sig.encode("utf-8", errors="ignore")).hexdigest()[:16]
            atlas_path = str(cache_dir / f"atlas_{digest}.pdf")
            work_doc.layer_atlas_sig = str(digest)
            token = f"atlas:{id(work_doc)}:{int(time.time() * 1000)}"
            work_doc.layer_atlas_token = token
            work_doc.layer_atlas_status = "building"
            work_doc.layer_atlas_build_in_progress = True
            thread = QThread(self)
            worker = _LayerAtlasBuildWorker(token=token, doc_token=token, source_path=str(work_doc.path), atlas_path=atlas_path)
            worker.moveToThread(thread)
            thread.started.connect(worker.run)
            worker.finished.connect(self._handle_layer_atlas_build_done)
            worker.failed.connect(self._handle_layer_atlas_build_failed)
            worker.finished.connect(thread.quit)
            worker.failed.connect(thread.quit)
            worker.finished.connect(worker.deleteLater)
            worker.failed.connect(worker.deleteLater)
            thread.finished.connect(thread.deleteLater)
            if not hasattr(self, "_layer_atlas_threads"):
                self._layer_atlas_threads = []
            self._layer_atlas_threads.append((thread, worker, token))
            work_doc.layer_atlas_thread = thread
            work_doc.layer_atlas_worker = worker

            def _cleanup(tok=token):
                try:
                    self._layer_atlas_threads = [x for x in getattr(self, "_layer_atlas_threads", []) if str(x[2]) != str(tok)]
                except Exception:
                    pass
            thread.finished.connect(_cleanup)
            diag_event("layer_atlas_build_start", doc=work_doc.file_name, token=token, atlas_path=atlas_path)
            self._show_onmap_fast_mode_status(work_doc, "온맵 고속 모드 준비 시작")
            self._schedule_layer_panel_refresh(120)
            try:
                thread.start(QThread.Priority.LowestPriority)
            except Exception:
                thread.start()
        except Exception as exc:
            try:
                work_doc.layer_atlas_status = "unknown"
                work_doc.layer_atlas_build_in_progress = False
            except Exception:
                pass
            if atlas_ticket is not None:
                supervisor.complete(RenderTaskKind.ATLAS_BUILD, atlas_ticket.request_id, success=False, reason="start_exception")
            try:
                work_doc.layer_atlas_supervisor_request_id = ""
            except Exception:
                pass
            diag_event("layer_atlas_build_start_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _handle_layer_atlas_build_done(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("token", ""))
        work_doc = self._find_doc_by_atlas_token(token)
        if work_doc is None:
            diag_event("layer_atlas_build_done_stale_doc", token=token)
            return
        work_doc.layer_atlas_build_in_progress = False
        work_doc.layer_atlas_thread = None
        work_doc.layer_atlas_worker = None
        supervisor = get_render_task_supervisor(work_doc)
        supervisor_request_id = str(getattr(work_doc, "layer_atlas_supervisor_request_id", "") or "")
        if not data.get("ok"):
            if supervisor_request_id:
                supervisor.complete(RenderTaskKind.ATLAS_BUILD, supervisor_request_id, success=False, reason=str(data.get("reason", "") or "unsupported"))
            work_doc.layer_atlas_supervisor_request_id = ""
            work_doc.layer_atlas_status = "unsupported"
            work_doc.layer_atlas_reason = str(data.get("reason", "") or "")
            diag_event("layer_atlas_build_unsupported", doc=work_doc.file_name, reason=work_doc.layer_atlas_reason, elapsed_ms=int(data.get("elapsed_ms", 0) or 0))
            self._show_onmap_fast_mode_status(work_doc)
            self._schedule_layer_panel_refresh(120)
            return
        if supervisor_request_id:
            supervisor.complete(RenderTaskKind.ATLAS_BUILD, supervisor_request_id, success=True, reason="validated_ready")
        work_doc.layer_atlas_supervisor_request_id = ""
        work_doc.layer_atlas_status = "ready"
        work_doc.layer_atlas_path = str(data.get("atlas_path", "") or "")
        if not str(getattr(work_doc, "layer_atlas_sig", "") or ""):
            work_doc.layer_atlas_sig = hashlib.sha256(work_doc.layer_atlas_path.encode("utf-8", errors="ignore")).hexdigest()[:16]
        work_doc.layer_atlas_page_map = list(data.get("page_map") or [])
        work_doc.layer_atlas_reason = ""
        diag_event("layer_atlas_build_ready", doc=work_doc.file_name, pages=len(work_doc.layer_atlas_page_map), mean_abs_diff=data.get("mean_abs_diff"), elapsed_ms=int(data.get("elapsed_ms", 0) or 0))
        self._show_onmap_fast_mode_status(work_doc, "온맵 고속 모드 준비 완료")
        self._schedule_layer_panel_refresh(120)
        # If this is the active document, immediately request a fresh
        # viewport tile so the first atlas-backed render appears as soon as the
        # background validation completes. Clear only the tile/snapshot cache;
        # the worker's atlas cache is kept by render_worker.clear().
        if self.active_doc() is work_doc:
            try:
                self._clear_render_cache(work_doc)
            except Exception:
                pass
            try:
                self._viewport_render_timer.stop()
                self._viewport_render_timer.start(60)
                diag_event("layer_atlas_ready_refresh_scheduled", doc=work_doc.file_name, delay_ms=60)
            except Exception as refresh_exc:
                diag_event("layer_atlas_ready_refresh_failed", doc=work_doc.file_name, error=str(refresh_exc))

    def _handle_layer_atlas_build_failed(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("token", ""))
        work_doc = self._find_doc_by_atlas_token(token)
        if work_doc is None:
            diag_event("layer_atlas_build_failed_stale_doc", token=token, error=str(data.get("error", "")))
            return
        work_doc.layer_atlas_build_in_progress = False
        work_doc.layer_atlas_thread = None
        work_doc.layer_atlas_worker = None
        supervisor = get_render_task_supervisor(work_doc)
        supervisor_request_id = str(getattr(work_doc, "layer_atlas_supervisor_request_id", "") or "")
        if supervisor_request_id:
            supervisor.note_failure(RenderTaskKind.ATLAS_BUILD, supervisor_request_id, terminal_after=1, base_delay_ms=0, max_delay_ms=0, reason=str(data.get("error", "") or "atlas_exception"))
        work_doc.layer_atlas_supervisor_request_id = ""
        work_doc.layer_atlas_status = "unsupported"
        work_doc.layer_atlas_reason = f"exception:{data.get('error', '')}"
        diag_event("layer_atlas_build_failed", doc=work_doc.file_name, error=str(data.get("error", "")), traceback=str(data.get("traceback", "")))
        self._show_onmap_fast_mode_status(work_doc)
        self._schedule_layer_panel_refresh(120)

    def _compute_atlas_active_pairs(self, work_doc: PdfWorkDocument) -> list[list[int]]:
        """Resolve which atlas (white_page, black_page) pairs are active now.

        `static` segments (not OCG-gated, e.g. prologue/epilogue content) are
        always included. `ocg` segments are included only if that layer's
        CURRENT committed state (same source used for layer_state_hash) is on.
        Order matches the atlas page_map, which mirrors the original page's
        z-order, so compositing bottom-to-top reproduces the source exactly.
        """
        page_map = list(getattr(work_doc, "layer_atlas_page_map", []) or [])
        if not page_map:
            return []
        try:
            configs = self._get_layer_configs(work_doc, force=False)
        except Exception:
            configs = []
        name_on = {}
        for cfg in list(configs or []):
            name = str(cfg.get("text", "") or "")
            if name:
                name_on[self._normalize_layer_name(name)] = int(cfg.get("on", 0) or 0) == 1
        pairs: list[list[int]] = []
        for entry in page_map:
            kind = str(entry.get("kind", ""))
            if kind == "static":
                pairs.append([int(entry["white_page"]), int(entry["black_page"])])
                continue
            name = str(entry.get("name", "") or "")
            key = self._normalize_layer_name(name)
            visible = name_on.get(key, True)
            if visible:
                pairs.append([int(entry["white_page"]), int(entry["black_page"])])
        return pairs

    def _shutdown_layer_atlas_threads(self, work_doc: PdfWorkDocument | None = None) -> None:
        """Join background atlas-build threads on document close / shutdown."""
        entries = list(getattr(self, "_layer_atlas_threads", []) or [])
        for thread, worker, token in entries:
            if work_doc is not None:
                wd = self._find_doc_by_atlas_token(token)
                if wd is not work_doc:
                    continue
            try:
                wd = self._find_doc_by_atlas_token(token)
                if wd is not None:
                    supervisor = get_render_task_supervisor(wd)
                    req = str(getattr(wd, "layer_atlas_supervisor_request_id", "") or "")
                    if req:
                        supervisor.cancel(RenderTaskKind.ATLAS_BUILD, req, reason="atlas_shutdown")
                        wd.layer_atlas_supervisor_request_id = ""
                thread.quit()
                if not thread.wait(2000):
                    thread.terminate()
                    thread.wait(1000)
            except Exception:
                pass
        try:
            if work_doc is None:
                self._layer_atlas_threads = []
            else:
                self._layer_atlas_threads = [x for x in getattr(self, "_layer_atlas_threads", []) if self._find_doc_by_atlas_token(x[2]) is not work_doc]
        except Exception:
            pass

