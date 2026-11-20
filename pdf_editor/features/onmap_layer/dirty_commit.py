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

class OnMapLayerDirtyCommitMixin:
    """Split section for OnMapLayerOpsMixin: dirty_commit."""

    def _mark_layer_preview_dirty(self, work_doc: PdfWorkDocument | None = None, reason: str = "레이어 상태가 변경되었습니다.") -> None:
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return
        try:
            work_doc.onmap_preview_dirty = True
            work_doc.layer_preview_dirty = True
            work_doc.layer_preview_reason = str(reason or "레이어 상태가 변경되었습니다.")
            transactional = bool(ONMAP_LAYER_TRANSACTION_STABLE_HASH and (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False)) and (getattr(work_doc, "onmap_pending_layer_states", {}) or getattr(work_doc, "pending_layer_states", {})))
            if not transactional:
                work_doc.render_generation += 1
                self._clear_render_cache(work_doc)
            diag_event(
                "layer_preview_dirty",
                doc=work_doc.file_name,
                reason=work_doc.layer_preview_reason,
                generation=work_doc.render_generation,
                onmap=bool(getattr(work_doc, "onmap_mode", False)),
                heavy=bool(getattr(work_doc, "heavy_layer_mode", False)),
                transactional=bool(transactional),
            )
            if hasattr(self, "statusBar"):
                label = pdf_fast_path_label(work_doc)
                if self._onmap_auto_preview_enabled(work_doc):
                    self.statusBar().showMessage(f"{label}: {reason} 잠시 후 자동 반영합니다.")
                else:
                    self.statusBar().showMessage(f"{label}: {reason} [미리보기 갱신]을 눌러 반영하세요.")
            self._update_onmap_layer_panel_summary_only(work_doc)
        except Exception:
            pass

    def _mark_onmap_preview_dirty(self, work_doc: PdfWorkDocument | None = None, reason: str = "레이어 상태가 변경되었습니다.") -> None:
        self._mark_layer_preview_dirty(work_doc, reason)

    def _schedule_layer_preview_dirty_lightweight(self, work_doc: PdfWorkDocument | None = None, reason: str = "레이어 상태가 변경되었습니다.") -> None:
        """Coalesce frequent layer checkbox updates into one lightweight UI update.

        Step 2 keeps checkbox interaction cheap: queue the layer state immediately,
        mark the document dirty immediately, but postpone the status/summary update
        so a multi-layer click sequence does not repeatedly rebuild side-panel text
        or touch render-cache state.  Actual PDF OCG commit remains behind the
        manual [미리보기 갱신] boundary unless auto-preview is explicitly enabled.
        """
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return
        try:
            work_doc.onmap_preview_dirty = True
            work_doc.layer_preview_dirty = True
            work_doc.layer_preview_reason = str(reason or "레이어 상태가 변경되었습니다.")
            setattr(work_doc, "_pending_layer_dirty_reason", work_doc.layer_preview_reason)
            setattr(work_doc, "_pending_layer_dirty_count", int(getattr(work_doc, "_pending_layer_dirty_count", 0) or 0) + 1)
            if not bool(ONMAP_LIGHTWEIGHT_LAYER_INPUT_ENABLED):
                self._mark_layer_preview_dirty(work_doc, work_doc.layer_preview_reason)
                return
            timer = getattr(work_doc, "_layer_dirty_mark_timer", None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                setattr(work_doc, "_layer_dirty_mark_timer", timer)
            try:
                timer.timeout.disconnect()
            except Exception:
                pass
            def _flush_dirty(wd=work_doc):
                try:
                    reason_text = str(getattr(wd, "_pending_layer_dirty_reason", "") or "레이어 상태가 변경되었습니다.")
                    count = int(getattr(wd, "_pending_layer_dirty_count", 0) or 0)
                    setattr(wd, "_pending_layer_dirty_count", 0)
                    self._mark_layer_preview_dirty(wd, reason_text)
                    diag_event("layer_preview_dirty_lightweight_flushed", doc=wd.file_name, count=int(count), onmap=bool(getattr(wd, "onmap_mode", False)), heavy=bool(getattr(wd, "heavy_layer_mode", False)))
                except Exception as exc:
                    diag_event("layer_preview_dirty_lightweight_flush_failed", doc=getattr(wd, "file_name", None), error=str(exc))
            timer.timeout.connect(_flush_dirty)
            timer.stop()
            timer.start(max(60, int(ONMAP_LAYER_DIRTY_MARK_DELAY_MS)))
            try:
                if hasattr(self, "statusBar"):
                    label = pdf_fast_path_label(work_doc)
                    self.statusBar().showMessage(f"{label}: 레이어 변경 대기 중... [미리보기 갱신]에서 한 번에 반영")
            except Exception:
                pass
            diag_event("layer_preview_dirty_lightweight_scheduled", doc=work_doc.file_name, pending_onmap=len(getattr(work_doc, "onmap_pending_layer_states", {}) or {}), pending_layer=len(getattr(work_doc, "pending_layer_states", {}) or {}))
        except Exception as exc:
            diag_event("layer_preview_dirty_lightweight_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _queue_pdf_layer_visibility(self, work_doc: PdfWorkDocument, number: int, visible: bool) -> None:
        """Queue a normal PDF layer change without immediately mutating/rendering.

        Users often toggle several OCG layers rapidly.  Calling
        set_layer_ui_config() and re-rendering for every click is both slow and
        risky on large layered PDFs, not only On-Map files.
        """
        try:
            work_doc.pending_layer_states[int(number)] = bool(visible)
            work_doc.layer_apply_pending = True
            work_doc.layer_last_apply_event = f"queued number={int(number)}, visible={bool(visible)}"
            work_doc.render_generation += 1
            work_doc.layer_state_hash = f"layer-pending-{work_doc.render_generation}-{int(time.time() * 1000)}"
            self._clear_render_cache(work_doc)
            diag_event("layer_batch_queued", doc=work_doc.file_name, number=int(number), visible=bool(visible), pending=len(work_doc.pending_layer_states))
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage(f"레이어 변경 {len(work_doc.pending_layer_states)}개 대기 중... 잠시 후 한 번에 반영합니다.")
        except Exception as exc:
            logging.exception("queue pdf layer failed: %s", exc)
            diag_event("layer_batch_queue_exception", doc=getattr(work_doc, "file_name", None), number=number, visible=visible, error=str(exc))

    def _schedule_pdf_layer_batch_commit(self, work_doc: PdfWorkDocument, delay_ms: int | None = None) -> None:
        """Debounce normal PDF layer commits.

        A new click while the timer is pending resets the timer, so a rapid
        click sequence becomes one commit.  On-Map uses the stronger manual
        [미리보기 갱신] boundary and does not use this automatic path.
        """
        if work_doc is None or getattr(work_doc, "onmap_mode", False):
            return
        delay = int(delay_ms if delay_ms is not None else LAYER_BATCH_COMMIT_DELAY_MS)
        delay = max(80, min(int(LAYER_BATCH_COMMIT_MAX_DELAY_MS), delay))
        # Use a per-document timer. QTimer must live long enough and in the UI thread.
        timer = getattr(work_doc, "_layer_batch_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda wd=work_doc: self._commit_pdf_layer_batch(wd))
            setattr(work_doc, "_layer_batch_timer", timer)
        try:
            timer.stop()
            timer.start(delay)
            diag_event("layer_batch_commit_scheduled", doc=work_doc.file_name, delay=delay, pending=len(getattr(work_doc, "pending_layer_states", {}) or {}))
        except Exception as exc:
            logging.exception("schedule pdf layer batch failed: %s", exc)
            diag_event("layer_batch_schedule_exception", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _commit_pdf_layer_batch(self, work_doc: PdfWorkDocument | None = None, render_after: bool = True) -> bool:
        """Apply all queued normal PDF layer changes, then optionally render once."""
        work_doc = work_doc or self.active_doc()
        if work_doc is None:
            return True
        if getattr(work_doc, "onmap_mode", False):
            return self._commit_onmap_pending_layers(work_doc)
        pending = dict(getattr(work_doc, "pending_layer_states", {}) or {})
        if not pending:
            try:
                work_doc.layer_apply_pending = False
            except Exception:
                pass
            diag_event("layer_batch_commit_skip", doc=getattr(work_doc, "file_name", None), reason="no_pending")
            return True
        if bool(getattr(work_doc, "layer_apply_in_progress", False)):
            # Commit is already running. Keep the pending states and retry soon.
            diag_event("layer_batch_commit_requeue", doc=work_doc.file_name, pending=len(pending), reason="apply_in_progress")
            self._schedule_pdf_layer_batch_commit(work_doc, 220)
            return False
        if bool(getattr(self, "_rendering", False)):
            # Never mutate OCG state while PyMuPDF is rendering a page from the same
            # document.  This prevents native crashes that do not surface as Python
            # exceptions.
            diag_event("layer_batch_commit_requeue", doc=work_doc.file_name, pending=len(pending), reason="rendering_in_progress")
            self._schedule_pdf_layer_batch_commit(work_doc, 300)
            return False
        work_doc.layer_apply_in_progress = True
        commit_started = time.monotonic()
        pipeline_id = str(getattr(work_doc, "layer_preview_pipeline_id", "") or "")
        configs_for_commit = self._get_layer_configs(work_doc, force=False)
        diag_event("layer_batch_commit_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, count=len(pending), items=pending)
        ok = True
        applied = 0
        try:
            for number, visible in sorted(pending.items(), key=lambda item: int(item[0])):
                diag_event("layer_batch_commit_item", doc=work_doc.file_name, number=int(number), visible=bool(visible))
                if self._set_pdf_layer_visibility_for_doc(work_doc, int(number), bool(visible)):
                    applied += 1
                else:
                    ok = False
                    break
            if ok:
                try:
                    self._sync_persistent_ocg_state_for_doc(work_doc, target_states=pending, configs=configs_for_commit)
                except Exception as exc:
                    logging.exception("batch persistent layer sync failed: %s", exc)
                    diag_event("layer_batch_persistent_sync_failed", doc=work_doc.file_name, error=str(exc))
                # Clear only the states we actually attempted. If the user clicked
                # again during the commit, newer states remain and are scheduled
                # for the next short batch.
                for number in pending.keys():
                    try:
                        work_doc.pending_layer_states.pop(int(number), None)
                    except Exception:
                        pass
                work_doc.layer_apply_pending = bool(work_doc.pending_layer_states)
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
                    work_doc.layer_state_hash = self._pdf_layer_state_hash_from_configs(work_doc, updated_configs or configs_for_commit, pending_override={})
                except Exception as hash_exc:
                    diag_event("layer_batch_commit_hash_update_failed", doc=work_doc.file_name, error=str(hash_exc))
                self._clear_render_cache(work_doc)
                # Memory reclamation is deferred until rendering/worker activity is idle.
                if hasattr(self, "_schedule_onmap_idle_gc"):
                    self._schedule_onmap_idle_gc()
                diag_event("layer_batch_commit_done", doc=work_doc.file_name, pipeline_id=pipeline_id, applied=applied, remaining=len(work_doc.pending_layer_states), elapsed_ms=int((time.monotonic() - commit_started) * 1000), layer_hash=str(getattr(work_doc, "layer_state_hash", "")))
                self._bump_snapshot_write_generation(work_doc)
            else:
                diag_event("layer_batch_commit_failed", doc=work_doc.file_name, applied=applied)
                QMessageBox.warning(self, "레이어 제어", "레이어 변경을 한 번에 적용하는 중 실패했습니다.\n로그 파일을 확인해 주세요.")
                self._schedule_layer_panel_refresh(180)
                return False
        except Exception as exc:
            logging.exception("commit pdf layer batch failed: %s", exc)
            diag_event("layer_batch_commit_exception", doc=getattr(work_doc, "file_name", None), error=str(exc))
            QMessageBox.warning(self, "레이어 제어", f"레이어 변경 적용 중 오류가 발생했습니다.\n\n{exc}")
            return False
        finally:
            try:
                work_doc.layer_apply_in_progress = False
            except Exception:
                pass
        self._schedule_layer_panel_refresh(180)
        if getattr(work_doc, "pending_layer_states", None):
            self._schedule_pdf_layer_batch_commit(work_doc, 220)
        else:
            if self.active_doc() is work_doc:
                if render_after:
                    self.render_current_page(immediate=False)
                if hasattr(self, "statusBar"):
                    suffix = " 화면을 갱신합니다." if render_after else " [미리보기 갱신]에서 화면을 갱신합니다."
                    self.statusBar().showMessage(f"레이어 변경 {applied}개를 한 번에 반영했습니다.{suffix}")
            else:
                diag_event("layer_batch_commit_done_inactive_doc", doc=work_doc.file_name, applied=applied)
        return ok

