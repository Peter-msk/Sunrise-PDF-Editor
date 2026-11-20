from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from .base import BackendHealth, NativeBackendKind
from .discovery import find_inprocess_render_core
from ..config_env import ONMAP_NATIVE_INPROCESS_RESULT_JSON_BYTES


class InProcessRenderCoreController(QObject):
    """Asynchronous QObject facade for SunriseRenderCore.dll.

    The DLL executes inside Sunrise_PDF_Editor.exe.  A dedicated Python thread
    serializes all PDFium calls, while a generation counter lets a newer viewport
    request cancel an older progressive render without blocking the Qt GUI thread.
    """

    tileReady = Signal(dict)
    tileFailed = Signal(dict)
    trace = Signal(str, dict)
    requestCancelled = Signal(dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dll: Any | None = None
        self._handle: int = 0
        self._path = ""
        self._load_error = ""
        self._dll_directory = None
        self._condition = threading.Condition()
        self._pending: dict | None = None
        self._clear_requested = False
        self._generation = 0
        self._stopping = False
        self._thread: threading.Thread | None = None
        self._health = BackendHealth(NativeBackendKind.IN_PROCESS)

    def _emit_trace(self, event: str, **payload: Any) -> None:
        try:
            self.trace.emit(str(event), dict(payload))
        except Exception:
            pass

    def health(self) -> dict[str, Any]:
        return self._health.as_dict()

    def _configure_exports(self, dll: Any) -> None:
        dll.SPE_RenderCore_Create.argtypes = []
        dll.SPE_RenderCore_Create.restype = ctypes.c_void_p
        dll.SPE_RenderCore_Destroy.argtypes = [ctypes.c_void_p]
        dll.SPE_RenderCore_Destroy.restype = None
        dll.SPE_RenderCore_SetGeneration.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
        dll.SPE_RenderCore_SetGeneration.restype = ctypes.c_int
        dll.SPE_RenderCore_Clear.argtypes = [ctypes.c_void_p]
        dll.SPE_RenderCore_Clear.restype = ctypes.c_int
        dll.SPE_RenderCore_RenderJson.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.c_uint64,
            ctypes.POINTER(ctypes.c_char),
            ctypes.c_uint32,
        ]
        dll.SPE_RenderCore_RenderJson.restype = ctypes.c_int
        dll.SPE_RenderCore_CapabilitiesJson.argtypes = []
        dll.SPE_RenderCore_CapabilitiesJson.restype = ctypes.c_char_p

    def _ensure_loaded(self) -> bool:
        if os.name != "nt":
            self._load_error = "in-process PDFium backend is Windows-only"
            self._health.last_error = self._load_error
            return False
        if self._dll is not None and self._handle:
            return True
        path = find_inprocess_render_core()
        if not path:
            self._load_error = "SunriseRenderCore.dll not found"
            self._health.last_error = self._load_error
            self._emit_trace("inprocess_render_core_missing")
            return False
        try:
            # Python 3.8+ no longer searches arbitrary DLL-adjacent folders by
            # default. Register the RenderCore directory so its pdfium.dll
            # dependency resolves reliably in installed and portable builds.
            if hasattr(os, "add_dll_directory"):
                self._dll_directory = os.add_dll_directory(str(Path(path).resolve().parent))
            dll = ctypes.WinDLL(path)
            self._configure_exports(dll)
            handle = int(dll.SPE_RenderCore_Create() or 0)
            if not handle:
                raise RuntimeError("SPE_RenderCore_Create returned null")
            capabilities: dict[str, Any] = {}
            try:
                raw = dll.SPE_RenderCore_CapabilitiesJson()
                if raw:
                    capabilities = dict(json.loads(raw.decode("utf-8", "replace")))
            except Exception:
                capabilities = {}
            self._dll = dll
            self._handle = handle
            self._path = path
            self._health.available = True
            self._health.capabilities = capabilities
            self._health.last_error = ""
            self._emit_trace("inprocess_render_core_loaded", path=path, capabilities=capabilities)
            return True
        except Exception as exc:
            if self._dll_directory is not None:
                try:
                    self._dll_directory.close()
                except Exception:
                    pass
                self._dll_directory = None
            hint = ""
            winerror = getattr(exc, "winerror", None)
            if winerror == 126:
                hint = " (pdfium.dll 또는 종속 DLL을 찾지 못했습니다)"
            elif winerror == 193:
                hint = " (EXE와 DLL의 x64/x86 아키텍처가 일치하지 않습니다)"
            self._load_error = str(exc) + hint
            self._health.failures += 1
            self._health.last_error = self._load_error
            self._emit_trace("inprocess_render_core_load_failed", path=path, error=str(exc))
            return False

    def available(self) -> bool:
        return self._ensure_loaded()

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopping = False
        self._thread = threading.Thread(target=self._worker_loop, name="SunriseInProcessPdfium", daemon=True)
        self._thread.start()

    @Slot(dict)
    def submit(self, request: dict) -> bool:
        request = dict(request or {})
        if not self._ensure_loaded():
            return False
        self._ensure_thread()
        replaced: dict | None = None
        with self._condition:
            self._generation += 1
            generation = self._generation
            request["native_generation"] = generation
            request["native_backend_selected"] = "inprocess"
            replaced = dict(self._pending) if self._pending is not None else None
            self._pending = request
            try:
                self._dll.SPE_RenderCore_SetGeneration(ctypes.c_void_p(self._handle), ctypes.c_uint64(generation))
            except Exception as exc:
                self._emit_trace("inprocess_render_generation_update_failed", error=str(exc), generation=generation)
            self._condition.notify_all()
        if replaced:
            cancelled = {
                "request_id": str(replaced.get("request_id", "")),
                "doc_token": str(replaced.get("doc_token", "")),
                "native_backend_selected": "inprocess",
                "generation": int(replaced.get("native_generation", 0) or 0),
                "stale": True,
                "reason": "superseded_before_start",
            }
            self.requestCancelled.emit(cancelled)
        self._emit_trace(
            "inprocess_render_submitted",
            request_id=str(request.get("request_id", "")),
            generation=generation,
            secure=bool(str(request.get("document_transport", "")) == "shared_memory_readonly"),
        )
        return True

    def _worker_loop(self) -> None:
        while True:
            with self._condition:
                while self._pending is None and not self._clear_requested and not self._stopping:
                    self._condition.wait(timeout=0.5)
                if self._stopping:
                    return
                clear_requested = self._clear_requested
                self._clear_requested = False
                request = dict(self._pending or {})
                self._pending = None
            if clear_requested and self._dll is not None and self._handle:
                try:
                    self._dll.SPE_RenderCore_Clear(ctypes.c_void_p(self._handle))
                except Exception as exc:
                    self._emit_trace("inprocess_render_clear_failed", error=str(exc))
            if request:
                self._render_one(request)

    @staticmethod
    def _tile_dimensions(request: dict) -> tuple[int, int]:
        rect = list(request.get("tile_rect") or [0, 0, 1, 1])
        if len(rect) != 4:
            rect = [0, 0, 1, 1]
        width = max(1, int(rect[2]) - int(rect[0]))
        height = max(1, int(rect[3]) - int(rect[1]))
        return width, height

    def _render_one(self, request: dict) -> None:
        started = time.monotonic()
        request_id = str(request.get("request_id", ""))
        doc_token = str(request.get("doc_token", ""))
        generation = int(request.get("native_generation", 0) or 0)
        width, height = self._tile_dimensions(request)
        capacity = max(3, width * height * 3)
        rgb = (ctypes.c_ubyte * capacity)()
        result_capacity = max(8192, int(ONMAP_NATIVE_INPROCESS_RESULT_JSON_BYTES))
        result_buffer = ctypes.create_string_buffer(result_capacity)
        try:
            payload = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            rc = int(
                self._dll.SPE_RenderCore_RenderJson(
                    ctypes.c_void_p(self._handle),
                    ctypes.c_char_p(payload),
                    rgb,
                    ctypes.c_uint64(capacity),
                    result_buffer,
                    ctypes.c_uint32(result_capacity),
                )
            )
            text = result_buffer.value.decode("utf-8", "replace")
            result = dict(json.loads(text or "{}"))
            with self._condition:
                stale = generation != self._generation
            if rc == 2 or bool(result.get("cancelled")) or stale:
                cancelled = {
                    "request_id": request_id,
                    "doc_token": doc_token,
                    "native_backend_selected": "inprocess",
                    "generation": generation,
                    "stale": bool(stale),
                }
                self._emit_trace("inprocess_render_cancelled", **cancelled)
                self.requestCancelled.emit(cancelled)
                return
            if rc != 0:
                raise RuntimeError(str(result.get("error") or f"SunriseRenderCore error {rc}"))
            sample_nbytes = int(result.get("sample_nbytes", capacity) or capacity)
            if sample_nbytes <= 0 or sample_nbytes > capacity:
                raise RuntimeError(f"invalid in-process sample size: {sample_nbytes}/{capacity}")
            result.update(
                {
                    "request_id": request_id,
                    "doc_token": doc_token,
                    "backend": "pdfium_inprocess",
                    "transport": "inline_rgb",
                    "samples": bytes(rgb[:sample_nbytes]),
                    "sample_nbytes": sample_nbytes,
                    "generation": generation,
                    "native_backend_selected": "inprocess",
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                }
            )
            for key in (
                "snapshot_path", "snapshot_key", "document_transport", "document_identity",
                "document_generation", "base_key", "tile_key", "page_index", "zoom",
                "canvas_width", "canvas_height", "tile_rect",
            ):
                if key in request and key not in result:
                    result[key] = request[key]
            self._health.active = True
            self._health.available = True
            self._health.last_success_monotonic = time.monotonic()
            self._health.last_error = ""
            self.tileReady.emit(result)
        except Exception as exc:
            self._health.failures += 1
            self._health.last_error = str(exc)
            self._emit_trace("inprocess_render_failed", request_id=request_id, generation=generation, error=str(exc))
            self.tileFailed.emit(
                {
                    "request_id": request_id,
                    "doc_token": doc_token,
                    "error": str(exc),
                    "native_backend_selected": "inprocess",
                    "generation": generation,
                }
            )

    @Slot()
    def clear(self) -> None:
        cancelled: dict | None = None
        with self._condition:
            self._generation += 1
            if self._pending is not None:
                cancelled = dict(self._pending)
            self._pending = None
            self._clear_requested = True
            generation = self._generation
            self._condition.notify_all()
        if self._dll is not None and self._handle:
            self._ensure_thread()
            try:
                self._dll.SPE_RenderCore_SetGeneration(ctypes.c_void_p(self._handle), ctypes.c_uint64(generation))
            except Exception as exc:
                self._emit_trace("inprocess_render_clear_generation_failed", error=str(exc))
        if cancelled:
            self.requestCancelled.emit({
                "request_id": str(cancelled.get("request_id", "")),
                "doc_token": str(cancelled.get("doc_token", "")),
                "native_backend_selected": "inprocess",
                "generation": int(cancelled.get("native_generation", 0) or 0),
                "stale": True,
                "reason": "clear_before_start",
            })
        self._emit_trace("inprocess_render_clear_queued", generation=generation)

    @Slot()
    def shutdown(self) -> None:
        with self._condition:
            self._stopping = True
            self._generation += 1
            self._pending = None
            self._condition.notify_all()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None
        if self._dll is not None and self._handle:
            try:
                self._dll.SPE_RenderCore_Destroy(ctypes.c_void_p(self._handle))
            except Exception:
                pass
        self._handle = 0
        self._dll = None
        if self._dll_directory is not None:
            try:
                self._dll_directory.close()
            except Exception:
                pass
            self._dll_directory = None
        self._health.active = False
        self._emit_trace("inprocess_render_shutdown_done")
