from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ViewportTileRequest:
    request_id: str
    doc_token: str
    snapshot_path: str
    snapshot_key: str
    document_transport: str
    document_shm_name: str
    document_shm_size: int
    document_identity: str
    document_generation: int
    base_key: str
    tile_key: str
    layer_hash: str
    page_index: int
    zoom: float
    canvas_width: int
    canvas_height: int
    visible: tuple[int, int, int, int]
    tile_rect: tuple[int, int, int, int]
    request_priority: int
    request_kind: str
    pipeline_id: str
    document_profile: str
    standard_pdf_guard: bool
    onmap_mode: bool
    heavy_layer_mode: bool
    render_profile: str
    interactive_preview: bool
    native_required: bool
    preferred_transport: str
    preferred_backend: str
    mmap_min_bytes: int
    shared_memory_allowed: bool
    shared_memory_min_bytes: int

    def to_payload(self) -> dict:
        return {
            "request_id": self.request_id,
            "doc_token": self.doc_token,
            "snapshot_path": self.snapshot_path,
            "snapshot_key": self.snapshot_key,
            "document_transport": self.document_transport,
            "document_shm_name": self.document_shm_name,
            "document_shm_size": int(self.document_shm_size),
            "document_identity": self.document_identity,
            "document_generation": int(self.document_generation),
            "base_key": self.base_key,
            "tile_key": self.tile_key,
            "layer_hash": self.layer_hash,
            "page_index": int(self.page_index),
            "zoom": float(self.zoom),
            "canvas_width": int(self.canvas_width),
            "canvas_height": int(self.canvas_height),
            "visible": tuple(int(v) for v in self.visible),
            "tile_rect": tuple(int(v) for v in self.tile_rect),
            "request_priority": int(self.request_priority),
            "request_kind": self.request_kind,
            "pipeline_id": self.pipeline_id,
            "document_profile": self.document_profile,
            "standard_pdf_guard": bool(self.standard_pdf_guard),
            "onmap_mode": bool(self.onmap_mode),
            "heavy_layer_mode": bool(self.heavy_layer_mode),
            "render_profile": self.render_profile,
            "interactive_preview": bool(self.interactive_preview),
            "native_required": bool(self.native_required),
            "preferred_transport": self.preferred_transport,
            "preferred_backend": self.preferred_backend,
            "mmap_min_bytes": int(self.mmap_min_bytes),
            "shared_memory_allowed": bool(self.shared_memory_allowed),
            "shared_memory_min_bytes": int(self.shared_memory_min_bytes),
        }
