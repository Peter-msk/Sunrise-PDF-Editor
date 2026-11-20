from __future__ import annotations

from ...common import *
from ...secure_io import document_descriptor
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

class OnMapProfileSnapshotWriterMixin:
    """Split section for OnMapProfileOpsMixin: snapshot_writer."""

    def _find_doc_by_snapshot_token(self, token: str) -> PdfWorkDocument | None:
        try:
            for wd in list(getattr(self, "work_docs", []) or []):
                if str(getattr(wd, "snapshot_write_token", "")) == str(token):
                    return wd
        except Exception:
            pass
        return None

    def _bump_snapshot_write_generation(self, work_doc: PdfWorkDocument) -> None:
        """Capture the current committed layer state as the next write target.

        Called right after a layer batch commit.  Stores an immutable copy of
        the target states + configs so the background writer never touches the
        live document.  Latest-wins is enforced via the generation counter.
        """
        try:
            configs = self._get_layer_configs(work_doc, force=False)
            target_states = {}
            for cfg in list(configs or []):
                try:
                    number = int(cfg.get("number", -1))
                except Exception:
                    continue
                if number >= 0:
                    target_states[number] = int(cfg.get("on", 0) or 0) == 1
            work_doc.snapshot_write_generation = int(getattr(work_doc, "snapshot_write_generation", 0) or 0) + 1
            work_doc.snapshot_write_pending_payload = {
                "target_states": target_states,
                "configs": [dict(x) for x in list(configs or [])],
                "layer_hash": str(getattr(work_doc, "layer_state_hash", "") or ""),
            }
            diag_event("snapshot_write_generation_bumped", doc=work_doc.file_name, generation=int(work_doc.snapshot_write_generation), layers=len(target_states))
        except Exception as exc:
            diag_event("snapshot_write_generation_bump_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))

    def _start_async_snapshot_write(self, work_doc: PdfWorkDocument) -> bool:
        """Launch (or coalesce into) a background snapshot write.

        Returns True if a write is now in flight (either just started or already
        running for a newer/equal generation), False if async is unavailable and
        the caller should fall back to the synchronous path.
        """
        if work_doc is None:
            return False
        if not bool(ONMAP_SNAPSHOT_ASYNC_WRITE_ENABLED):
            return False
        # Secure snapshots must serialize the current GUI-owned fitz.Document
        # so structural edits are preserved.  Never hand that live document to
        # a QThread; the secure branch intentionally falls back to the bounded
        # synchronous in-memory serializer.  Normal On-Map async writes remain
        # unchanged.
        if bool(getattr(work_doc, "is_secure_direct", False)):
            return False
        if bool(getattr(work_doc, "snapshot_write_in_progress", False)):
            # A write is already running.  Its finish handler compares generations
            # and will automatically re-run for the latest pending payload.
            diag_event("snapshot_write_async_coalesced", doc=work_doc.file_name, generation=int(getattr(work_doc, "snapshot_write_generation", 0) or 0))
            return True
        payload = dict(getattr(work_doc, "snapshot_write_pending_payload", {}) or {})
        if not payload:
            return False
        supervisor = get_render_task_supervisor(work_doc)
        snapshot_ticket = None
        try:
            if not bool(getattr(work_doc, "is_secure_direct", False)) and not Path(work_doc.path).exists():
                return False
            start_decision = supervisor.begin(
                RenderTaskKind.SNAPSHOT_WRITE,
                priority=120,
                key=f"snapshot:{int(getattr(work_doc, 'snapshot_write_generation', 0) or 0)}",
                request_prefix="snapshot",
                metadata={"generation": int(getattr(work_doc, "snapshot_write_generation", 0) or 0)},
            )
            if not start_decision.allowed or start_decision.ticket is None:
                diag_event("snapshot_write_supervisor_blocked", doc=work_doc.file_name, reason=str(start_decision.reason))
                return True if bool(getattr(work_doc, "snapshot_write_in_progress", False)) else False
            snapshot_ticket = start_decision.ticket
            work_doc.snapshot_supervisor_request_id = str(snapshot_ticket.request_id)
            token = f"snap:{id(work_doc)}:{int(time.time() * 1000)}"
            work_doc.snapshot_write_token = token
            work_doc.snapshot_write_in_progress = True
            generation = int(getattr(work_doc, "snapshot_write_generation", 0) or 0)
            layer_hash = str(payload.get("layer_hash", "") or getattr(work_doc, "layer_state_hash", "") or "no-layer-hash")
            key_source = "|".join([
                str(self._onmap_document_cache_key(work_doc)),
                str(layer_hash),
                "worker-layer-state-snapshot-v2",
            ])
            expected_snapshot_key = hashlib.sha256(key_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
            cache_dir = "" if bool(getattr(work_doc, "is_secure_direct", False)) else str(snapshot_session_cache_dir(f"async:{id(work_doc)}"))
            source_desc = document_descriptor(getattr(work_doc, "secure_source", None)) if bool(getattr(work_doc, "is_secure_direct", False)) else {}
            thread = QThread(self)
            worker = _SnapshotWriteWorker(
                token=token,
                doc_token=token,
                generation=generation,
                source_path=str(work_doc.path),
                base_path=str(getattr(work_doc, "snapshot_base_path", "") or ""),
                base_sig=str(getattr(work_doc, "snapshot_base_sig", "") or ""),
                incr_count=int(getattr(work_doc, "snapshot_write_incr_count", 0) or 0),
                target_states=dict(payload.get("target_states", {}) or {}),
                configs=list(payload.get("configs", []) or []),
                layer_hash=layer_hash,
                cache_dir=cache_dir,
                doc_label=str(getattr(work_doc, "file_name", "") or ""),
                output_key=expected_snapshot_key,
                source_descriptor=source_desc,
            )
            worker.moveToThread(thread)
            thread.started.connect(worker.run)
            worker.finished.connect(self._handle_snapshot_write_done)
            worker.failed.connect(self._handle_snapshot_write_failed)
            worker.finished.connect(thread.quit)
            worker.failed.connect(thread.quit)
            worker.finished.connect(worker.deleteLater)
            worker.failed.connect(worker.deleteLater)
            thread.finished.connect(thread.deleteLater)
            if not hasattr(self, "_snapshot_write_threads"):
                self._snapshot_write_threads = []
            self._snapshot_write_threads.append((thread, worker, token))
            work_doc.snapshot_write_thread = thread
            work_doc.snapshot_write_worker = worker

            def _cleanup(tok=token):
                try:
                    self._snapshot_write_threads = [x for x in getattr(self, "_snapshot_write_threads", []) if str(x[2]) != str(tok)]
                except Exception:
                    pass
            thread.finished.connect(_cleanup)
            diag_event("snapshot_write_async_start", doc=work_doc.file_name, token=token, generation=int(generation), key=str(expected_snapshot_key))
            thread.start()
            return True
        except Exception as exc:
            try:
                work_doc.snapshot_write_in_progress = False
            except Exception:
                pass
            if snapshot_ticket is not None:
                supervisor.complete(RenderTaskKind.SNAPSHOT_WRITE, snapshot_ticket.request_id, success=False, reason="start_exception")
            try:
                work_doc.snapshot_supervisor_request_id = ""
            except Exception:
                pass
            diag_event("snapshot_write_async_start_failed", doc=getattr(work_doc, "file_name", None), error=str(exc))
            return False

    def _handle_snapshot_write_done(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("token", ""))
        work_doc = self._find_doc_by_snapshot_token(token)
        if work_doc is None:
            try:
                orphan = data.get("document_buffer")
                if orphan is not None:
                    orphan.close()
            except Exception:
                pass
            diag_event("snapshot_write_done_stale_doc", token=token)
            return
        work_doc.snapshot_write_in_progress = False
        work_doc.snapshot_write_thread = None
        work_doc.snapshot_write_worker = None
        supervisor = get_render_task_supervisor(work_doc)
        supervisor_request_id = str(getattr(work_doc, "snapshot_supervisor_request_id", "") or "")
        if supervisor_request_id:
            supervisor.complete(RenderTaskKind.SNAPSHOT_WRITE, supervisor_request_id, success=True, reason="snapshot_written")
        work_doc.snapshot_supervisor_request_id = ""
        secure_memory_snapshot = bool(data.get("secure_memory_snapshot", False))
        # Normal documents keep the existing incremental base-copy contract.
        # Secure documents never adopt a disk base path.
        work_doc.snapshot_base_path = "" if secure_memory_snapshot else str(data.get("base_path", "") or "")
        work_doc.snapshot_base_sig = "" if secure_memory_snapshot else str(data.get("base_sig", "") or "")
        work_doc.snapshot_write_incr_count = 0 if secure_memory_snapshot else int(data.get("incr_count", 0) or 0)

        result_gen = int(data.get("generation", -1))
        latest_gen = int(getattr(work_doc, "snapshot_write_generation", 0) or 0)
        if result_gen != latest_gen:
            # A newer layer commit arrived while writing.  Discard this result and
            # re-run for the latest pending payload (latest-wins).
            diag_event("snapshot_write_stale_discarded", doc=work_doc.file_name, result_gen=result_gen, latest_gen=latest_gen)
            try:
                stale_buffer = data.get("document_buffer")
                if stale_buffer is not None:
                    stale_buffer.close()
            except Exception:
                pass
            self._start_async_snapshot_write(work_doc)
            return

        if secure_memory_snapshot:
            new_buffer = data.get("document_buffer")
            if new_buffer is None:
                self._handle_snapshot_write_failed({
                    "token": token,
                    "error": "secure snapshot worker returned no document mapping",
                    "traceback": "",
                })
                return
            old_buffer = getattr(work_doc, "secure_snapshot_source", None)
            if old_buffer is not None and old_buffer is not new_buffer:
                try:
                    old_buffer.close()
                except Exception:
                    pass
            work_doc.secure_snapshot_source = new_buffer
            work_doc.secure_document_generation = int(getattr(new_buffer, "generation", result_gen) or result_gen)
            work_doc.secure_last_snapshot_generation = int(work_doc.secure_document_generation)
            work_doc.secure_last_snapshot_elapsed_ms = int(data.get("elapsed_ms", 0) or 0)
            work_doc.secure_last_snapshot_bytes = int(data.get("snapshot_bytes", getattr(new_buffer, "size", 0)) or 0)
        work_doc.worker_preview_path = "" if secure_memory_snapshot else str(data.get("output_path", "") or "")
        work_doc.worker_preview_key = str(data.get("output_key", "") or "")
        work_doc.worker_preview_source_path = "" if secure_memory_snapshot else str(data.get("output_path", "") or "")
        work_doc.snapshot_write_applied_generation = result_gen
        diag_event("snapshot_write_done", doc=work_doc.file_name, generation=result_gen, path=str(work_doc.worker_preview_path), incr_count=int(work_doc.snapshot_write_incr_count), elapsed_ms=int(data.get("elapsed_ms", 0) or 0), secure_memory_snapshot=secure_memory_snapshot, snapshot_bytes=int(data.get("snapshot_bytes", 0) or 0))

        # Fire the deferred tile submission that was waiting on this snapshot.
        pending = dict(getattr(work_doc, "pending_tile_render_args", {}) or {})
        if pending and self.active_doc() is work_doc and hasattr(self, "_submit_worker_viewport_tile_with_snapshot"):
            try:
                work_doc.pending_tile_render_args = {}
                self._submit_worker_viewport_tile_with_snapshot(
                    work_doc,
                    snapshot_path=str(work_doc.worker_preview_path),
                    snapshot_key=str(work_doc.worker_preview_key),
                    **pending,
                )
            except Exception as exc:
                diag_event("snapshot_write_pending_submit_failed", doc=work_doc.file_name, error=str(exc))

    def _handle_snapshot_write_failed(self, result: object) -> None:
        data = dict(result or {})
        token = str(data.get("token", ""))
        work_doc = self._find_doc_by_snapshot_token(token)
        if work_doc is None:
            diag_event("snapshot_write_failed_stale_doc", token=token, error=str(data.get("error", "")))
            return
        work_doc.snapshot_write_in_progress = False
        work_doc.snapshot_write_thread = None
        work_doc.snapshot_write_worker = None
        supervisor = get_render_task_supervisor(work_doc)
        supervisor_request_id = str(getattr(work_doc, "snapshot_supervisor_request_id", "") or "")
        if supervisor_request_id:
            supervisor.note_failure(RenderTaskKind.SNAPSHOT_WRITE, supervisor_request_id, terminal_after=1, base_delay_ms=0, max_delay_ms=0, reason=str(data.get("error", "") or "snapshot_failed"))
        work_doc.snapshot_supervisor_request_id = ""
        diag_event("snapshot_write_failed", doc=work_doc.file_name, error=str(data.get("error", "")), traceback=str(data.get("traceback", "")))
        # Fall back to a synchronous snapshot + immediate render so the user is
        # never left without a preview after a failed background write.
        try:
            if self.active_doc() is work_doc:
                self.render_current_page(immediate=True)
        except Exception:
            pass

    def _shutdown_snapshot_write_threads(self, work_doc: PdfWorkDocument | None = None) -> None:
        """Join background snapshot threads on document close / app shutdown."""
        entries = list(getattr(self, "_snapshot_write_threads", []) or [])
        for thread, worker, token in entries:
            if work_doc is not None:
                wd = self._find_doc_by_snapshot_token(token)
                if wd is not work_doc:
                    continue
            try:
                wd = self._find_doc_by_snapshot_token(token)
                if wd is not None:
                    supervisor = get_render_task_supervisor(wd)
                    req = str(getattr(wd, "snapshot_supervisor_request_id", "") or "")
                    if req:
                        supervisor.cancel(RenderTaskKind.SNAPSHOT_WRITE, req, reason="snapshot_shutdown")
                        wd.snapshot_supervisor_request_id = ""
                thread.quit()
                if not thread.wait(2000):
                    thread.terminate()
                    thread.wait(1000)
            except Exception:
                pass
        try:
            if work_doc is None:
                self._snapshot_write_threads = []
            else:
                self._snapshot_write_threads = [x for x in getattr(self, "_snapshot_write_threads", []) if self._find_doc_by_snapshot_token(x[2]) is not work_doc]
        except Exception:
            pass

