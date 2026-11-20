from __future__ import annotations

import multiprocessing as mp
import time
import traceback
from queue import Empty
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot, QTimer

from ..config_env import ONMAP_WORKER_SHARED_MEMORY_ENABLED, onmap_render_backend_mode
from ..render_backends import DualNativeRenderBackendManager
from .process_main import _onmap_render_process_main

class OnMapTileRenderWorker(QObject):
    """GUI-side controller for the isolated On-Map render process.

    The public interface is stable for the owning GUI components
    worker (`submit`, `clear`, `shutdown`, `tileReady`, `tileFailed`, `trace`),
    but the heavy PDF work now happens in a separate process rather than a QThread.
    """

    tileReady = Signal(dict)
    tileFailed = Signal(dict)
    trace = Signal(str, dict)
    backendChanged = Signal(str, dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ctx = None
        self._job_q = None
        self._result_q = None
        self._process = None
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(24)
        self._poll_timer.timeout.connect(self._poll_results)
        self._start_failures = 0
        self._native_controller = DualNativeRenderBackendManager(self)
        self._native_controller.tileReady.connect(self.tileReady.emit)
        self._native_controller.tileFailed.connect(self.tileFailed.emit)
        self._native_controller.trace.connect(self.trace.emit)
        self._native_controller.backendChanged.connect(self.backendChanged.emit)

    def _emit_trace(self, event: str, **payload: Any) -> None:
        try:
            self.trace.emit(str(event), dict(payload))
        except Exception:
            pass


    def _dispatch_worker_message(self, msg: dict) -> None:
        """Dispatch messages from the Python fallback process only.

        Native PDFium protocol is handled by DualNativeRenderBackendManager.
        """
        mtype = str((msg or {}).get("type", ""))
        if mtype == "trace":
            self._emit_trace(str(msg.get("event", "")), **dict(msg.get("payload") or {}))
        elif mtype == "ready":
            payload = dict(msg)
            payload.pop("type", None)
            self.tileReady.emit(payload)
        elif mtype == "failed":
            payload = dict(msg)
            payload.pop("type", None)
            self.tileFailed.emit(payload)

    def _ensure_process(self) -> bool:
        try:
            if self._process is not None and self._process.is_alive():
                if not self._poll_timer.isActive():
                    self._poll_timer.start()
                return True
        except Exception:
            pass
        if self._start_failures >= 2:
            return False
        try:
            self._ctx = mp.get_context("spawn")
            self._job_q = self._ctx.Queue(maxsize=16)
            self._result_q = self._ctx.Queue(maxsize=16)
            self._process = self._ctx.Process(target=_onmap_render_process_main, args=(self._job_q, self._result_q), daemon=True)
            self._process.start()
            self._poll_timer.start()
            self._emit_trace("process_worker_launch_done", pid=int(self._process.pid or 0))
            return True
        except Exception as exc:
            self._start_failures += 1
            self._emit_trace("process_worker_launch_failed", error=str(exc), failures=int(self._start_failures))
            return False

    @Slot(dict)
    def submit(self, request: dict) -> None:
        # Render backend policy:
        # - pdfium_native: dual C++ PDFium backend (in-process DLL + isolated Host EXE).
        # - mupdf: isolated PyMuPDF/MuPDF process renderer, also using shared_memory for large tiles.
        # - auto: try PDFium first, then fall back to MuPDF only when Native Host is unavailable.
        request = dict(request or {})
        atlas_requested = bool(request.get("atlas_path") and request.get("atlas_active_pairs"))
        backend = "mupdf" if atlas_requested else onmap_render_backend_mode()
        request["render_backend"] = "mupdf_atlas" if atlas_requested else backend
        force_mupdf = backend == "mupdf"
        allow_mupdf_fallback = backend == "auto"

        if atlas_requested:
            request["native_required"] = False
            self._emit_trace("mupdf_atlas_backend_forced", request_id=str(request.get("request_id", "")), layers=len(request.get("atlas_active_pairs") or []))
        if force_mupdf:
            request["native_required"] = False
            self._emit_trace("mupdf_backend_forced", request_id=str(request.get("request_id", "")), backend=backend)
        else:
            if self._native_controller.submit(request):
                self._emit_trace("pdfium_native_backend_submitted", request_id=str(request.get("request_id", "")), backend=backend, preferred_transport=str(request.get("preferred_transport", "")))
                return
            if bool(request.get("native_required", False)) and not allow_mupdf_fallback:
                self._emit_trace("native_render_host_required_unavailable", request_id=str(request.get("request_id", "")), backend=backend)
                self.tileFailed.emit({
                    "request_id": str(request.get("request_id", "")),
                    "doc_token": str(request.get("doc_token", "")),
                    "error": "native render host unavailable; build SunriseRenderHost.exe with BUILD_NOW.cmd and bundled PDFium",
                })
                return
            if allow_mupdf_fallback:
                request["native_required"] = False
                self._emit_trace("mupdf_backend_fallback_after_native_unavailable", request_id=str(request.get("request_id", "")), backend=backend)

        if not self._ensure_process():
            self.tileFailed.emit({"request_id": str(request.get("request_id", "")), "doc_token": str(request.get("doc_token", "")), "error": "MuPDF process worker unavailable"})
            return
        try:
            self._job_q.put_nowait({"cmd": "render", "request": dict(request or {})})
            self._emit_trace("mupdf_process_tile_submitted", request_id=str(request.get("request_id", "")), backend=backend, shared_memory=bool(ONMAP_WORKER_SHARED_MEMORY_ENABLED))
        except Exception:
            try:
                # If the queue is full, clear stale queued requests and enqueue the newest one.
                while True:
                    self._job_q.get_nowait()
            except Exception:
                pass
            try:
                self._job_q.put_nowait({"cmd": "render", "request": dict(request or {})})
                self._emit_trace("mupdf_process_tile_requeued_latest", request_id=str(request.get("request_id", "")), backend=backend)
            except Exception as exc:
                self._emit_trace("process_worker_submit_failed", error=str(exc))
                self.tileFailed.emit({"request_id": str((request or {}).get("request_id", "")), "doc_token": str((request or {}).get("doc_token", "")), "error": str(exc)})

    @Slot(dict)
    def release_transport(self, msg: dict) -> None:
        self._native_controller.release_transport(dict(msg or {}), reason="gui_consumed")

    @Slot()
    def clear(self) -> None:
        self._native_controller.clear()
        try:
            if self._job_q is not None:
                self._job_q.put_nowait({"cmd": "clear"})
        except Exception:
            pass

    @Slot()
    def shutdown(self) -> None:
        self._native_controller.shutdown()
        try:
            if self._job_q is not None:
                self._job_q.put_nowait({"cmd": "stop"})
        except Exception:
            pass
        try:
            if self._process is not None:
                self._process.join(timeout=1.0)
                if self._process.is_alive():
                    self._process.terminate()
                    self._process.join(timeout=1.0)
        except Exception:
            pass
        try:
            self._poll_timer.stop()
        except Exception:
            pass
        self._process = None
        self._job_q = None
        self._result_q = None
        self._emit_trace("process_worker_shutdown_done")

    @Slot()
    def _poll_results(self) -> None:
        if self._result_q is None:
            return
        processed = 0
        while processed < 24:
            try:
                msg = self._result_q.get_nowait()
            except Empty:
                break
            except Exception:
                break
            processed += 1
            self._dispatch_worker_message(dict(msg or {}))
        try:
            if self._process is not None and not self._process.is_alive():
                code = self._process.exitcode
                self._emit_trace("process_worker_exited", exitcode=int(code) if code is not None else None)
                self._process = None
                self._job_q = None
                self._result_q = None
                self._poll_timer.stop()
        except Exception:
            pass

__all__ = ["OnMapTileRenderWorker"]
