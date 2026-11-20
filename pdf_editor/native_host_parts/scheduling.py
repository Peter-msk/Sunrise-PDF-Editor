from __future__ import annotations

import json
import time

from PySide6.QtCore import QProcess, Slot

from ..config_env import (
    ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED,
    ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS,
    ONMAP_NATIVE_HOST_STATUS_TRACE_ENABLED,
)


class NativeHostSchedulingMixin:
    @Slot()
    def _check_watchdog(self) -> None:
        if not self._inflight_request_id:
            try:
                self._watchdog_timer.stop()
            except Exception:
                pass
            return
        timeout_ms = max(5000, int(self._render_timeout_ms or 45000))
        elapsed_ms = int((time.monotonic() - float(self._inflight_started or time.monotonic())) * 1000)
        if elapsed_ms < timeout_ms:
            return
        request_id = self._inflight_request_id
        self._emit_trace("native_render_host_timeout", request_id=request_id, elapsed_ms=elapsed_ms, timeout_ms=timeout_ms)
        try:
            if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
                self._process.kill()
                self._process.waitForFinished(1000)
        except Exception:
            pass
        self._disabled = not self._forced()
        self._inflight_request_id = ""
        self._inflight_started = 0.0
        pending = self._pending_request
        self._pending_request = None
        latest = pending or {"request_id": request_id, "doc_token": ""}
        try:
            self.tileFailed.emit({"request_id": str(latest.get("request_id", request_id)), "doc_token": str(latest.get("doc_token", "")), "error": "native render host timeout"})
        except Exception:
            pass
        try:
            self._watchdog_timer.stop()
        except Exception:
            pass

    @Slot()
    def _flush_submit(self) -> None:
        request = self._pending_request
        self._pending_request = None
        if not request:
            return
        if not self._write_request_now(request):
            try:
                self.tileFailed.emit({
                    "request_id": str((request or {}).get("request_id", "")),
                    "doc_token": str((request or {}).get("doc_token", "")),
                    "error": "native render host submit failed",
                })
            except Exception:
                pass

    def submit(self, request: dict) -> bool:
        if not self._ensure_host():
            return False
        request = dict(request or {})
        request_id = str(request.get("request_id", ""))
        previous_pending = str((self._pending_request or {}).get("request_id", ""))
        self._pending_request = request
        delay_ms = max(0, int(self._submit_coalesce_ms or 0))
        try:
            if delay_ms <= 0:
                self._flush_submit()
            else:
                self._submit_timer.stop()
                self._submit_timer.start(delay_ms)
            if previous_pending and previous_pending != request_id:
                self._emit_trace("native_render_host_gui_request_coalesced", request_id=request_id, previous_request_id=previous_pending, delay_ms=int(delay_ms))
            else:
                self._emit_trace("native_render_host_gui_request_scheduled", request_id=request_id, delay_ms=int(delay_ms))
            return True
        except Exception as exc:
            self._emit_trace("native_render_host_submit_schedule_failed", request_id=request_id, error=str(exc))
            self._pending_request = None
            return False

    @Slot()
    def _heartbeat(self) -> None:
        try:
            running = bool(self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning)
            if bool(ONMAP_NATIVE_HOST_STATUS_TRACE_ENABLED):
                self._emit_trace(
                    "native_render_host_heartbeat",
                    running=bool(running),
                    disabled=bool(self._disabled),
                    inflight=bool(self._inflight_request_id),
                    pending_release_count=int(len(self._pending_transport_releases)),
                    restart_count=int(self._restart_count),
                )
            if running:
                self.command("capabilities")
        except Exception as exc:
            self._emit_trace("native_render_host_heartbeat_failed", error=str(exc))

    @Slot()
    def _check_release_audit(self) -> None:
        if not bool(ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED):
            return
        try:
            now = time.monotonic()
            timeout = float(max(500, int(ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS))) / 1000.0
            stale: list[str] = []
            for transport_id, (started, reason) in list(self._pending_transport_releases.items()):
                if now - float(started) >= timeout:
                    stale.append(transport_id)
                    self._emit_trace("native_render_host_transport_release_timeout", transport_id=transport_id, reason=reason, elapsed_ms=int((now - float(started)) * 1000), pending=int(len(self._pending_transport_releases)))
            for transport_id in stale:
                self._pending_transport_releases.pop(transport_id, None)
        except Exception as exc:
            self._emit_trace("native_render_host_release_audit_failed", error=str(exc))

    @Slot(dict)
    def release_transport(self, msg: dict, reason: str = "gui_consumed") -> None:
        try:
            payload = dict(msg or {})
            if str(payload.get("transport", "")) != "shared_memory":
                return
            if str(payload.get("backend", "")) != "pdfium_native":
                return
            transport_id = str(payload.get("transport_id", "") or "")
            if not transport_id:
                return
            if self._process is None or self._process.state() == QProcess.ProcessState.NotRunning:
                self._emit_trace("native_render_host_transport_release_skipped", transport_id=transport_id, reason=str(reason), why="native_process_not_running")
                return
            line = json.dumps({
                "cmd": "release_transport",
                "transport": "shared_memory",
                "transport_id": transport_id,
                "shm_name": str(payload.get("shm_name", "") or ""),
                "reason": str(reason),
            }, ensure_ascii=False, separators=(",", ":")) + "\n"
            self._process.write(line.encode("utf-8"))
            self._process.waitForBytesWritten(100)
            if bool(ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED):
                self._pending_transport_releases[transport_id] = (time.monotonic(), str(reason))
            self._emit_trace("native_render_host_transport_release_sent", transport_id=transport_id, reason=str(reason), pending=int(len(self._pending_transport_releases)))
        except Exception as exc:
            self._emit_trace("native_render_host_transport_release_send_failed", error=str(exc), reason=str(reason))
