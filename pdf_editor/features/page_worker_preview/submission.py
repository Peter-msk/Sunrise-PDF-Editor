from __future__ import annotations

from ._imports import *

class PageWorkerSubmissionMixin:
    def _submit_worker_viewport_tile(
        self,
        doc: PdfWorkDocument,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        visible: tuple[int, int, int, int],
        tile_rect: tuple[int, int, int, int],
        tile_key: str,
    ) -> bool:
        """Submit one latest-wins viewport tile request to the worker queue."""
        try:
            submit_started = time.monotonic()
            pipeline_id = str(getattr(doc, "layer_preview_pipeline_id", "") or "")
            if not self._onmap_worker_preview_allowed(doc):
                return False
            submit_key = self._onmap_high_res_request_key(tile_key, tile_rect)
            try:
                now = time.monotonic()
                last_key = str(getattr(doc, "high_res_worker_last_key", "") or "")
                last_ts = float(getattr(doc, "high_res_worker_last_ts", 0.0) or 0.0)
                cooldown_ms = int(ONMAP_HIGH_RES_SUBMIT_COOLDOWN_MS)
                if bool(getattr(doc, "worker_render_inflight", False)) and last_key == submit_key and cooldown_ms > 0 and (now - last_ts) * 1000.0 < float(cooldown_ms):
                    diag_event("onmap_high_res_submit_coalesced", doc=doc.file_name, key=submit_key, cooldown_ms=int(cooldown_ms))
                    return True
            except Exception:
                pass
            # Layer-atlas fast path: if a self-validated On-Map layer atlas is
            # ready, submit the tile immediately without first materializing a
            # new worker-preview snapshot. The atlas request is routed to the
            # MuPDF process and marked atlas_required, so a render failure is not
            # allowed to silently fall back to a stale layer snapshot.
            if (
                bool(ONMAP_LAYER_ATLAS_ENABLED)
                and int(page_index) == 0
                and str(getattr(doc, "layer_atlas_status", "")) == "ready"
                and str(getattr(doc, "layer_atlas_path", "") or "")
            ):
                try:
                    active_pairs = self._compute_atlas_active_pairs(doc)
                except Exception as atlas_pair_exc:
                    active_pairs = []
                    diag_event("worker_tile_atlas_fast_pairs_failed", doc=doc.file_name, error=str(atlas_pair_exc))
                if active_pairs:
                    diag_event("worker_tile_atlas_fast_path", doc=doc.file_name, layers=len(active_pairs), pipeline_id=pipeline_id)
                    return self._submit_worker_viewport_tile_with_snapshot(
                        doc,
                        page_index=page_index,
                        zoom=zoom,
                        canvas_width=canvas_width,
                        canvas_height=canvas_height,
                        visible=visible,
                        tile_rect=tile_rect,
                        tile_key=tile_key,
                        snapshot_path="",
                        snapshot_key=f"atlas:{getattr(doc, 'layer_atlas_sig', '')}:{getattr(doc, 'layer_state_hash', '')}",
                    )

            # Snapshot acquisition (P2): if a fresh snapshot must be written and
            # async writes are enabled, defer the actual tile submit until the
            # background writer finishes.  If the current worker_preview snapshot
            # already matches the committed layer state, the sync entry point
            # returns immediately (cache hit) and we proceed inline.
            snapshot_ready = self._acquire_worker_snapshot_or_defer(
                doc,
                pending_args={
                    "page_index": page_index,
                    "zoom": zoom,
                    "canvas_width": canvas_width,
                    "canvas_height": canvas_height,
                    "visible": visible,
                    "tile_rect": tile_rect,
                    "tile_key": tile_key,
                },
            )
            if snapshot_ready is None:
                # Deferred to background writer; keep the existing tile on screen.
                diag_event("worker_tile_submit_deferred_snapshot", doc=doc.file_name, pipeline_id=pipeline_id)
                return True
            snapshot_path, snapshot_key = snapshot_ready
            return self._submit_worker_viewport_tile_with_snapshot(
                doc,
                page_index=page_index,
                zoom=zoom,
                canvas_width=canvas_width,
                canvas_height=canvas_height,
                visible=visible,
                tile_rect=tile_rect,
                tile_key=tile_key,
                snapshot_path=snapshot_path,
                snapshot_key=snapshot_key,
            )
        except Exception as exc:
            diag_event("worker_tile_submit_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            try:
                doc.worker_render_inflight = False
            except Exception:
                pass
            return False

    def _submit_onmap_prefetch_neighbor(
        self,
        doc: PdfWorkDocument,
        *,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        tile_rect: tuple[int, int, int, int],
        base_key: str,
    ) -> bool:
        """Submit one low-priority neighbor tile without touching visible state."""
        supervisor = get_render_task_supervisor(doc)
        allowed, block_reason = supervisor.can_start(RenderTaskKind.PREFETCH)
        if not allowed:
            diag_event("onmap_prefetch_supervisor_blocked", doc=doc.file_name, reason=str(block_reason))
            return False
        snapshot_path = ""
        snapshot_key = ""
        if (
            bool(ONMAP_LAYER_ATLAS_ENABLED)
            and int(page_index) == 0
            and str(getattr(doc, "layer_atlas_status", "")) == "ready"
            and str(getattr(doc, "layer_atlas_path", "") or "")
        ):
            snapshot_key = f"atlas:{getattr(doc, 'layer_atlas_sig', '')}:{getattr(doc, 'layer_state_hash', '')}"
        else:
            snapshot_path = str(getattr(doc, "worker_preview_path", "") or "")
            snapshot_key = str(getattr(doc, "worker_preview_key", "") or "")
            if not snapshot_key or (snapshot_path and not Path(snapshot_path).exists()):
                diag_event("onmap_prefetch_skip_snapshot_unavailable", doc=doc.file_name)
                return False
        return self._submit_worker_viewport_tile_with_snapshot(
            doc,
            page_index=int(page_index),
            zoom=float(zoom),
            canvas_width=int(canvas_width),
            canvas_height=int(canvas_height),
            visible=tuple(int(v) for v in tile_rect),
            tile_rect=tuple(int(v) for v in tile_rect),
            tile_key=str(base_key),
            snapshot_path=snapshot_path,
            snapshot_key=snapshot_key,
            request_kind_override="prefetch_neighbor",
            request_priority_override=int(ONMAP_PREFETCH_REQUEST_PRIORITY),
            prefetch=True,
        )

    def _acquire_worker_snapshot_or_defer(self, doc: PdfWorkDocument, pending_args: dict):
        """Return (snapshot_path, snapshot_key) if ready now, else None (deferred).

        Deferral only happens when async writes are enabled AND a new snapshot
        actually needs writing (i.e. the sync incremental path would otherwise
        block the GUI thread).  We detect "needs writing" by checking whether the
        already-materialized worker_preview snapshot matches the pending write
        generation.
        """
        try:
            has_pending_write = (
                bool(ONMAP_SNAPSHOT_ASYNC_WRITE_ENABLED)
                and int(getattr(doc, "snapshot_write_generation", 0) or 0) != int(getattr(doc, "snapshot_write_applied_generation", 0) or 0)
                and bool(getattr(doc, "snapshot_write_pending_payload", None))
            )
            if has_pending_write:
                doc.pending_tile_render_args = dict(pending_args or {})
                if self._start_async_snapshot_write(doc):
                    return None
                # Async unavailable/failed to start -> fall through to sync.
            snapshot_path, snapshot_key = self._ensure_worker_preview_snapshot_pdf(doc)
            return snapshot_path, snapshot_key
        except Exception as exc:
            diag_event("worker_snapshot_acquire_failed", doc=getattr(doc, "file_name", None), error=str(exc))
            snapshot_path, snapshot_key = self._ensure_worker_preview_snapshot_pdf(doc)
            return snapshot_path, snapshot_key

    def _submit_worker_viewport_tile_with_snapshot(
        self,
        doc: PdfWorkDocument,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        visible: tuple[int, int, int, int],
        tile_rect: tuple[int, int, int, int],
        tile_key: str,
        snapshot_path: str,
        snapshot_key: str,
        request_kind_override: str = "",
        request_priority_override: int | None = None,
        prefetch: bool = False,
    ) -> bool:
        """Build and emit one supervised viewport tile request.

        The per-document RenderTaskSupervisor is authoritative for
        latest-wins request identity.  Legacy document fields remain synchronized
        for UI/status compatibility, but stale worker results are no longer
        allowed to decide task ownership themselves.
        """
        supervisor = get_render_task_supervisor(doc)
        task_kind = RenderTaskKind.PREFETCH if bool(prefetch) else RenderTaskKind.CURRENT_VIEWPORT
        ticket = None
        try:
            submit_started = time.monotonic()
            pipeline_id = str(getattr(doc, "layer_preview_pipeline_id", "") or "")
            manual_preview = bool(getattr(doc, "manual_preview_fast_pending", False)) and not bool(prefetch)
            request_priority = 0
            if request_priority_override is not None:
                request_priority = int(request_priority_override)
            elif bool(ONMAP_NATIVE_PRIORITY_ENABLED and is_onmap_or_heavy_confirmed(doc)):
                request_priority = int(ONMAP_MANUAL_PREVIEW_REQUEST_PRIORITY if manual_preview else ONMAP_CURRENT_VIEWPORT_REQUEST_PRIORITY)
            request_kind = str(request_kind_override or ("manual_preview_current_viewport" if manual_preview else "current_viewport"))
            request_key = str(self._onmap_high_res_request_key(tile_key, tile_rect))
            decision = supervisor.begin(
                task_kind,
                priority=int(request_priority),
                key=request_key,
                request_prefix="prefetch" if bool(prefetch) else "viewport",
                metadata={
                    "request_kind": request_kind,
                    "page_index": int(page_index),
                    "zoom": float(zoom),
                    "pipeline_id": pipeline_id,
                },
            )
            if not decision.allowed or decision.ticket is None:
                diag_event(
                    "render_task_supervisor_submit_blocked",
                    doc=doc.file_name,
                    task_kind=str(task_kind.value),
                    reason=str(decision.reason),
                    request_kind=request_kind,
                )
                return False
            ticket = decision.ticket
            for cancelled in decision.cancelled:
                if cancelled.kind == RenderTaskKind.PREFETCH.value:
                    doc.onmap_prefetch_inflight = False
                    doc.onmap_prefetch_request_id = ""
                elif cancelled.kind == RenderTaskKind.CURRENT_VIEWPORT.value:
                    doc.worker_render_inflight = False
                diag_event(
                    "render_task_supervisor_superseded",
                    doc=doc.file_name,
                    cancelled_kind=cancelled.kind,
                    cancelled_request_id=cancelled.request_id,
                    replacement_request_id=ticket.request_id,
                )

            request_id = str(ticket.request_id)
            if bool(prefetch):
                doc.onmap_prefetch_generation = int(ticket.generation)
                doc.onmap_prefetch_request_id = request_id
                doc.onmap_prefetch_inflight = True
            else:
                doc.worker_render_generation = int(ticket.generation)
                doc.worker_render_request_id = request_id
                doc.worker_render_inflight = True
                try:
                    doc.high_res_worker_last_key = request_key
                    doc.high_res_worker_last_ts = float(time.monotonic())
                except Exception:
                    pass

            request = viewport_tile_pipeline.build_viewport_tile_request(
                request_id=request_id,
                doc=doc,
                snapshot_path=snapshot_path,
                snapshot_key=snapshot_key,
                base_key=tile_key,
                tile_key=self._onmap_tile_cache_key(tile_key, tile_rect),
                page_index=page_index,
                zoom=zoom,
                canvas_width=canvas_width,
                canvas_height=canvas_height,
                visible=visible,
                tile_rect=tile_rect,
                request_priority=request_priority,
                request_kind=request_kind,
                pipeline_id=pipeline_id,
                render_profile=str(ONMAP_NATIVE_RENDER_PROFILE or "interactive"),
                native_required=bool(is_onmap_document(doc) and ONMAP_NATIVE_HOST_RUNTIME_REQUIRED and not ONMAP_ALLOW_SLOW_PYTHON_ONMAP_FALLBACK),
                preferred_transport=str(ONMAP_NATIVE_TILE_TRANSPORT or "shared_memory"),
                preferred_backend=str(onmap_render_backend_mode() if "onmap_render_backend_mode" in globals() else "pdfium_native"),
                mmap_min_bytes=int(ONMAP_NATIVE_MMAP_FILE_MIN_BYTES),
                shared_memory_allowed=bool(ONMAP_NATIVE_SHARED_MEMORY_ENABLED),
                shared_memory_min_bytes=int(ONMAP_NATIVE_SHARED_MEMORY_MIN_BYTES),
                standard_pdf_guard=bool(is_standard_pdf_guarded(doc)),
                onmap_mode=bool(is_onmap_document(doc)),
                heavy_layer_mode=bool(is_heavy_layer_document(doc)),
            )
            payload = request.to_payload()
            payload["supervisor_task_kind"] = str(task_kind.value)
            payload["supervisor_generation"] = int(ticket.generation)
            if (
                bool(ONMAP_LAYER_ATLAS_ENABLED)
                and int(page_index) == 0
                and str(getattr(doc, "layer_atlas_status", "")) == "ready"
            ):
                try:
                    active_pairs = self._compute_atlas_active_pairs(doc)
                    if active_pairs:
                        payload["atlas_path"] = str(getattr(doc, "layer_atlas_path", "") or "")
                        payload["atlas_active_pairs"] = active_pairs
                        payload["atlas_required"] = bool(str(snapshot_path or "") == "")
                        payload["preferred_backend"] = "mupdf"
                        diag_event("worker_tile_atlas_attached", doc=doc.file_name, layers=len(active_pairs), atlas_required=bool(payload.get("atlas_required", False)))
                except Exception as atlas_exc:
                    diag_event("worker_tile_atlas_attach_failed", doc=doc.file_name, error=str(atlas_exc))
            label = self.viewer.page_label
            # A speculative prefetch must never alter the currently visible UI.
            if not bool(prefetch):
                # Keep the scrollbars/layout stable while the worker renders the tile.
                if getattr(label, "_viewport_tile_pixmap", None) is None:
                    label.setText("온맵 뷰포트 타일 렌더링 중...\nUI는 계속 조작할 수 있습니다.")
                    label.setMinimumSize(int(canvas_width), int(canvas_height))
                    label.setMaximumSize(int(canvas_width), int(canvas_height))
                    label.resize(int(canvas_width), int(canvas_height))
                    label.update()
                else:
                    try:
                        label._viewport_status_text = "백그라운드 타일 렌더링 중..."
                        label.update()
                    except Exception:
                        pass
            self.onmapRenderRequested.emit(payload)
            diag_event(
                "worker_tile_submitted",
                doc=doc.file_name,
                pipeline_id=pipeline_id,
                request_id=request_id,
                page_index=int(page_index),
                zoom=float(zoom),
                visible=str(visible),
                tile=str(tile_rect),
                priority=int(payload.get("request_priority", 0)),
                request_kind=str(payload.get("request_kind", "")),
                supervisor_kind=str(task_kind.value),
                supervisor_generation=int(ticket.generation),
                snapshot_key=str(snapshot_key),
                submit_elapsed_ms=int((time.monotonic() - submit_started) * 1000),
                render_profile=str(payload.get("render_profile", "")),
                profile=str(payload.get("document_profile", "")),
                standard_guard=bool(payload.get("standard_pdf_guard", False)),
            )
            return True
        except Exception as exc:
            if ticket is not None:
                supervisor.cancel(task_kind, ticket.request_id, reason="submit_exception")
            diag_event("worker_tile_submit_failed", doc=getattr(doc, "file_name", None), error=str(exc), prefetch=bool(prefetch))
            try:
                if bool(prefetch):
                    doc.onmap_prefetch_inflight = False
                    doc.onmap_prefetch_request_id = ""
                else:
                    doc.worker_render_inflight = False
            except Exception:
                pass
            return False
