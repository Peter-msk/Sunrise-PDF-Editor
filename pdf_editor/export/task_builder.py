from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OnMapExportTaskSpec:
    source_path: str
    snapshot_key: str
    doc: str
    page_index: int
    out_path: str
    zoom: float
    effective_dpi: int
    image_format: str
    png_mode: str
    context: str
    png_threshold: int = 12
    layer_states: dict | None = None
    apply_layer_states: bool = False
    document_transport: str = "path"
    document_shm_name: str = ""
    document_shm_size: int = 0
    document_identity: str = ""
    document_generation: int = 0

    def to_worker_task(self) -> dict:
        return {
            "source_path": self.source_path,
            "snapshot_key": self.snapshot_key,
            "doc": self.doc,
            "page_index": int(self.page_index),
            "out_path": self.out_path,
            "zoom": float(self.zoom),
            "effective_dpi": int(self.effective_dpi),
            "image_format": self.image_format,
            "png_mode": self.png_mode,
            "context": self.context,
            "png_threshold": int(self.png_threshold),
            "layer_states": dict(self.layer_states or {}),
            "apply_layer_states": bool(self.apply_layer_states),
            "document_transport": str(self.document_transport or "path"),
            "document_shm_name": str(self.document_shm_name or ""),
            "document_shm_size": int(self.document_shm_size or 0),
            "document_identity": str(self.document_identity or ""),
            "document_generation": int(self.document_generation or 0),
        }


def build_onmap_export_task_spec(
    *,
    source_path: str | Path,
    snapshot_key: str,
    doc_name: str,
    page_index: int,
    out_path: str | Path,
    zoom: float,
    effective_dpi: int,
    image_format: str,
    png_mode: str,
    context: str,
    png_threshold: int = 12,
    layer_states: dict | None = None,
    apply_layer_states: bool = False,
    document_transport: str = "path",
    document_shm_name: str = "",
    document_shm_size: int = 0,
    document_identity: str = "",
    document_generation: int = 0,
) -> OnMapExportTaskSpec:
    fmt = str(image_format or "png").lower()
    if fmt in {"jpeg"}:
        fmt = "jpg"
    if fmt not in {"png", "jpg"}:
        fmt = "png"
    return OnMapExportTaskSpec(
        source_path=str(source_path),
        snapshot_key=str(snapshot_key or "original"),
        doc=str(doc_name or Path(str(source_path)).name),
        page_index=int(page_index),
        out_path=str(out_path),
        zoom=float(zoom),
        effective_dpi=int(effective_dpi),
        image_format=fmt,
        png_mode=str(png_mode or "alpha").lower(),
        context=str(context or "onmap_export"),
        png_threshold=max(4, min(36, int(png_threshold or 12))),
        layer_states=dict(layer_states or {}),
        apply_layer_states=bool(apply_layer_states),
        document_transport=str(document_transport or "path"),
        document_shm_name=str(document_shm_name or ""),
        document_shm_size=max(0, int(document_shm_size or 0)),
        document_identity=str(document_identity or ""),
        document_generation=int(document_generation or 0),
    )
