from __future__ import annotations

from ._imports import *

class MainWindowLifecycleMixin:
    def _init_onmap_render_worker(self) -> None:
        """Create the On-Map render controller only when an On-Map path needs it.

        Ordinary PDF startup no longer imports and constructs the Native/Python
        rendering controller.  The actual process was already submit-lazy; this
        change also makes the GUI-side controller lazy.
        """
        if getattr(self, "_onmap_render_worker", None) is not None:
            return
        try:
            from ..render_worker import OnMapTileRenderWorker
            self._onmap_render_worker = OnMapTileRenderWorker(self)
            self.onmapRenderRequested.connect(self._onmap_render_worker.submit)
            self.onmapRenderClearRequested.connect(self._onmap_render_worker.clear)
            self.onmapRenderShutdownRequested.connect(self._onmap_render_worker.shutdown)
            self._onmap_render_worker.tileReady.connect(self._handle_onmap_worker_tile_ready)
            self._onmap_render_worker.tileFailed.connect(self._handle_onmap_worker_tile_failed)
            self._onmap_render_worker.trace.connect(lambda event, payload: diag_event(str(event), **dict(payload or {})))
            try:
                self._onmap_render_worker.backendChanged.connect(self._on_native_backend_changed)
            except Exception:
                pass
            diag_event("onmap_process_worker_controller_ready")
        except Exception as exc:
            self._onmap_render_worker = None
            diag_event("onmap_process_worker_controller_failed", error=str(exc))

    def _on_native_backend_changed(self, backend: str, payload: dict) -> None:
        bar = getattr(self, "workspace_command_bar", None)
        if bar is not None and hasattr(bar, "set_backend_status"):
            try:
                bar.set_backend_status(str(backend), dict(payload or {}))
            except Exception:
                pass
        strip = getattr(self, "render_status_strip", None)
        if strip is not None and hasattr(strip, "set_backend"):
            try:
                strip.set_backend(str(backend))
            except Exception:
                pass
        self.statusBar().showMessage(
            "온맵 렌더: 내부 DLL" if str(backend) == "inprocess" else "온맵 렌더: 격리 Host",
            2500,
        )

    def _ensure_onmap_render_worker(self) -> bool:
        if getattr(self, "_onmap_render_worker", None) is None:
            self._init_onmap_render_worker()
        return getattr(self, "_onmap_render_worker", None) is not None


    def _ensure_onmap_tile_caches(self) -> bool:
        """Create On-Map memory/disk caches only on the first eligible use."""
        if getattr(self, "_onmap_tile_cache", None) is None:
            try:
                self._onmap_tile_cache = TileLRUCache(
                    ONMAP_TILE_CACHE_MAX_BYTES if ONMAP_TILE_CACHE_ENABLED else 0,
                    ONMAP_TILE_CACHE_MAX_ITEMS,
                )
                diag_event(
                    "onmap_tile_cache_ready",
                    max_bytes=int(ONMAP_TILE_CACHE_MAX_BYTES if ONMAP_TILE_CACHE_ENABLED else 0),
                    max_items=int(ONMAP_TILE_CACHE_MAX_ITEMS),
                )
            except Exception as exc:
                self._onmap_tile_cache = None
                diag_event("onmap_tile_cache_init_failed", error=str(exc))
        if getattr(self, "_onmap_disk_tile_cache", None) is None:
            try:
                disk_bytes = int(ONMAP_DISK_TILE_CACHE_MB) * 1024 * 1024 if ONMAP_DISK_TILE_CACHE_ENABLED else 0
                self._onmap_disk_tile_cache = TileDiskCache(
                    app_data_dir() / "onmap_tile_cache",
                    disk_bytes,
                    ONMAP_DISK_TILE_CACHE_MAX_ITEMS,
                )
                diag_event(
                    "onmap_disk_tile_cache_ready",
                    root=str(app_data_dir() / "onmap_tile_cache"),
                    max_bytes=int(disk_bytes),
                    max_items=int(ONMAP_DISK_TILE_CACHE_MAX_ITEMS),
                )
            except Exception as exc:
                self._onmap_disk_tile_cache = None
                diag_event("onmap_disk_tile_cache_init_failed", error=str(exc))
        return getattr(self, "_onmap_tile_cache", None) is not None

    def dragEnterEvent(self, event):  # type: ignore[override]
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).suffix.lower() == ".pdf":
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):  # type: ignore[override]
        opened = False
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.suffix.lower() == ".pdf":
                self._open_one_pdf(path)
                opened = True
        if opened and self.work_docs:
            self.set_active_document(len(self.work_docs) - 1)
            event.acceptProposedAction()
        else:
            event.ignore()
