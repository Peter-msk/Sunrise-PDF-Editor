from __future__ import annotations

from ._imports import *
from .storage import (
    _snapshot_file_signature, _snapshot_output_key, snapshot_session_cache_dir,
    ensure_snapshot_base_standalone, build_secure_memory_snapshot,
)
from .worker import SnapshotWriteWorker


def ensure_worker_preview_snapshot_pdf(owner: object, work_doc: PdfWorkDocument) -> tuple[str, str]:
    ensure_started = time.monotonic()
    pipeline_id = str(getattr(work_doc, "layer_preview_pipeline_id", "") or "")
    if bool(ONMAP_LAYER_PREVIEW_TRACE_ENABLED):
        diag_event("worker_snapshot_ensure_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, native_snapshot_required=bool(getattr(work_doc, "native_snapshot_required", False)), layer_hash=str(getattr(work_doc, "layer_state_hash", "")))

    # Secure-storage branch.  Never create an AppData PDF copy.  The original
    # read-only mapping is used for unchanged state; committed layer changes are
    # materialized into a named in-memory PDF snapshot.
    if bool(getattr(work_doc, "is_secure_direct", False)):
        if not bool(SECURE_MEMORY_SNAPSHOT_ENABLED):
            raise RuntimeError("secure memory snapshot mode is disabled")
        no_pending = not bool(getattr(work_doc, "onmap_pending_layer_states", {}) or getattr(work_doc, "pending_layer_states", {}))
        if no_pending and not bool(getattr(work_doc, "native_snapshot_required", False)):
            source = getattr(work_doc, "secure_source", None)
            if source is None:
                raise RuntimeError("secure source mapping is unavailable")
            key_source = "|".join([
                str(getattr(work_doc, "source_identity", "") or getattr(source, "identity", "")),
                str(getattr(work_doc, "source_size_bytes", 0) or getattr(source, "size", 0)),
                str(getattr(work_doc, "layer_state_hash", "")),
                "secure-original-first-render-v1",
            ])
            original_key = "secure_orig_" + hashlib.sha256(key_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
            work_doc.worker_preview_path = ""
            work_doc.worker_preview_key = original_key
            work_doc.worker_preview_source_path = ""
            work_doc.secure_snapshot_source = None
            diag_event("worker_snapshot_secure_original_mapping", doc=work_doc.file_name, key=original_key, bytes=int(getattr(source, "size", 0) or 0))
            return "", original_key

        layer_hash = str(getattr(work_doc, "layer_state_hash", "") or "no-layer-hash")
        # Include live-document generations in the key.  A page/text/annotation
        # edit can leave the layer hash unchanged, so a layer-only key could
        # otherwise reuse a stale secure snapshot.
        key_source = "|".join([
            str(owner._onmap_document_cache_key(work_doc)),
            str(layer_hash),
            str(int(getattr(work_doc, "render_generation", 0) or 0)),
            str(int(getattr(work_doc, "history_cursor", -1) or -1)),
            str(int(getattr(getattr(work_doc, "doc", None), "page_count", 0) or 0)),
            str(bool(getattr(work_doc, "dirty", False))),
            "secure-worker-live-document-snapshot-v2",
        ])
        key = hashlib.sha256(key_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
        existing = getattr(work_doc, "secure_snapshot_source", None)
        if (
            str(getattr(work_doc, "worker_preview_key", "") or "") == key
            and existing is not None
            and not bool(getattr(existing, "closed", False))
            and int(getattr(existing, "size", 0) or 0) > 0
        ):
            diag_event("worker_snapshot_secure_memory_hit", doc=work_doc.file_name, key=key, bytes=int(getattr(existing, "size", 0) or 0))
            return "", key

        # Serialize the current GUI-owned document, not the immutable original
        # source mapping.  This preserves page insertion/deletion, annotations,
        # text edits and every other in-session structural change.  It is kept
        # synchronous because fitz.Document is GUI-thread owned and must never
        # cross into SnapshotWriteWorker.
        configs = owner._get_layer_configs(work_doc, force=False)
        target_states = _current_committed_layer_states(work_doc, configs)
        try:
            if hasattr(owner, "_sync_persistent_ocg_state_for_doc"):
                owner._sync_persistent_ocg_state_for_doc(
                    work_doc,
                    target_states=target_states,
                    configs=configs,
                )
        except Exception as sync_exc:
            diag_event(
                "worker_snapshot_secure_live_ocg_sync_failed",
                doc=work_doc.file_name,
                error=str(sync_exc),
            )
        payload = work_doc.doc.tobytes(garbage=0, deflate=False)
        if not payload:
            raise RuntimeError("secure live-document snapshot serialization returned no data")
        if len(payload) > int(SECURE_SHARED_DOCUMENT_MAX_BYTES):
            raise RuntimeError(
                f"secure live-document snapshot exceeds configured limit: {len(payload)} > {int(SECURE_SHARED_DOCUMENT_MAX_BYTES)}"
            )
        mapping = NamedDocumentMapping.from_bytes(
            payload,
            identity_seed=key,
            generation=int(getattr(work_doc, "secure_document_generation", 0) or 0) + 1,
        )
        old = getattr(work_doc, "secure_snapshot_source", None)
        if old is not None and old is not mapping:
            try:
                old.close()
            except Exception:
                pass
        work_doc.secure_snapshot_source = mapping
        work_doc.secure_document_generation = int(getattr(mapping, "generation", 0) or 0)
        work_doc.secure_last_snapshot_generation = int(getattr(mapping, "generation", 0) or 0)
        work_doc.secure_last_snapshot_bytes = int(getattr(mapping, "size", 0) or 0)
        work_doc.worker_preview_path = ""
        work_doc.worker_preview_key = key
        work_doc.worker_preview_source_path = ""
        diag_event("worker_snapshot_secure_memory_done", doc=work_doc.file_name, key=key, bytes=int(mapping.size), generation=int(mapping.generation), elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
        return "", key

    # Fast path: unchanged initial state renders directly from the original PDF.
    try:
        no_pending = not bool(getattr(work_doc, "onmap_pending_layer_states", {}) or getattr(work_doc, "pending_layer_states", {}))
        if (
            bool(ONMAP_NATIVE_ORIGINAL_FIRST_RENDER)
            and no_pending
            and not bool(getattr(work_doc, "native_snapshot_required", False))
            and Path(work_doc.path).exists()
            and Path(work_doc.path).stat().st_size > 0
        ):
            st = Path(work_doc.path).stat()
            original_key_source = "|".join([
                str(Path(work_doc.path).resolve()),
                str(int(st.st_size)),
                str(int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000)))),
                str(getattr(work_doc, "layer_state_hash", "")),
                "native-original-first-render-v1",
            ])
            original_key = "orig_" + hashlib.sha256(original_key_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
            work_doc.worker_preview_path = str(work_doc.path)
            work_doc.worker_preview_key = original_key
            work_doc.worker_preview_source_path = str(work_doc.path)
            work_doc.native_original_preview_key = original_key
            diag_event("worker_snapshot_original_path", doc=work_doc.file_name, path=str(work_doc.path), key=original_key)
            return str(work_doc.path), original_key
    except Exception as original_exc:
        diag_event("worker_snapshot_original_path_skip", doc=getattr(work_doc, "file_name", None), error=str(original_exc))

    # Snapshot key represents the whole document at one committed OCG state.
    layer_hash = str(getattr(work_doc, "layer_state_hash", "") or "no-layer-hash")
    key_source = "|".join([
        str(owner._onmap_document_cache_key(work_doc)),
        str(layer_hash),
        "worker-layer-state-snapshot-v2",
    ])
    key = hashlib.sha256(key_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
    existing_key = str(getattr(work_doc, "worker_preview_key", "") or "")
    existing_path = Path(str(getattr(work_doc, "worker_preview_path", "") or ""))
    if existing_key == key and existing_path.exists() and existing_path.stat().st_size > 0:
        if bool(ONMAP_LAYER_PREVIEW_TRACE_ENABLED):
            diag_event("worker_snapshot_current_hit", doc=work_doc.file_name, pipeline_id=pipeline_id, key=key, path=str(existing_path), elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
        return str(existing_path), key

    # Incremental synchronous path (P1).  This still runs on the GUI thread, but
    # only writes the small OCG delta into a reused base copy, so it is cheap.
    if bool(ONMAP_SNAPSHOT_INCREMENTAL_ENABLED):
        try:
            configs = owner._get_layer_configs(work_doc, force=False)
            target_states = _current_committed_layer_states(work_doc, configs)
            session_cache_dir = snapshot_session_cache_dir(f"sync:{id(work_doc)}")
            base_path, base_sig, reset = ensure_snapshot_base_standalone(
                str(work_doc.path),
                str(getattr(work_doc, "snapshot_base_path", "") or ""),
                str(getattr(work_doc, "snapshot_base_sig", "") or ""),
                int(getattr(work_doc, "snapshot_write_incr_count", 0) or 0),
                str(session_cache_dir),
            )
            if reset:
                work_doc.snapshot_write_incr_count = 0
            diag_event("worker_snapshot_incr_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, base=str(base_path), reset=bool(reset), key=key)
            _incremental_write_snapshot(base_path, configs, target_states, doc_label=getattr(work_doc, "file_name", None))
            work_doc.snapshot_base_path = str(base_path)
            work_doc.snapshot_base_sig = str(base_sig)
            work_doc.snapshot_write_incr_count = int(getattr(work_doc, "snapshot_write_incr_count", 0) or 0) + 1
            work_doc.worker_preview_path = str(base_path)
            work_doc.worker_preview_key = key
            work_doc.worker_preview_source_path = str(base_path)
            diag_event("worker_snapshot_incr_done", doc=work_doc.file_name, pipeline_id=pipeline_id, path=str(base_path), bytes=int(Path(base_path).stat().st_size) if Path(base_path).exists() else 0, incr_count=int(work_doc.snapshot_write_incr_count), elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
            return str(base_path), key
        except Exception as incr_exc:
            diag_event("worker_snapshot_incr_failed", doc=getattr(work_doc, "file_name", None), error=str(incr_exc))
            # fall through to the full-save fallback path below

    return _full_save_snapshot_fallback(owner, work_doc, key, layer_hash, pipeline_id, ensure_started)

def _current_committed_layer_states(work_doc: PdfWorkDocument, configs: list[dict]) -> dict[int, bool]:
    """Extract the committed on/off state per layer number from cached configs.

    Pending (uncommitted) states are intentionally ignored here: the snapshot
    must reflect only what has been committed via set_layer_ui_config().
    """
    states: dict[int, bool] = {}
    for cfg in list(configs or []):
        try:
            number = int(cfg.get("number", -1))
        except Exception:
            continue
        if number < 0:
            continue
        states[number] = int(cfg.get("on", 0) or 0) == 1
    return states

def _full_save_snapshot_fallback(owner, work_doc, key, layer_hash, pipeline_id, ensure_started) -> tuple[str, str]:
    """Original full doc.save() (+ optional qpdf) path, kept as a safety net."""
    if bool(ONMAP_WORKER_SNAPSHOT_CACHE_ENABLED):
        try:
            cache = getattr(work_doc, "worker_snapshot_cache", None)
            if isinstance(cache, dict):
                entry = dict(cache.get(key) or {})
                cached_path = Path(str(entry.get("path", "") or ""))
                if cached_path.exists() and cached_path.stat().st_size > 0:
                    work_doc.worker_preview_path = str(cached_path)
                    work_doc.worker_preview_key = key
                    work_doc.worker_preview_source_path = str(entry.get("source_path", str(cached_path)) or str(cached_path))
                    entry["last_used"] = time.time()
                    cache[key] = entry
                    diag_event("worker_snapshot_cache_hit", doc=work_doc.file_name, pipeline_id=pipeline_id, key=key, path=str(cached_path), elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
                    return str(cached_path), key
        except Exception as cache_exc:
            diag_event("worker_snapshot_cache_hit_failed", doc=work_doc.file_name, pipeline_id=pipeline_id, key=key, error=str(cache_exc))

    cache_dir = _snapshot_cache_dir()
    tmp_path = cache_dir / f"worker_{key}.pdf"
    try:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    except Exception:
        pass
    diag_event("worker_snapshot_save_begin", doc=work_doc.file_name, pipeline_id=pipeline_id, path=str(tmp_path), key=key, layer_hash=str(layer_hash))
    try:
        if hasattr(owner, "_sync_persistent_ocg_state_for_doc"):
            owner._sync_persistent_ocg_state_for_doc(work_doc)
    except Exception as sync_exc:
        diag_event("worker_snapshot_ocg_sync_failed", doc=work_doc.file_name, error=str(sync_exc))
    work_doc.doc.save(str(tmp_path), garbage=0, deflate=False)
    final_path = tmp_path
    # P0-2: skip the expensive structural rewrite for interactive preview unless
    # explicitly re-enabled.  Export paths do not use this snapshot.
    if bool(ONMAP_INTERACTIVE_SNAPSHOT_QPDF_REWRITE):
        try:
            if "qpdf_native_rewrite_pdf" in globals() and callable(qpdf_native_rewrite_pdf):
                qpdf_tmp = tmp_path.with_name(tmp_path.stem + "_qpdf.pdf")
                ok, result = qpdf_native_rewrite_pdf(tmp_path, qpdf_tmp)
                if ok and Path(str(result)).exists() and Path(str(result)).stat().st_size > 0:
                    final_path = Path(str(result))
                    diag_event("worker_snapshot_qpdf_rewrite_done", doc=work_doc.file_name, pipeline_id=pipeline_id, output=str(final_path), elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
                else:
                    diag_event("worker_snapshot_qpdf_rewrite_skipped", doc=work_doc.file_name, reason=str(result))
        except Exception as qpdf_exc:
            diag_event("worker_snapshot_qpdf_rewrite_failed", doc=work_doc.file_name, error=str(qpdf_exc))
    work_doc.worker_preview_path = str(final_path)
    work_doc.worker_preview_key = key
    work_doc.worker_preview_source_path = str(tmp_path)
    diag_event("worker_snapshot_save_done", doc=work_doc.file_name, pipeline_id=pipeline_id, path=str(final_path), bytes=int(final_path.stat().st_size) if final_path.exists() else 0, elapsed_ms=int((time.monotonic() - ensure_started) * 1000))
    if bool(ONMAP_WORKER_SNAPSHOT_CACHE_ENABLED):
        try:
            cache = getattr(work_doc, "worker_snapshot_cache", None)
            if not isinstance(cache, dict):
                cache = {}
                work_doc.worker_snapshot_cache = cache
            cache[key] = {"path": str(final_path), "source_path": str(tmp_path), "layer_hash": str(layer_hash), "created": time.time(), "last_used": time.time()}
            max_items = max(2, int(ONMAP_WORKER_SNAPSHOT_CACHE_MAX_ITEMS))
            while len(cache) > max_items:
                oldest_key = min(cache.keys(), key=lambda k: float(dict(cache.get(k) or {}).get("last_used", 0.0) or 0.0))
                old_entry = dict(cache.pop(oldest_key, {}) or {})
                old_path = Path(str(old_entry.get("path", "") or ""))
                old_src = Path(str(old_entry.get("source_path", "") or ""))
                for old_file in {old_path, old_src}:
                    try:
                        if old_file.exists() and old_file != final_path and old_file != tmp_path:
                            old_file.unlink(missing_ok=True)
                    except Exception:
                        pass
        except Exception as cache_store_exc:
            diag_event("worker_snapshot_cache_store_failed", doc=work_doc.file_name, pipeline_id=pipeline_id, key=key, error=str(cache_store_exc))
    try:
        pdfs = sorted(cache_dir.glob("worker_*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
        keep = max(1, int(ONMAP_WORKER_SNAPSHOT_KEEP_MAX))
        for old in pdfs[keep * 2:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass
    return str(final_path), key
