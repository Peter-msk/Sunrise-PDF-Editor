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

class OnMapLayerPreviewVisibilityMixin:
    """Split section for OnMapLayerOpsMixin: preview_visibility."""

    def refresh_onmap_preview(self) -> None:
        """Commit queued OCG changes once and request one supervised viewport refresh."""
        work_doc = self.active_doc()
        if work_doc is None:
            return
        supervisor = get_render_task_supervisor(work_doc)
        layer_ticket = None
        try:
            manual_mode = bool(getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False))
            pipeline_started = time.monotonic()
            pipeline_id = f"lp-{id(work_doc)}-{int(time.time() * 1000)}"
            work_doc.layer_preview_pipeline_id = pipeline_id
            decision = supervisor.begin(
                RenderTaskKind.LAYER_COMMIT,
                priority=int(ONMAP_MANUAL_PREVIEW_REQUEST_PRIORITY),
                key=f"manual-layer:{pipeline_id}",
                request_prefix="manual-layer",
                metadata={"manual": True, "pipeline_id": pipeline_id},
            )
            if not decision.allowed or decision.ticket is None:
                diag_event("layer_preview_supervisor_blocked", doc=work_doc.file_name, pipeline_id=pipeline_id, reason=str(decision.reason))
                try:
                    self.statusBar().showMessage("레이어 반영 작업이 이미 진행 중입니다. 잠시 후 다시 시도해 주세요.", 2500)
                except Exception:
                    pass
                return
            layer_ticket = decision.ticket
            if decision.cancelled:
                needs_worker_clear = False
                for cancelled in decision.cancelled:
                    if cancelled.kind == RenderTaskKind.CURRENT_VIEWPORT.value:
                        work_doc.worker_render_inflight = False
                        work_doc.worker_render_request_id = ""
                        needs_worker_clear = True
                    elif cancelled.kind == RenderTaskKind.PREFETCH.value:
                        work_doc.onmap_prefetch_inflight = False
                        work_doc.onmap_prefetch_request_id = ""
                        needs_worker_clear = True
                if needs_worker_clear and hasattr(self, "onmapRenderClearRequested"):
                    self.onmapRenderClearRequested.emit()
                diag_event("layer_preview_obsolete_worker_cancelled", doc=work_doc.file_name, pipeline_id=pipeline_id, cancelled=len(decision.cancelled), supervisor_request_id=layer_ticket.request_id)

            diag_event("layer_preview_button_clicked", doc=work_doc.file_name, pipeline_id=pipeline_id, manual=manual_mode, onmap=bool(getattr(work_doc, "onmap_mode", False)), heavy=bool(getattr(work_doc, "heavy_layer_mode", False)), pending_onmap=len(getattr(work_doc, "onmap_pending_layer_states", {}) or {}), pending_layer=len(getattr(work_doc, "pending_layer_states", {}) or {}))
            diag_event("layer_preview_refresh_requested", doc=work_doc.file_name, pipeline_id=pipeline_id, manual=manual_mode, onmap=bool(getattr(work_doc, "onmap_mode", False)), heavy=bool(getattr(work_doc, "heavy_layer_mode", False)))
            commit_started = time.monotonic()
            diag_event("layer_preview_commit_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, onmap=bool(getattr(work_doc, "onmap_mode", False)), heavy=bool(getattr(work_doc, "heavy_layer_mode", False)), supervisor_request_id=layer_ticket.request_id)
            if getattr(work_doc, "onmap_mode", False):
                if not self._commit_onmap_pending_layers(work_doc):
                    supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=False, reason="commit_failed")
                    layer_ticket = None
                    QMessageBox.warning(self, "온맵 레이어 적용", "대기 중인 레이어 변경을 PDF에 적용하지 못했습니다.\n로그 파일을 확인해 주세요.")
                    self._schedule_layer_panel_refresh(120)
                    return
            else:
                if not self._commit_pdf_layer_batch(work_doc, render_after=False):
                    supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=False, reason="commit_failed")
                    layer_ticket = None
                    QMessageBox.warning(self, "레이어 적용", "대기 중인 레이어 변경을 PDF에 적용하지 못했습니다.\n로그 파일을 확인해 주세요.")
                    self._schedule_layer_panel_refresh(120)
                    return
            supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=True, reason="ocg_committed")
            layer_ticket = None
            commit_elapsed = int((time.monotonic() - commit_started) * 1000)
            work_doc.layer_preview_last_commit_elapsed_ms = commit_elapsed
            diag_event("layer_preview_commit_done", doc=work_doc.file_name, pipeline_id=pipeline_id, elapsed_ms=int(commit_elapsed), layer_hash=str(getattr(work_doc, "layer_state_hash", "")))
            work_doc.onmap_preview_dirty = False
            work_doc.layer_preview_dirty = False
            work_doc.layer_preview_reason = ""
            work_doc.onmap_last_preview_error = ""
            work_doc.layer_state_hash = str(self._pdf_layer_state_hash(work_doc, force=True))
            work_doc.layer_preview_sharp_next_render = False
            work_doc.native_snapshot_required = True
            work_doc.manual_preview_fast_pending = True
            self._clear_render_cache(work_doc)
            try:
                label = getattr(getattr(self, "viewer", None), "page_label", None)
                if label is not None and getattr(label, "_viewport_tile_pixmap", None) is not None:
                    label._viewport_status_text = "레이어 변경 적용됨 / 빠른 뷰포트 갱신 중..."
                    label.update()
            except Exception:
                pass
            try:
                self._render_timer.stop()
                self._render_timer.start(35)
                diag_event("layer_preview_fast_render_scheduled", doc=work_doc.file_name, pipeline_id=pipeline_id, delay_ms=35, total_elapsed_ms=int((time.monotonic() - pipeline_started) * 1000), onmap=bool(getattr(work_doc, "onmap_mode", False)), heavy=bool(getattr(work_doc, "heavy_layer_mode", False)))
            except Exception:
                self.render_current_page(immediate=True)
            try:
                self.statusBar().showMessage("레이어 변경 적용 완료 / 빠른 뷰포트 미리보기를 갱신합니다...")
            except Exception:
                pass
        except Exception as exc:
            if layer_ticket is not None:
                supervisor.complete(RenderTaskKind.LAYER_COMMIT, layer_ticket.request_id, success=False, reason="exception")
            logging.exception("refresh layer preview failed: %s", exc)
            QMessageBox.warning(self, "레이어 미리보기", f"미리보기 갱신을 시작하지 못했습니다.\n\n{exc}")


    def _sync_persistent_ocg_state_for_doc(
        self,
        work_doc: PdfWorkDocument,
        target_states: dict[int, bool] | None = None,
        configs: list[dict] | None = None,
    ) -> bool:
        """Synchronize current layer states into the PDF default OCG config.

        This fixes the case where PyMuPDF preview reflects set_layer_ui_config(),
        but QtPdf temporary-file rendering still shows the original all-layers-on
        state because UI-only changes were not saved into /OCProperties.
        """
        try:
            if configs is None:
                # This is called outside the checkbox itemChanged stack, so a forced
                # query is safe and gives us the current UI layer state after commit.
                configs = self._get_layer_configs(work_doc, force=True)
            ok = sync_persistent_ocg_state_on_target(
                work_doc.doc,
                configs=configs,
                target_states=target_states,
                normalize_fn=self._normalize_layer_name,
                doc_label=getattr(work_doc, "file_name", None),
            )
            if ok:
                try:
                    work_doc.layer_configs_cache_generation = -1
                except Exception:
                    pass
            return ok
        except Exception as exc:
            logging.exception("persistent OCG sync failed: %s", exc)
            diag_event("layer_persistent_sync_exception", doc=getattr(work_doc, "file_name", None), error=str(exc))
            return False

    def _set_pdf_layer_visibility_for_doc(self, work_doc: PdfWorkDocument, number: int, visible: bool) -> bool:
        """Change one PDF layer state using PyMuPDF's UI-layer API.

        Important stability rule for heavy On-Map PDFs:
        - Do not immediately call layer_ui_configs() again inside this low-level
          setter.  On some Windows / PyInstaller / PyMuPDF combinations, querying
          the layer tree while Qt is still handling an itemChanged event can end
          in native termination without a Python traceback.
        - The layer panel refresh is scheduled after the Qt signal stack unwinds.
        """
        setter = getattr(work_doc.doc, "set_layer_ui_config", None)
        if not callable(setter):
            diag_event("layer_set_not_supported", doc=work_doc.file_name, number=number, visible=visible)
            return False
        try:
            action_on = int(getattr(fitz, "PDF_OC_ON", 0))
            action_off = int(getattr(fitz, "PDF_OC_OFF", 2))
            action = action_on if visible else action_off
            work_doc.onmap_layer_change_in_progress = True
            work_doc.onmap_last_layer_event = f"number={number}, visible={visible}, action={action}"
            diag_event("layer_set_begin", doc=work_doc.file_name, number=int(number), visible=bool(visible), action=int(action))
            setter(int(number), action)
            try:
                work_doc.layer_configs_cache_generation = -1
            except Exception:
                pass
            # Keep the low-level OCG mutation isolated: no Qt tree refresh, no
            # immediate layer_ui_configs() query, and no rendering from this method.
            # P0-1: gc.collect() was previously called here on *every* toggled
            # layer, so a multi-layer batch commit forced N full collections on
            # the GUI thread.  It is now called once per batch at the commit call
            # sites (_commit_onmap_pending_layers / _commit_pdf_layer_batch).
            # Avoid immediate expensive layer tree re-read.  Just invalidate preview
            # and rendering cache now; a deferred panel refresh will query states.
            work_doc.render_generation += 1
            work_doc.layer_state_hash = f"pending-{work_doc.render_generation}-{int(time.time() * 1000)}"
            # Do not clear the native worker/snapshot for every item during a
            # multi-layer transaction.  The caller clears once after the whole
            # batch is committed.
            diag_event("layer_set_done", doc=work_doc.file_name, number=int(number), visible=bool(visible), generation=work_doc.render_generation, cache_clear_deferred=True)
            return True
        except Exception as exc:
            logging.exception("set_layer_ui_config failed number=%s visible=%s: %s", number, visible, exc)
            diag_event("layer_set_exception", doc=work_doc.file_name, number=number, visible=visible, error=str(exc))
            return False
        finally:
            try:
                work_doc.onmap_layer_change_in_progress = False
            except Exception:
                pass

    def set_pdf_layer_visibility(self, number: int, visible: bool) -> None:
        work_doc = self.active_doc()
        if work_doc is None:
            return
        diag_event("ui_layer_toggle_received", doc=work_doc.file_name, number=number, visible=visible, onmap=bool(getattr(work_doc, "onmap_mode", False)))
        if getattr(work_doc, "onmap_mode", False):
            self._queue_onmap_layer_visibility(work_doc, number, visible)
            self._schedule_layer_preview_dirty_lightweight(work_doc, "레이어 표시 상태를 대기 변경으로 저장했습니다.")
            if self._onmap_auto_preview_enabled(work_doc):
                self._schedule_onmap_auto_layer_preview(work_doc)
            return

        # Heavy layered PDFs share the transactional boundary. If automatic
        # reflection is allowed, rapid clicks are coalesced; otherwise the previous
        # manual [미리보기 갱신] fallback remains available.
        self._queue_pdf_layer_visibility(work_doc, number, visible)
        if getattr(work_doc, "heavy_layer_mode", False):
            self._schedule_layer_preview_dirty_lightweight(work_doc, "대용량 레이어 변경을 대기 저장했습니다.")
            if self._onmap_auto_preview_enabled(work_doc):
                self._schedule_onmap_auto_layer_preview(work_doc)
            return

        # Normal layered PDFs use short delayed batch commit.
        self._schedule_pdf_layer_batch_commit(work_doc, LAYER_BATCH_COMMIT_DELAY_MS)

    def set_all_pdf_layers(self, visible: bool) -> None:
        work_doc = self.active_doc()
        if work_doc is None:
            return
        configs = self._get_layer_configs(work_doc)
        if not configs:
            QMessageBox.information(self, "레이어 제어", "켜고 끌 수 있는 레이어가 없습니다.")
            return
        if getattr(work_doc, "onmap_mode", False):
            changed = self._queue_all_onmap_layers(work_doc, visible)
            self._schedule_layer_panel_refresh(120)
            self._mark_layer_preview_dirty(work_doc, f"레이어 {changed}개를 {'켰습니다' if visible else '껐습니다'} 상태로 대기 저장했습니다.")
            if self._onmap_auto_preview_enabled(work_doc):
                self._schedule_onmap_auto_layer_preview(work_doc)
            return

        changed = 0
        for cfg in configs:
            if int(cfg.get("locked", 0) or 0) == 1:
                continue
            number = cfg.get("number")
            if isinstance(number, int):
                self._queue_pdf_layer_visibility(work_doc, number, visible)
                changed += 1
        if changed <= 0:
            QMessageBox.information(self, "레이어 제어", "변경 가능한 레이어가 없습니다.")
            return
        self._schedule_layer_panel_refresh(120)
        if getattr(work_doc, "heavy_layer_mode", False):
            self._mark_layer_preview_dirty(work_doc, f"레이어 {changed}개를 {'켰습니다' if visible else '껐습니다'} 상태로 대기 저장했습니다.")
            if self._onmap_auto_preview_enabled(work_doc):
                self._schedule_onmap_auto_layer_preview(work_doc)
            return
        self._schedule_pdf_layer_batch_commit(work_doc, 120)
        self.statusBar().showMessage(f"레이어 {changed}개를 {'켰습니다' if visible else '껐습니다'} 상태로 대기 저장했습니다. 곧 한 번에 반영합니다.")

