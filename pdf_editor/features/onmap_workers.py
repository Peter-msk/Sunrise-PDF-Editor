from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *
from ..export import task_builder as export_task_builder
from ..secure_io import open_fitz_from_descriptor

class _LayerAtlasBuildWorker(QObject):
    """Build + self-validate a layer atlas off the GUI thread (E).

    Receives only a source path (serializable); opens its own documents via
    pikepdf/fitz inside `layer_atlas.build_atlas_pdf` /
    `validate_atlas_against_ground_truth`. Never touches the live GUI
    fitz.Document. Emits a plain dict result either way -- ok=True with a
    page_map, or ok=False with a `reason` the caller uses to permanently mark
    this document as atlas-unsupported (safe, one-time fallback decision).
    """

    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, token: str, doc_token: str, source_path: str, atlas_path: str) -> None:
        super().__init__()
        self.token = str(token)
        self.doc_token = str(doc_token)
        self.source_path = str(source_path)
        self.atlas_path = str(atlas_path)

    @Slot()
    def run(self) -> None:
        started = time.time()
        try:
            from ..viewport import layer_atlas as _atlas
            build_result = _atlas.build_atlas_pdf(self.source_path, self.atlas_path)
            if not build_result.get("ok"):
                self.finished.emit({
                    "token": self.token, "doc_token": self.doc_token, "ok": False,
                    "reason": f"build:{build_result.get('reason')}", "page_map": [],
                    "elapsed_ms": int((time.time() - started) * 1000),
                })
                return
            page_map = build_result.get("page_map") or []
            validation = _atlas.validate_atlas_against_ground_truth(self.source_path, self.atlas_path, page_map)
            if not validation.get("ok"):
                self.finished.emit({
                    "token": self.token, "doc_token": self.doc_token, "ok": False,
                    "reason": f"validate:{validation.get('reason')}:{validation.get('mean_abs_diff')}",
                    "page_map": [], "elapsed_ms": int((time.time() - started) * 1000),
                })
                return
            self.finished.emit({
                "token": self.token, "doc_token": self.doc_token, "ok": True,
                "reason": None, "page_map": page_map, "atlas_path": self.atlas_path,
                "mean_abs_diff": validation.get("mean_abs_diff"),
                "elapsed_ms": int((time.time() - started) * 1000),
            })
        except Exception as exc:
            self.failed.emit({
                "token": self.token, "doc_token": self.doc_token,
                "error": str(exc), "traceback": traceback.format_exc(limit=8),
            })


class _OnMapLayerScanWorker(QObject):
    """Read OCG layer metadata from a separate fitz.Document off the GUI thread.

    The live GUI document is never moved to this worker.  It opens the PDF path
    read-only, extracts serializable layer configs, computes a stable state hash,
    then closes the document before emitting the result.
    """

    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, path: str, doc_token: str, file_name: str, size_bytes: int, likely_onmap: bool, document_descriptor: dict | None = None) -> None:
        super().__init__()
        self.path = str(path)
        self.doc_token = str(doc_token)
        self.file_name = str(file_name or Path(path).name)
        self.size_bytes = int(size_bytes or 0)
        self.likely_onmap = bool(likely_onmap)
        self.document_descriptor = dict(document_descriptor or {})


    @Slot()
    def run(self) -> None:
        opened = None
        mapping = None
        try:
            started = time.time()
            opened, mapping = open_fitz_from_descriptor(self.document_descriptor, self.path)
            getter = getattr(opened, "layer_ui_configs", None)
            configs = [dict(x) for x in list(getter() or [])] if callable(getter) else []
            profile_data = _classify_layer_scan_result(
                opened,
                configs,
                int(self.size_bytes),
                bool(self.likely_onmap),
                heavy_layer_force_count_threshold=int(HEAVY_LAYER_FORCE_COUNT_THRESHOLD),
                heavy_layer_count_threshold=int(HEAVY_LAYER_COUNT_THRESHOLD),
                heavy_layer_file_bytes=int(HEAVY_LAYER_FILE_BYTES),
                reason_suffix="worker_scan",
            )
            self.finished.emit({
                "doc_token": self.doc_token,
                "path": self.path,
                "file_name": self.file_name,
                **profile_data,
                "elapsed_ms": int((time.time() - started) * 1000),
            })
        except Exception as exc:
            self.failed.emit({
                "doc_token": self.doc_token,
                "path": self.path,
                "file_name": self.file_name,
                "error": str(exc),
                "traceback": traceback.format_exc(limit=8),
            })
        finally:
            try:
                if opened is not None:
                    opened.close()
            except Exception:
                pass
            try:
                if mapping is not None:
                    mapping.close()
            except Exception:
                pass


from ..onmap_export import (
    _OnMapImageExportOptionsDialog,
    _OnMapImageExportWorker,
)
from ..viewport.snapshot_manager import (
    build_layer_ui_number_to_ocg_xref_map,
    sync_persistent_ocg_state_on_target,
    snapshot_session_cache_dir,
    SnapshotWriteWorker as _SnapshotWriteWorker,
)


class _OnMapExportGuiBridge(QObject):
    """GUI-thread QObject receiver for On-Map export worker signals."""

    def __init__(self, on_progress, on_finished, on_failed, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._on_progress = on_progress
        self._on_finished = on_finished
        self._on_failed = on_failed

    @Slot(object)
    def handle_progress(self, payload: object) -> None:
        self._on_progress(payload)

    @Slot(object)
    def handle_finished(self, payload: object) -> None:
        self._on_finished(payload)

    @Slot(object)
    def handle_failed(self, payload: object) -> None:
        self._on_failed(payload)
