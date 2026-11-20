from __future__ import annotations

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from ..config_env import (
    ONMAP_NATIVE_RENDER_TIMEOUT_MS,
    ONMAP_NATIVE_SUBMIT_COALESCE_MS,
    ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED,
    ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS,
    ONMAP_NATIVE_HOST_HEARTBEAT_ENABLED,
    ONMAP_NATIVE_HOST_HEARTBEAT_INTERVAL_MS,
)
from .lifecycle import NativeHostLifecycleMixin
from .protocol import NativeHostProtocolMixin
from .scheduling import NativeHostSchedulingMixin


class NativeRenderHostController(QObject, NativeHostLifecycleMixin, NativeHostProtocolMixin, NativeHostSchedulingMixin):
    """GUI-side controller for the C++ PDFium Native Render Host."""

    tileReady = Signal(dict)
    tileFailed = Signal(dict)
    trace = Signal(str, dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._stdout_buffer = ""
        self._path = ""
        self._disabled = False
        self._start_failures = 0
        self._inflight_request_id = ""
        self._inflight_started = 0.0
        self._pending_request: dict | None = None
        self._render_timeout_ms = int(ONMAP_NATIVE_RENDER_TIMEOUT_MS)
        self._submit_coalesce_ms = max(0, int(ONMAP_NATIVE_SUBMIT_COALESCE_MS))
        self._submit_timer = QTimer(self)
        self._submit_timer.setSingleShot(True)
        self._submit_timer.timeout.connect(self._flush_submit)
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.setInterval(1000)
        self._watchdog_timer.timeout.connect(self._check_watchdog)
        # Shared-memory release audit and Native Host health/recovery.
        self._pending_transport_releases: dict[str, tuple[float, str]] = {}
        self._release_audit_timer = QTimer(self)
        self._release_audit_timer.setInterval(max(500, int(ONMAP_SHARED_MEMORY_RELEASE_TIMEOUT_MS)))
        self._release_audit_timer.timeout.connect(self._check_release_audit)
        if bool(ONMAP_SHARED_MEMORY_RELEASE_AUDIT_ENABLED):
            self._release_audit_timer.start()
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.setInterval(max(1000, int(ONMAP_NATIVE_HOST_HEARTBEAT_INTERVAL_MS)))
        self._heartbeat_timer.timeout.connect(self._heartbeat)
        if bool(ONMAP_NATIVE_HOST_HEARTBEAT_ENABLED):
            self._heartbeat_timer.start()
        self._restart_count = 0
        self._last_restart_at = 0.0
