from __future__ import annotations

import gc
import multiprocessing as mp
import os
import time
import traceback
from pathlib import Path
from queue import Empty

from ..config_env import ONMAP_WORKER_SHARED_MEMORY_ENABLED, ONMAP_WORKER_SHARED_MEMORY_MIN_BYTES
from ..secure_io import (
    DOCUMENT_TRANSPORT_SHARED_MEMORY,
    open_fitz_from_descriptor,
)
from .helpers import _rw_file_signature, _rw_trace

def _onmap_render_process_main(job_q: mp.Queue, result_q: mp.Queue) -> None:
    """Isolated On-Map tile renderer process.

    This process is intentionally independent from the Qt GUI process. Normal
    On-Map documents keep the established path-based fast path. Secure-storage
    documents may instead be opened from a named read-only mapping created by
    the signed main process.  No live fitz.Document/Page/Pixmap is shared with
    the GUI process.
    """
    try:
        import fitz  # type: ignore
    except Exception as exc:  # pragma: no cover - child process diagnostics
        _rw_trace(result_q, "process_worker_import_failed", error=str(exc))
        try:
            result_q.put({"type": "failed", "request_id": "", "doc_token": "", "error": f"fitz import failed: {exc}"})
        except Exception:
            pass
        return

    doc = None
    doc_path = ""
    doc_sig = ""
    doc_mapping = None
    displaylist = None
    displaylist_key = ""
    rendered_count = 0
    shared_memory_enabled = bool(ONMAP_WORKER_SHARED_MEMORY_ENABLED)
    shared_memory_min_bytes = int(ONMAP_WORKER_SHARED_MEMORY_MIN_BYTES)

    # E: layer-atlas state (mupdf backend only). Kept entirely separate from
    # the combined-snapshot `doc`/`displaylist` cache above: the atlas is
    # opened once per source-file signature and its per-page display lists are
    # cached for the life of THIS process (not invalidated by layer toggles,
    # since a toggle only changes which already-built pages get composited).
    atlas_doc = None
    atlas_path_cached = ""
    atlas_sig_cached = ""
    atlas_dl_cache: dict = {}

    def close_atlas() -> None:
        nonlocal atlas_doc, atlas_path_cached, atlas_sig_cached, atlas_dl_cache
        try:
            atlas_dl_cache = {}
            if atlas_doc is not None:
                atlas_doc.close()
        except Exception:
            pass
        finally:
            atlas_doc = None
            atlas_path_cached = ""
            atlas_sig_cached = ""

    def ensure_atlas_doc(path: str):
        nonlocal atlas_doc, atlas_path_cached, atlas_sig_cached
        sig = _rw_file_signature(path)
        if atlas_doc is not None and atlas_path_cached == str(path) and atlas_sig_cached == sig:
            return atlas_doc
        close_atlas()
        atlas_doc = fitz.open(str(path))
        atlas_path_cached = str(path)
        atlas_sig_cached = sig
        return atlas_doc

    def get_atlas_displaylist(page_index: int):
        cached = atlas_dl_cache.get(int(page_index))
        if cached is not None:
            return cached
        dl = atlas_doc[int(page_index)].get_displaylist()
        atlas_dl_cache[int(page_index)] = dl
        return dl

    def render_atlas_tile(request: dict, tile_rect: tuple, zoom: float):
        """Render one tile by compositing the currently-active atlas layer
        pairs. Raises on any failure -- caller falls back to the snapshot path.
        """
        from ..viewport import layer_atlas as _atlas  # local import: child process only

        atlas_path = str(request.get("atlas_path", "") or "")
        active_pairs = list(request.get("atlas_active_pairs") or [])
        if not atlas_path or not Path(atlas_path).exists() or not active_pairs:
            raise ValueError("atlas render requested without a valid atlas_path/active_pairs")
        ensure_atlas_doc(atlas_path)
        tx0, ty0, tx1, ty1 = tile_rect
        clip = fitz.Rect(float(tx0) / zoom, float(ty0) / zoom, float(tx1) / zoom, float(ty1) / zoom)
        mtx = fitz.Matrix(zoom, zoom)
        layer_renders = []
        for pair in active_pairs:
            white_idx, black_idx = int(pair[0]), int(pair[1])
            white_dl = get_atlas_displaylist(white_idx)
            black_dl = get_atlas_displaylist(black_idx)
            fg, a = _atlas.true_alpha_from_pair(white_dl, black_dl, mtx, clip)
            layer_renders.append((fg, a))
        composite = _atlas.composite_layers(layer_renders)
        height, width = composite.shape[0], composite.shape[1]
        return composite.tobytes(), width, height, width * 3

    def close_doc() -> None:
        nonlocal doc, doc_path, doc_sig, doc_mapping, displaylist, displaylist_key
        try:
            displaylist = None
            displaylist_key = ""
            if doc is not None:
                doc.close()
        except Exception:
            pass
        finally:
            doc = None
            doc_path = ""
            doc_sig = ""
            try:
                if doc_mapping is not None:
                    doc_mapping.close()
            except Exception:
                pass
            doc_mapping = None
            try:
                gc.collect()
            except Exception:
                pass

    def ensure_doc(path: str, request: dict):
        nonlocal doc, doc_path, doc_sig, doc_mapping
        transport = str(request.get("document_transport", "path") or "path")

        # Preserve the mature On-Map path pipeline byte-for-byte in behavior.
        # The mapped-input branch is entered only for secure-storage requests.
        if transport != DOCUMENT_TRANSPORT_SHARED_MEMORY:
            sig = _rw_file_signature(path)
            if doc is not None and doc_path == str(path) and doc_sig == sig:
                return doc
            close_doc()
            open_started = time.monotonic()
            _rw_trace(result_q, "process_worker_doc_open_begin", path=str(path), document_transport="path")
            doc = fitz.open(str(path))
            doc_path = str(path)
            doc_sig = sig
            # C: surface reopen cost so field-testing can see whether repeated
            # layer-toggle reopens (unavoidable: the file content actually changed)
            # are a residual bottleneck for a given On-Map file.
            _rw_trace(
                result_q,
                "process_worker_doc_open_done",
                path=str(path),
                pages=int(doc.page_count),
                elapsed_ms=int((time.monotonic() - open_started) * 1000),
                file_bytes=int(Path(path).stat().st_size) if Path(path).exists() else 0,
                document_transport="path",
            )
            return doc

        descriptor = {
            "document_transport": transport,
            "document_shm_name": str(request.get("document_shm_name", "") or ""),
            "document_shm_size": int(request.get("document_shm_size", 0) or 0),
            "document_identity": str(request.get("document_identity", "") or ""),
            "document_generation": int(request.get("document_generation", 0) or 0),
        }
        sig = "|".join([
            str(descriptor["document_identity"]),
            str(descriptor["document_generation"]),
            str(descriptor["document_shm_name"]),
            str(descriptor["document_shm_size"]),
        ])
        if doc is not None and doc_path == "" and doc_sig == sig:
            return doc
        close_doc()
        open_started = time.monotonic()
        _rw_trace(
            result_q,
            "process_worker_doc_open_begin",
            path="",
            document_transport=transport,
            document_identity=str(descriptor["document_identity"]),
            document_generation=int(descriptor["document_generation"]),
            file_bytes=int(descriptor["document_shm_size"]),
        )
        doc, doc_mapping = open_fitz_from_descriptor(descriptor, "")
        doc_path = ""
        doc_sig = sig
        _rw_trace(
            result_q,
            "process_worker_doc_open_done",
            path="",
            pages=int(doc.page_count),
            elapsed_ms=int((time.monotonic() - open_started) * 1000),
            file_bytes=int(descriptor["document_shm_size"]),
            document_transport=transport,
            document_identity=str(descriptor["document_identity"]),
            document_generation=int(descriptor["document_generation"]),
        )
        return doc

    def ensure_displaylist(local_doc, request: dict):
        nonlocal displaylist, displaylist_key
        page_index = int(request.get("page_index", 0) or 0)
        key = "|".join([
            str(request.get("snapshot_key", "")),
            str(doc_sig),
            f"p{page_index}",
            str(request.get("layer_hash", "")),
        ])
        if displaylist is not None and displaylist_key == key:
            _rw_trace(result_q, "process_worker_displaylist_reuse", request_id=str(request.get("request_id", "")), page_index=page_index)
            return displaylist
        _rw_trace(result_q, "process_worker_displaylist_build_begin", request_id=str(request.get("request_id", "")), page_index=page_index)
        page = local_doc.load_page(page_index)
        displaylist = page.get_displaylist()
        displaylist_key = key
        _rw_trace(result_q, "process_worker_displaylist_build_done", request_id=str(request.get("request_id", "")), page_index=page_index)
        return displaylist

    def drain_to_latest(first_request: dict | None) -> tuple[dict | None, bool]:
        """Drain queued commands before rendering; latest render wins."""
        request = first_request
        stop = False
        discarded = 0
        while True:
            try:
                msg = job_q.get_nowait()
            except Empty:
                break
            except Exception:
                break
            cmd = str((msg or {}).get("cmd", ""))
            if cmd == "stop":
                stop = True
                request = None
                break
            if cmd == "clear":
                request = None
                close_doc()
                _rw_trace(result_q, "process_worker_cleared")
                continue
            if cmd == "render":
                if request is not None:
                    discarded += 1
                request = dict((msg or {}).get("request") or {})
        if discarded:
            _rw_trace(result_q, "process_worker_discard_queued", discarded=int(discarded))
        return request, stop

    _rw_trace(result_q, "process_worker_started", pid=int(os.getpid()))
    while True:
        try:
            msg = job_q.get()
        except Exception:
            break
        cmd = str((msg or {}).get("cmd", ""))
        if cmd == "stop":
            break
        if cmd == "clear":
            close_doc()
            _rw_trace(result_q, "process_worker_cleared")
            continue
        if cmd != "render":
            continue
        request, stop = drain_to_latest(dict((msg or {}).get("request") or {}))
        if stop:
            break
        if not request:
            continue
        started = time.monotonic()
        request_id = str(request.get("request_id", ""))
        try:
            page_index = int(request.get("page_index", 0) or 0)
            zoom = float(request.get("zoom", 1.0) or 1.0)
            tile_rect = tuple(int(v) for v in (request.get("tile_rect") or (0, 0, 1, 1)))
            tx0, ty0, tx1, ty1 = tile_rect
            if tx1 <= tx0 or ty1 <= ty0:
                raise ValueError(f"invalid tile rect: {tile_rect}")

            # E: try the layer-atlas composite path first when the request
            # carries atlas info. Any failure here falls through to the
            # existing combined-snapshot path below -- never surfaces as a
            # user-visible error by itself.
            atlas_samples = None
            atlas_dims = None
            if request.get("atlas_path") and request.get("atlas_active_pairs"):
                try:
                    samples_bytes, awidth, aheight, astride = render_atlas_tile(request, tile_rect, zoom)
                    atlas_samples = samples_bytes
                    atlas_dims = (awidth, aheight, astride)
                    _rw_trace(result_q, "process_worker_atlas_tile_done", request_id=request_id, page_index=page_index, layers=len(request.get("atlas_active_pairs") or []))
                except Exception as atlas_exc:
                    _rw_trace(result_q, "process_worker_atlas_tile_failed", request_id=request_id, error=str(atlas_exc), atlas_required=bool(request.get("atlas_required", False)))
                    if bool(request.get("atlas_required", False)):
                        raise

            atlas_used = bool(atlas_samples is not None)
            if atlas_samples is not None:
                width, height, stride = atlas_dims
                raw_samples = atlas_samples
                sample_len = int(len(raw_samples))
                path = str(request.get("snapshot_path", "") or request.get("atlas_path", ""))
            else:
                path = str(request.get("snapshot_path", "") or "")
                document_transport = str(request.get("document_transport", "path") or "path")
                if document_transport != DOCUMENT_TRANSPORT_SHARED_MEMORY and (not path or not Path(path).exists()):
                    raise FileNotFoundError("snapshot PDF missing for process render")
                local_doc = ensure_doc(path, request)
                if page_index < 0 or page_index >= int(local_doc.page_count):
                    raise IndexError(f"page out of range: {page_index}")
                dlist = ensure_displaylist(local_doc, request)
                clip = fitz.Rect(float(tx0) / zoom, float(ty0) / zoom, float(tx1) / zoom, float(ty1) / zoom)
                _rw_trace(result_q, "process_worker_tile_render_begin", request_id=request_id, pipeline_id=str(request.get("pipeline_id", "")), page_index=page_index, zoom=float(zoom), tile=str(tile_rect), clip=str(clip), request_kind=str(request.get("request_kind", "")), request_priority=int(request.get("request_priority", 0) or 0))
                pix = dlist.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, alpha=False)
                width, height, stride = int(pix.width), int(pix.height), int(pix.stride)
                raw_samples = bytes(pix.samples)
                sample_len = int(len(raw_samples))
                try:
                    del pix
                except Exception:
                    pass
            payload = {
                "type": "ready",
                "request_id": request_id,
                "doc_token": request.get("doc_token", ""),
                "snapshot_path": path,
                "snapshot_key": request.get("snapshot_key", ""),
                "base_key": request.get("base_key", ""),
                "tile_key": request.get("tile_key", ""),
                "page_index": page_index,
                "zoom": float(zoom),
                "canvas_width": int(request.get("canvas_width", 1) or 1),
                "canvas_height": int(request.get("canvas_height", 1) or 1),
                "tile_rect": tile_rect,
                "width": int(width),
                "height": int(height),
                "stride": int(stride),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "sample_nbytes": sample_len,
                "pipeline_id": request.get("pipeline_id", ""),
                "request_kind": request.get("request_kind", ""),
                "request_priority": int(request.get("request_priority", 0) or 0),
                "atlas_used": bool(atlas_used),
                "document_transport": str(request.get("document_transport", "path") or "path"),
                "document_identity": str(request.get("document_identity", "") or ""),
                "document_generation": int(request.get("document_generation", 0) or 0),
            }
            used_shared_memory = False
            if shared_memory_enabled and sample_len >= int(shared_memory_min_bytes):
                try:
                    from multiprocessing.shared_memory import SharedMemory
                    shm = SharedMemory(create=True, size=sample_len)
                    shm.buf[:sample_len] = raw_samples
                    payload["transport"] = "shared_memory"
                    payload["shm_name"] = shm.name
                    payload["shm_size"] = sample_len
                    # Close this process' handle.  The GUI process opens, copies,
                    # closes, and unlinks.  If the GUI dies first, the OS cleanup
                    # path handles the remaining segment on Windows; POSIX may log
                    # a resource_tracker warning but the main app remains safe.
                    try:
                        shm.close()
                    except Exception:
                        pass
                    used_shared_memory = True
                    _rw_trace(result_q, "process_worker_shared_memory_created", request_id=request_id, nbytes=sample_len)
                except Exception as exc:
                    payload["transport"] = "queue_bytes"
                    payload["samples"] = raw_samples
                    _rw_trace(result_q, "process_worker_shared_memory_failed", request_id=request_id, error=str(exc), nbytes=sample_len)
            if not used_shared_memory:
                payload["transport"] = "queue_bytes"
                payload["samples"] = raw_samples
            try:
                del raw_samples
            except Exception:
                pass
            rendered_count += 1
            result_q.put(payload)
            _rw_trace(result_q, "process_worker_tile_render_done", request_id=request_id, pipeline_id=str(request.get("pipeline_id", "")), page_index=page_index, width=int(payload["width"]), height=int(payload["height"]), elapsed_ms=int(payload["elapsed_ms"]), rendered_count=int(rendered_count))
        except Exception as exc:
            try:
                result_q.put({
                    "type": "failed",
                    "request_id": request_id,
                    "doc_token": request.get("doc_token", ""),
                    "error": str(exc),
                    "traceback": traceback.format_exc(limit=8),
                })
            except Exception:
                pass
            _rw_trace(result_q, "process_worker_tile_render_failed", request_id=request_id, error=str(exc))
    close_doc()
    close_atlas()
    _rw_trace(result_q, "process_worker_stopped")

__all__ = ["_onmap_render_process_main"]
