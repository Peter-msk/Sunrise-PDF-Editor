from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QProcess

from ..config_env import (
    ONMAP_NATIVE_HOST_RECOVERY_ENABLED,
    ONMAP_NATIVE_HOST_RESTART_MAX,
    ONMAP_NATIVE_HOST_RESTART_COOLDOWN_MS,
    native_render_host_force,
    native_render_host_requested,
)
from .discovery import _find_native_render_host


class NativeHostLifecycleMixin:
    def _emit_trace(self, event: str, **payload: Any) -> None:
        try:
            self.trace.emit(str(event), dict(payload))
        except Exception:
            pass

    def _requested(self) -> bool:
        return native_render_host_requested()

    def _forced(self) -> bool:
        return native_render_host_force()

    def _ensure_host(self) -> bool:
        if self._disabled or not self._requested():
            return False
        try:
            if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
                return True
        except Exception:
            pass
        if self._start_failures >= 2 and not self._forced() and not bool(ONMAP_NATIVE_HOST_RECOVERY_ENABLED):
            return False
        if bool(ONMAP_NATIVE_HOST_RECOVERY_ENABLED) and self._last_restart_at:
            cooldown = float(ONMAP_NATIVE_HOST_RESTART_COOLDOWN_MS) / 1000.0
            if time.monotonic() - float(self._last_restart_at) < cooldown:
                self._emit_trace("native_render_host_restart_cooldown", elapsed_ms=int((time.monotonic() - float(self._last_restart_at)) * 1000), cooldown_ms=int(ONMAP_NATIVE_HOST_RESTART_COOLDOWN_MS))
                return False
        path = _find_native_render_host()
        if not path:
            if self._forced():
                self._emit_trace("native_render_host_missing_forced")
            else:
                self._emit_trace("native_render_host_missing")
            self._disabled = not self._forced()
            return False
        try:
            proc = QProcess(self)
            proc.setProgram(path)
            proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
            proc.readyReadStandardOutput.connect(self._poll_stdout)
            proc.readyReadStandardError.connect(self._poll_stderr)
            proc.finished.connect(lambda code, status: self._on_finished(int(code), int(status)))
            proc.start()
            if not proc.waitForStarted(2500):
                raise RuntimeError(proc.errorString() or "native render host did not start")
            self._process = proc
            self._path = path
            self._stdout_buffer = ""
            self._emit_trace("native_render_host_launch_done", path=path, pid=int(proc.processId()), restart_count=int(self._restart_count))
            self._start_failures = 0
            return True
        except Exception as exc:
            self._start_failures += 1
            self._emit_trace("native_render_host_launch_failed", path=path, error=str(exc), failures=int(self._start_failures))
            self._disabled = not self._forced()
            return False

    def _on_finished(self, code: int, status: int) -> None:
        self._emit_trace("native_render_host_exited", exitcode=int(code), status=int(status))
        inflight = self._inflight_request_id
        pending = self._pending_request
        self._process = None
        self._inflight_request_id = ""
        self._inflight_started = 0.0
        self._pending_request = None
        try:
            self._watchdog_timer.stop()
        except Exception:
            pass
        if (inflight or pending) and int(code) != 0:
            latest = pending or {"request_id": inflight, "doc_token": ""}
            try:
                self.tileFailed.emit({"request_id": str(latest.get("request_id", inflight)), "doc_token": str(latest.get("doc_token", "")), "error": f"native render host exited: {code}"})
            except Exception:
                pass
        if code != 0 and not self._forced():
            if bool(ONMAP_NATIVE_HOST_RECOVERY_ENABLED) and self._restart_count < int(ONMAP_NATIVE_HOST_RESTART_MAX):
                self._restart_count += 1
                self._last_restart_at = time.monotonic()
                self._disabled = False
                self._emit_trace("native_render_host_recovery_armed", exitcode=int(code), restart_count=int(self._restart_count), restart_max=int(ONMAP_NATIVE_HOST_RESTART_MAX))
            else:
                self._disabled = True
                self._emit_trace("native_render_host_disabled_after_exit", exitcode=int(code), restart_count=int(self._restart_count))

    def shutdown(self) -> None:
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
        try:
            self.command("clear")
        except Exception:
            pass
        self.command("stop")
        try:
            self._pending_transport_releases.clear()
        except Exception:
            pass
        try:
            if self._process is not None:
                self._process.closeWriteChannel()
                self._process.waitForFinished(800)
                if self._process.state() != QProcess.ProcessState.NotRunning:
                    self._process.kill()
                    self._process.waitForFinished(800)
        except Exception:
            pass
        self._process = None
