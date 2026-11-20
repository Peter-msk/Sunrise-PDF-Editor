from __future__ import annotations

import json
import time

from PySide6.QtCore import QProcess, Slot

from ..worker_transport import release_native_file_payload


class NativeHostProtocolMixin:
    @Slot()
    def _poll_stdout(self) -> None:
        proc = self._process
        if proc is None:
            return
        try:
            chunk = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")
            if not chunk:
                return
            self._stdout_buffer += chunk
            while "\n" in self._stdout_buffer:
                line, self._stdout_buffer = self._stdout_buffer.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    self._dispatch_message(json.loads(line))
                except Exception as exc:
                    self._emit_trace("native_render_host_bad_json", error=str(exc), line=line[:300])
        except Exception as exc:
            self._emit_trace("native_render_host_stdout_failed", error=str(exc))

    @Slot()
    def _poll_stderr(self) -> None:
        proc = self._process
        if proc is None:
            return
        try:
            text = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
            if text:
                self._emit_trace("native_render_host_stderr", text=text[-1000:])
        except Exception:
            pass

    def _dispatch_message(self, msg: dict) -> None:
        mtype = str((msg or {}).get("type", ""))
        if mtype == "trace":
            event = str(msg.get("event", ""))
            payload = dict(msg.get("payload") or {})
            if event in {"native_render_host_transport_released", "native_render_host_transport_release_miss"}:
                try:
                    transport_id = str(payload.get("transport_id", "") or "")
                    if transport_id and transport_id in self._pending_transport_releases:
                        started, reason = self._pending_transport_releases.pop(transport_id, (time.monotonic(), ""))
                        self._emit_trace("native_render_host_transport_release_ack", transport_id=transport_id, reason=reason, elapsed_ms=int((time.monotonic() - float(started)) * 1000), pending=int(len(self._pending_transport_releases)))
                except Exception as ack_exc:
                    self._emit_trace("native_render_host_transport_release_ack_failed", error=str(ack_exc))
            self._emit_trace(event, **payload)
            return
        if mtype == "capabilities":
            self._emit_trace("native_render_host_capabilities", **{k: v for k, v in dict(msg or {}).items() if k != "type"})
            return
        if mtype == "cancelled":
            payload = dict(msg)
            request_id = str(payload.get("request_id", ""))
            self._emit_trace("native_render_host_request_cancelled", request_id=request_id, reason=str(payload.get("reason", "")), generation=payload.get("generation"))
            return
        if mtype == "ready":
            payload = dict(msg)
            payload.pop("type", None)
            try:
                metrics = payload.get("metrics")
                if isinstance(metrics, dict):
                    for key, value in metrics.items():
                        payload.setdefault(str(key), value)
            except Exception:
                pass
            if not self._mark_request_done(str(payload.get("request_id", "")), success=True):
                if str(payload.get("transport", "")) == "shared_memory":
                    self.release_transport(payload, reason="stale_ready_dropped")
                else:
                    release_native_file_payload(payload)
                self._emit_trace("native_render_host_stale_ready_dropped", request_id=str(payload.get("request_id", "")))
                return
            self.tileReady.emit(payload)
            return
        if mtype == "failed":
            payload = dict(msg)
            payload.pop("type", None)
            if not self._mark_request_done(str(payload.get("request_id", "")), success=False):
                self._emit_trace("native_render_host_stale_failed_dropped", request_id=str(payload.get("request_id", "")))
                return
            self.tileFailed.emit(payload)

    def _mark_request_done(self, request_id: str, success: bool) -> bool:
        try:
            latest = str(self._inflight_request_id or "")
            if request_id and latest and request_id != latest:
                self._emit_trace("native_render_host_result_stale", request_id=str(request_id), latest_request_id=latest, success=bool(success))
                return False
            if not latest:
                self._emit_trace("native_render_host_result_without_latest", request_id=str(request_id), success=bool(success))
                return False
            self._emit_trace("native_render_host_request_done", request_id=str(request_id), success=bool(success))
            self._inflight_request_id = ""
            self._inflight_started = 0.0
            self._pending_request = None
            if self._watchdog_timer.isActive():
                self._watchdog_timer.stop()
            return True
        except Exception as exc:
            self._emit_trace("native_render_host_mark_done_failed", error=str(exc))
            return False

    def _write_request_now(self, request: dict) -> bool:
        if not self._ensure_host():
            return False
        request = dict(request or {})
        request_id = str(request.get("request_id", ""))
        previous_latest = str(self._inflight_request_id or "")
        try:
            line = json.dumps({"cmd": "render", "request": request}, ensure_ascii=False, separators=(",", ":")) + "\n"
            assert self._process is not None
            self._process.write(line.encode("utf-8"))
            self._process.waitForBytesWritten(20)
            self._inflight_request_id = request_id
            self._inflight_started = time.monotonic()
            self._pending_request = None
            if not self._watchdog_timer.isActive():
                self._watchdog_timer.start()
            if previous_latest:
                self._emit_trace("native_render_host_request_superseded", request_id=request_id, previous_request_id=previous_latest)
            self._emit_trace("native_render_host_tile_submitted", request_id=request_id, protocol=6, coalesced=True)
            return True
        except Exception as exc:
            self._emit_trace("native_render_host_submit_failed", error=str(exc))
            self._inflight_request_id = ""
            self._inflight_started = 0.0
            if not self._forced():
                self._disabled = True
            return False

    def command(self, cmd: str) -> None:
        try:
            if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
                line = json.dumps({"cmd": str(cmd)}, ensure_ascii=False, separators=(",", ":")) + "\n"
                self._process.write(line.encode("utf-8"))
                self._process.waitForBytesWritten(100)
        except Exception:
            pass

    def clear(self) -> None:
        self._pending_request = None
        self._inflight_request_id = ""
        self._inflight_started = 0.0
        try:
            self._submit_timer.stop()
        except Exception:
            pass
        try:
            self._watchdog_timer.stop()
        except Exception:
            pass
        self.command("clear")
