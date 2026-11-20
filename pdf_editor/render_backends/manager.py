from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from .base import BackendHealth, NativeBackendKind
from .inprocess import InProcessRenderCoreController
from .policy import choose_native_backend
from ..native_host_controller import NativeRenderHostController


class DualNativeRenderBackendManager(QObject):
    """Policy, failover and health layer for both native PDFium backends."""

    tileReady = Signal(dict)
    tileFailed = Signal(dict)
    trace = Signal(str, dict)
    backendChanged = Signal(str, dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._inprocess = InProcessRenderCoreController(self)
        self._outprocess = NativeRenderHostController(self)
        self._request_by_id: dict[str, dict] = {}
        self._active_backend = ""
        self._health = {
            NativeBackendKind.IN_PROCESS: BackendHealth(NativeBackendKind.IN_PROCESS),
            NativeBackendKind.OUT_OF_PROCESS: BackendHealth(NativeBackendKind.OUT_OF_PROCESS),
        }
        self._inprocess.tileReady.connect(lambda payload: self._on_ready(NativeBackendKind.IN_PROCESS, payload))
        self._inprocess.tileFailed.connect(lambda payload: self._on_failed(NativeBackendKind.IN_PROCESS, payload))
        self._inprocess.requestCancelled.connect(self._on_cancelled)
        self._inprocess.trace.connect(self.trace.emit)
        self._outprocess.tileReady.connect(lambda payload: self._on_ready(NativeBackendKind.OUT_OF_PROCESS, payload))
        self._outprocess.tileFailed.connect(lambda payload: self._on_failed(NativeBackendKind.OUT_OF_PROCESS, payload))
        self._outprocess.trace.connect(self.trace.emit)

    def _emit_trace(self, event: str, **payload: Any) -> None:
        try:
            self.trace.emit(str(event), dict(payload))
        except Exception:
            pass

    def status(self) -> dict[str, Any]:
        return {
            "active_backend": self._active_backend,
            "inprocess": self._inprocess.health(),
            "outprocess": self._health[NativeBackendKind.OUT_OF_PROCESS].as_dict(),
        }

    def _controller(self, kind: NativeBackendKind):
        return self._inprocess if kind == NativeBackendKind.IN_PROCESS else self._outprocess

    def _submit_to(self, kind: NativeBackendKind, request: dict) -> bool:
        request = dict(request or {})
        request["native_backend_selected"] = kind.value
        tried = list(request.get("native_backend_attempts") or [])
        if kind.value not in tried:
            tried.append(kind.value)
        request["native_backend_attempts"] = tried
        accepted = bool(self._controller(kind).submit(request))
        if accepted:
            request_id = str(request.get("request_id", ""))
            if request_id:
                self._request_by_id[request_id] = request
                # Latest-wins rendering can cancel older requests without a tile
                # result. Keep diagnostics bounded during long pan/zoom sessions.
                while len(self._request_by_id) > 128:
                    self._request_by_id.pop(next(iter(self._request_by_id)), None)
            health = self._health[kind]
            health.available = True
            health.active = True
            self._set_active_backend(kind, reason="request_submitted")
        return accepted

    def _set_active_backend(self, kind: NativeBackendKind, reason: str) -> None:
        if self._active_backend == kind.value:
            return
        self._active_backend = kind.value
        payload = {"backend": kind.value, "reason": reason, "status": self.status()}
        self._emit_trace("native_backend_changed", **payload)
        try:
            self.backendChanged.emit(kind.value, payload)
        except Exception:
            pass

    @Slot(dict)
    def submit(self, request: dict) -> bool:
        request = dict(request or {})
        decision = choose_native_backend(request)
        request["native_backend_policy_reason"] = decision.reason
        request["native_backend_secure_document"] = bool(decision.secure_document)
        request["native_backend_policy_primary"] = decision.primary.value
        request["native_backend_policy_secondary"] = decision.secondary.value if decision.secondary else ""
        self._emit_trace(
            "native_backend_decision",
            request_id=str(request.get("request_id", "")),
            primary=decision.primary.value,
            secondary=decision.secondary.value if decision.secondary else "",
            reason=decision.reason,
            secure_document=decision.secure_document,
        )
        if self._submit_to(decision.primary, request):
            return True
        self._health[decision.primary].failures += 1
        if decision.secondary is not None and self._submit_to(decision.secondary, request):
            self._emit_trace(
                "native_backend_submit_fallback",
                request_id=str(request.get("request_id", "")),
                from_backend=decision.primary.value,
                to_backend=decision.secondary.value,
            )
            return True
        return False


    @Slot(dict)
    def _on_cancelled(self, payload: dict) -> None:
        request_id = str((payload or {}).get("request_id", ""))
        if request_id:
            self._request_by_id.pop(request_id, None)

    def _on_ready(self, kind: NativeBackendKind, payload: dict) -> None:
        payload = dict(payload or {})
        request_id = str(payload.get("request_id", ""))
        if request_id:
            self._request_by_id.pop(request_id, None)
        health = self._health[kind]
        health.active = True
        health.available = True
        health.last_error = ""
        health.last_success_monotonic = time.monotonic()
        payload.setdefault("native_backend_selected", kind.value)
        self._set_active_backend(kind, reason="tile_ready")
        self.tileReady.emit(payload)

    def _on_failed(self, kind: NativeBackendKind, payload: dict) -> None:
        payload = dict(payload or {})
        request_id = str(payload.get("request_id", ""))
        request = dict(self._request_by_id.get(request_id) or {})
        health = self._health[kind]
        health.failures += 1
        health.last_error = str(payload.get("error", ""))
        attempted = set(request.get("native_backend_attempts") or [])
        secondary_value = str(request.get("native_backend_policy_secondary", "") or "")
        try:
            other = NativeBackendKind(secondary_value) if secondary_value else None
        except ValueError:
            other = None
        if request and other is not None and other.value not in attempted and self._submit_to(other, request):
            self._emit_trace(
                "native_backend_runtime_fallback",
                request_id=request_id,
                from_backend=kind.value,
                to_backend=other.value,
                error=str(payload.get("error", "")),
            )
            return
        if request_id:
            self._request_by_id.pop(request_id, None)
        payload.setdefault("native_backend_selected", kind.value)
        self.tileFailed.emit(payload)

    @Slot(dict)
    def release_transport(self, msg: dict) -> None:
        # In-process results are returned as inline RGB and need no transport release.
        if str((msg or {}).get("backend", "")) == "pdfium_inprocess":
            return
        self._outprocess.release_transport(dict(msg or {}), reason="gui_consumed")

    @Slot()
    def clear(self) -> None:
        self._request_by_id.clear()
        self._inprocess.clear()
        self._outprocess.clear()

    @Slot()
    def shutdown(self) -> None:
        self._request_by_id.clear()
        self._inprocess.shutdown()
        self._outprocess.shutdown()
        self._active_backend = ""
