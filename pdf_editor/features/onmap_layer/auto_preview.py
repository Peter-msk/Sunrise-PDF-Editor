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
from ...viewport.onmap_layer_auto_policy import decide_onmap_auto_layer_preview
from ...render_tasks import RenderTaskKind, get_render_task_supervisor

class OnMapLayerAutoPreviewMixin:
    """Split section for OnMapLayerOpsMixin: auto_preview."""

    def _queue_onmap_layer_visibility(self, work_doc: PdfWorkDocument, number: int, visible: bool) -> None:
        try:
            work_doc.onmap_pending_layer_states[int(number)] = bool(visible)
            # Layer clicks are a transaction: keep the currently displayed tile and
            # its cache valid until the debounced commit actually mutates the PDF
            # OCG state.  The older behavior bumped render_generation and cleared
            # snapshots on every checkbox click, which made multi-layer toggles feel
            # like several separate renders.
            work_doc.onmap_preview_dirty = True
            work_doc.layer_preview_dirty = True
            work_doc.layer_preview_reason = "레이어 변경 대기"
            if not bool(ONMAP_LAYER_TRANSACTION_STABLE_HASH):
                work_doc.render_generation += 1
                work_doc.layer_state_hash = f"pending-{work_doc.render_generation}-{int(time.time() * 1000)}"
            work_doc.native_snapshot_required = True
            diag_event("onmap_layer_queued", doc=work_doc.file_name, number=int(number), visible=bool(visible), pending=len(work_doc.onmap_pending_layer_states), transactional=True)
        except Exception as exc:
            logging.exception("queue onmap layer failed: %s", exc)
            diag_event("onmap_layer_queue_exception", doc=getattr(work_doc, "file_name", None), number=number, visible=visible, error=str(exc))

    def _onmap_auto_layer_preview_decision(
        self,
        work_doc: PdfWorkDocument | None = None,
        requested: int | None = None,
    ):
        """Resolve automatic layer behavior through the Qt-free policy."""
        work_doc = work_doc or self.active_doc()
        return decide_onmap_auto_layer_preview(
            enabled=bool(ONMAP_AUTO_LAYER_PREVIEW_ENABLED),
            confirmed_heavy=bool(work_doc is not None and is_onmap_or_heavy_confirmed(work_doc)),
            atlas_enabled=bool(ONMAP_LAYER_ATLAS_ENABLED),
            atlas_status=str(getattr(work_doc, "layer_atlas_status", "unknown") or "unknown") if work_doc is not None else "unknown",
            default_delay_ms=int(ONMAP_AUTO_LAYER_COMMIT_DELAY_MS),
            atlas_ready_delay_ms=int(ONMAP_AUTO_LAYER_COMMIT_ATLAS_READY_MS),
            atlas_building_delay_ms=int(ONMAP_AUTO_LAYER_COMMIT_ATLAS_BUILDING_MS),
            fallback_delay_ms=int(ONMAP_AUTO_LAYER_COMMIT_FALLBACK_MS),
            requested_delay_ms=requested,
        )

    def _onmap_auto_preview_enabled(self, work_doc: PdfWorkDocument | None = None) -> bool:
        """Return whether layer clicks auto-commit and refresh the viewport."""
        return bool(self._onmap_auto_layer_preview_decision(work_doc).enabled)

    def _onmap_auto_layer_preview_delay_ms(self, work_doc: PdfWorkDocument | None, requested: int | None = None) -> int:
        """Return adaptive, coalescing debounce for the current Atlas state."""
        return int(self._onmap_auto_layer_preview_decision(work_doc, requested).delay_ms)

    def _show_onmap_fast_mode_status(self, work_doc: PdfWorkDocument | None = None, prefix: str = "") -> None:
        """Display the current On-Map fast-mode state in the status bar."""
        work_doc = work_doc or self.active_doc()
        if work_doc is None or not bool(is_onmap_document(work_doc)):
            return
        if not bool(ONMAP_LAYER_ATLAS_ENABLED):
            return
        try:
            text = onmap_fast_mode_status_text(work_doc)
            if prefix:
                text = f"{prefix} / {text}"
            self.statusBar().showMessage(text, 5000)
        except Exception:
            pass

    def _schedule_onmap_auto_layer_preview(self, work_doc: PdfWorkDocument | None = None, delay_ms: int | None = None) -> None:
        work_doc = work_doc or self.active_doc()
        if work_doc is None or not self._onmap_auto_preview_enabled(work_doc):
            return
        try:
            delay = self._onmap_auto_layer_preview_delay_ms(work_doc, delay_ms)
            work_doc.auto_layer_preview_pending = True
            work_doc.auto_layer_preview_generation = int(getattr(work_doc, "auto_layer_preview_generation", 0) or 0) + 1
            generation = int(work_doc.auto_layer_preview_generation)
            timer = getattr(work_doc, "_onmap_auto_preview_timer", None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                setattr(work_doc, "_onmap_auto_preview_timer", timer)
            try:
                timer.timeout.disconnect()
            except Exception:
                pass
            timer.timeout.connect(lambda wd=work_doc, gen=generation: self._run_onmap_auto_layer_preview(wd, gen))
            timer.stop()
            timer.start(delay)
            diag_event("onmap_auto_preview_scheduled", doc=work_doc.file_name, delay_ms=int(delay), generation=int(generation))
            try:
                label = pdf_fast_path_label(work_doc)
                fast = onmap_fast_mode_status_text(work_doc) if bool(is_onmap_document(work_doc)) else ""
                suffix = f" / {fast}" if fast else ""
                self.statusBar().showMessage(f"{label}: 레이어 변경 자동 반영 대기 중... {delay}ms{suffix}")
            except Exception:
                pass
        except Exception as exc:
            diag_event("onmap_auto_preview_schedule_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _run_onmap_auto_layer_preview(self, work_doc: PdfWorkDocument | None, generation: int = 0) -> None:
        """Debounced automatic OCG commit coordinated by RenderTaskSupervisor."""
        if work_doc is None:
            return
        supervisor = get_render_task_supervisor(work_doc)
        layer_ticket = None
        try:
            if not self._onmap_auto_preview_enabled(work_doc):
                return
            if generation and generation != int(getattr(work_doc, "auto_layer_preview_generation", 0) or 0):
                diag_event("onmap_auto_preview_skip_old_generation", doc=work_doc.file_name, generation=int(generation), current=int(getattr(work_doc, "auto_layer_preview_generation", 0) or 0))
                return
            pending_count = len(getattr(work_doc, "onmap_pending_layer_states", {}) or {}) if getattr(work_doc, "onmap_mode", False) else len(getattr(work_doc, "pending_layer_states", {}) or {})
            if pending_count <= 0:
                work_doc.auto_layer_preview_pending = False
                diag_event("onmap_auto_preview_skip_no_pending", doc=work_doc.file_name)
                return
            if bool(getattr(self, "_rendering", False)) or bool(getattr(work_doc, "layer_apply_in_progress", False)):
                diag_event("onmap_auto_preview_requeue_busy", doc=work_doc.file_name, rendering=bool(getattr(self, "_rendering", False)), apply=bool(getattr(work_doc, "layer_apply_in_progress", False)))
                self._schedule_onmap_auto_layer_preview(work_doc, ONMAP_AUTO_LAYER_COMMIT_RETRY_MS)
                return

            decision = supervisor.begin(
                RenderTaskKind.LAYER_COMMIT,
                priority=int(ONMAP_MANUAL_PREVIEW_REQUEST_PRIORITY),
                key=f"auto-layer:{generation}:{pending_count}",
                request_prefix="auto-layer",
                metadata={"auto": True, "pending_count": int(pending_count)},
            )
            if not decision.allowed or decision.ticket is None:
                diag_event("onmap_auto_preview_supervisor_requeue", doc=work_doc.file_name, reason=str(decision.reason), pending=int(pending_count))
                self._schedule_onmap_auto_layer_preview(work_doc, ONMAP_AUTO_LAYER_COMMIT_RETRY_MS)
                return
            layer_ticket = decision.ticket
            if decision.cancelled:
                cancelled_worker = False
                for cancelled in decision.cancelled:
                    if cancelled.kind == RenderTaskKind.CURRENT_VIEWPORT.value:
                        work_doc.worker_render_inflight = False
                        work_doc.worker_render_request_id = ""
                        cancelled_worker = True
                    elif cancelled.kind == RenderTaskKind.PREFETCH.value:
                        work_doc.onmap_prefetch_inflight = False
                        work_doc.onmap_prefetch_request_id = ""
                        cancelled_worker = True
                if cancelled_worker and hasattr(self, "onmapRenderClearRequested"):
                    self.onmapRenderClearRequested.emit()
                diag_event(
                    "onmap_auto_preview_cancel_obsolete_worker",
                    doc=work_doc.file_name,
                    cancelled=len(decision.cancelled),
                    supervisor_request_id=layer_ticket.request_id,
                )

            work_doc.auto_layer_preview_in_progress = True
            diag_event("onmap_auto_preview_commit_begin", doc=work_doc.file_name, pending=int(pending_count), onmap=bool(getattr(work_doc, "onmap_mode", False)), supervisor_request_id=layer_ticket.request_id)
            if getattr(work_doc, "onmap_mode", False):
                ok = self._commit_onmap_pending_layers(work_doc)
            else:
                ok = self._commit_pdf_layer_batch(work_doc, render_after=False)
            if not ok:
                supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=False, reason="commit_requeue")
                layer_ticket = None
                diag_event("onmap_auto_preview_commit_requeue", doc=work_doc.file_name)
                self._schedule_onmap_auto_layer_preview(work_doc, ONMAP_AUTO_LAYER_COMMIT_RETRY_MS)
                return
            supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=True, reason="ocg_committed")
            layer_ticket = None
            work_doc.onmap_preview_dirty = False
            work_doc.layer_preview_dirty = False
            work_doc.layer_preview_reason = ""
            work_doc.onmap_last_preview_error = ""
            work_doc.layer_preview_sharp_next_render = False
            work_doc.auto_layer_preview_pending = False
            try:
                work_doc.layer_state_hash = str(self._pdf_layer_state_hash(work_doc, force=True))
            except Exception:
                pass
            work_doc.native_snapshot_required = True
            self._clear_render_cache(work_doc)
            if self.active_doc() is work_doc:
                try:
                    work_doc.manual_preview_fast_pending = True
                    label = getattr(getattr(self, "viewer", None), "page_label", None)
                    if label is not None and getattr(label, "_viewport_tile_pixmap", None) is not None:
                        label._viewport_status_text = "레이어 변경 자동 반영됨 / 현재 화면 갱신 중..."
                        label.update()
                    self.statusBar().showMessage("레이어 변경을 자동 반영했습니다. 현재 뷰포트를 갱신합니다...")
                    self._render_timer.stop()
                    self._render_timer.start(35)
                    diag_event("onmap_auto_preview_fast_render_scheduled", doc=work_doc.file_name, delay_ms=35)
                except Exception:
                    self.render_current_page(immediate=True)
            else:
                diag_event("onmap_auto_preview_commit_inactive_doc", doc=work_doc.file_name)
            diag_event("onmap_auto_preview_commit_done", doc=work_doc.file_name)
        except Exception as exc:
            if layer_ticket is not None:
                supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=False, reason="exception")
            logging.exception("auto layer preview failed: %s", exc)
            diag_event("onmap_auto_preview_exception", doc=getattr(work_doc, "file_name", None), error=str(exc))
        finally:
            try:
                work_doc.auto_layer_preview_in_progress = False
            except Exception:
                pass

    def _queue_all_onmap_layers(self, work_doc: PdfWorkDocument, visible: bool) -> int:
        changed = 0
        for cfg in self._get_layer_configs(work_doc):
            if int(cfg.get("locked", 0) or 0) == 1:
                continue
            number = cfg.get("number")
            if isinstance(number, int):
                self._queue_onmap_layer_visibility(work_doc, number, visible)
                changed += 1
        return changed

    def _commit_onmap_pending_layers(self, work_doc: PdfWorkDocument) -> bool:
        pending = dict(getattr(work_doc, "onmap_pending_layer_states", {}) or {})
        if not pending:
            diag_event("onmap_layer_commit_skip", doc=work_doc.file_name, reason="no_pending")
            return True
        if bool(getattr(work_doc, "layer_apply_in_progress", False)) or bool(getattr(self, "_rendering", False)):
            diag_event("onmap_layer_commit_requeue", doc=work_doc.file_name, count=len(pending), rendering=bool(getattr(self, "_rendering", False)))
            return False
        work_doc.layer_apply_in_progress = True
        commit_started = time.monotonic()
        pipeline_id = str(getattr(work_doc, "layer_preview_pipeline_id", "") or "")
        configs_for_commit = self._get_layer_configs(work_doc, force=False)
        diag_event("onmap_layer_commit_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, count=len(pending), items=pending)
        ok = True
        for number, visible in sorted(pending.items(), key=lambda item: int(item[0])):
            diag_event("onmap_layer_commit_item", doc=work_doc.file_name, number=int(number), visible=bool(visible))
            if not self._set_pdf_layer_visibility_for_doc(work_doc, int(number), bool(visible)):
                ok = False
                break
        if ok:
            try:
                # set_layer_ui_config() changes the in-memory preview state, but
                # secondary renderers such as QtPdf render a saved temporary file.
                # Persist the same target states into the PDF default OCG config.
                self._sync_persistent_ocg_state_for_doc(work_doc, target_states=pending, configs=configs_for_commit)
            except Exception as exc:
                logging.exception("onmap persistent layer sync failed: %s", exc)
                diag_event("onmap_layer_persistent_sync_failed", doc=work_doc.file_name, error=str(exc))
            work_doc.onmap_pending_layer_states.clear()
            try:
                updated_configs = []
                for cfg in list(configs_for_commit or []):
                    item = dict(cfg)
                    try:
                        number = int(item.get("number", -1))
                        if number in pending:
                            item["on"] = 1 if bool(pending[number]) else 0
                    except Exception:
                        pass
                    updated_configs.append(item)
                if updated_configs:
                    work_doc.layer_configs_cache = updated_configs
                work_doc.layer_state_hash = str(self._pdf_layer_state_hash_from_configs(work_doc, updated_configs or configs_for_commit, pending_override={}))
            except Exception as hash_exc:
                diag_event("onmap_layer_commit_hash_update_failed", doc=work_doc.file_name, error=str(hash_exc))
            diag_event("onmap_layer_commit_done", doc=work_doc.file_name, pipeline_id=pipeline_id, elapsed_ms=int((time.monotonic() - commit_started) * 1000), layer_hash=str(getattr(work_doc, "layer_state_hash", "")))
            self._bump_snapshot_write_generation(work_doc)
        else:
            diag_event("onmap_layer_commit_failed", doc=work_doc.file_name)
        self._clear_render_cache(work_doc)
        # Memory reclamation is deferred until rendering/worker activity is idle.
        if hasattr(self, "_schedule_onmap_idle_gc"):
            self._schedule_onmap_idle_gc()
        try:
            work_doc.layer_apply_in_progress = False
        except Exception:
            pass
        return ok

