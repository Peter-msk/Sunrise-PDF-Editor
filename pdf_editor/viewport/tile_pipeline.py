from __future__ import annotations

from .tile_request import ViewportTileRequest
from ..secure_io import document_descriptor
from ..config_env import SECURE_NATIVE_SHARED_INPUT_ENABLED


def build_viewport_tile_request(
    *,
    request_id: str,
    doc: object,
    snapshot_path: str,
    snapshot_key: str,
    base_key: str,
    tile_key: str,
    page_index: int,
    zoom: float,
    canvas_width: int,
    canvas_height: int,
    visible: tuple[int, int, int, int],
    tile_rect: tuple[int, int, int, int],
    request_priority: int,
    request_kind: str,
    pipeline_id: str,
    render_profile: str,
    native_required: bool,
    preferred_transport: str,
    preferred_backend: str,
    mmap_min_bytes: int,
    shared_memory_allowed: bool,
    shared_memory_min_bytes: int,
    standard_pdf_guard: bool,
    onmap_mode: bool,
    heavy_layer_mode: bool,
) -> ViewportTileRequest:
    secure_source = None
    if bool(getattr(doc, "is_secure_direct", False)):
        if not bool(SECURE_NATIVE_SHARED_INPUT_ENABLED):
            raise RuntimeError("secure shared-memory renderer input is disabled")
        secure_source = getattr(doc, "secure_snapshot_source", None) or getattr(doc, "secure_source", None)
    descriptor = document_descriptor(secure_source)
    return ViewportTileRequest(
        request_id=str(request_id),
        doc_token=str(id(doc)),
        snapshot_path=str(snapshot_path),
        snapshot_key=str(snapshot_key),
        document_transport=str(descriptor.get("document_transport", "path") or "path"),
        document_shm_name=str(descriptor.get("document_shm_name", "") or ""),
        document_shm_size=int(descriptor.get("document_shm_size", 0) or 0),
        document_identity=str(descriptor.get("document_identity", "") or ""),
        document_generation=int(descriptor.get("document_generation", 0) or 0),
        base_key=str(base_key),
        tile_key=str(tile_key),
        layer_hash=str(getattr(doc, "layer_state_hash", "") or ""),
        page_index=int(page_index),
        zoom=float(zoom),
        canvas_width=int(canvas_width),
        canvas_height=int(canvas_height),
        visible=tuple(int(v) for v in visible),
        tile_rect=tuple(int(v) for v in tile_rect),
        request_priority=int(request_priority),
        request_kind=str(request_kind),
        pipeline_id=str(pipeline_id),
        document_profile=str(getattr(doc, "document_profile", "standard") or "standard"),
        standard_pdf_guard=bool(standard_pdf_guard),
        onmap_mode=bool(onmap_mode),
        heavy_layer_mode=bool(heavy_layer_mode),
        render_profile=str(render_profile or "interactive"),
        interactive_preview=str(render_profile).strip().lower() in {"interactive", "fast", "preview"},
        native_required=bool(native_required),
        preferred_transport=str(preferred_transport or "shared_memory"),
        preferred_backend=str(preferred_backend or "pdfium_native"),
        mmap_min_bytes=int(mmap_min_bytes),
        shared_memory_allowed=bool(shared_memory_allowed),
        shared_memory_min_bytes=int(shared_memory_min_bytes),
    )
