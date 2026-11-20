from __future__ import annotations

from .helpers import _rw_trace, _rw_file_signature
from .process_main import _onmap_render_process_main


def __getattr__(name: str):
    # Keep the child-process entry point importable in validation environments
    # without loading Qt. The GUI worker is imported lazily by the application.
    if name == "OnMapTileRenderWorker":
        from .worker import OnMapTileRenderWorker
        return OnMapTileRenderWorker
    raise AttributeError(name)


__all__ = ["_rw_trace", "_rw_file_signature", "_onmap_render_process_main", "OnMapTileRenderWorker"]
