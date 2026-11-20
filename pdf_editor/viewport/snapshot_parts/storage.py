from __future__ import annotations

from ._imports import *
from .layer_state import sync_persistent_ocg_state_on_target


def _snapshot_cache_dir() -> Path:
    d = app_data_dir() / "render_cache" / "worker"
    d.mkdir(parents=True, exist_ok=True)
    return d

def snapshot_session_cache_dir(session_key: str | None = None) -> Path:
    """Return a per-document-session cache directory for mutable incr bases.

    Incremental snapshots mutate the reused base copy.  Therefore two opened
    tabs must not share the same base PDF even when they point at the same source
    file.  The session key is intentionally separate from the stable document
    cache key used for rendered tile reuse.
    """
    root = _snapshot_cache_dir()
    if not session_key:
        return root
    safe = hashlib.sha256(str(session_key).encode("utf-8", errors="ignore")).hexdigest()[:16]
    d = root / f"doc_{safe}"
    d.mkdir(parents=True, exist_ok=True)
    return d

def ensure_snapshot_base_standalone(
    source_path: str,
    base_path: str,
    base_sig: str,
    incr_count: int,
    cache_dir: str | None = None,
) -> tuple[str, str, bool]:
    """Return (base_path, base_sig, reset) for the incremental base copy.

    The base copy is reused while the source signature is unchanged and the
    incremental-write count is under the reset threshold.  Otherwise a fresh
    OS-level copy is made (no fitz parsing).  `reset` is True when a new copy
    was created (so callers know to zero their incr counter).
    """
    src = Path(source_path)
    sig = _snapshot_file_signature(src)
    reset_threshold = int(ONMAP_SNAPSHOT_INCR_RESET_THRESHOLD)
    reuse = (
        bool(base_path)
        and sig == base_sig
        and Path(base_path).exists()
        and Path(base_path).stat().st_size > 0
        and int(incr_count) < reset_threshold
    )
    if reuse:
        return str(base_path), sig, False
    cdir = Path(cache_dir) if cache_dir else _snapshot_cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(sig.encode("utf-8", errors="ignore")).hexdigest()[:16]
    new_base = cdir / f"base_{digest}.pdf"
    # Remove a stale same-name copy before re-copying so a mid-copy crash cannot
    # leave a truncated file that later passes the size>0 reuse check.
    try:
        if new_base.exists():
            new_base.unlink(missing_ok=True)
    except Exception:
        pass
    shutil.copyfile(str(src), str(new_base))
    return str(new_base), sig, True

def _snapshot_file_signature(path) -> str:
    try:
        p = Path(path)
        st = p.stat()
        return f"{p.resolve()}|{int(st.st_size)}|{int(getattr(st, 'st_mtime_ns', int(st.st_mtime * 1_000_000_000)))}"
    except Exception:
        return str(path)

def _incremental_write_snapshot(
    base_path: str,
    configs: list[dict],
    target_states: dict[int, bool],
    doc_label: str | None = None,
) -> None:
    """Open the base copy, apply the OCG delta, saveIncr(), close (flush)."""
    doc = fitz.open(str(base_path))
    try:
        sync_persistent_ocg_state_on_target(
            doc,
            configs=list(configs or []),
            target_states=dict(target_states or {}),
            doc_label=doc_label,
        )
        doc.saveIncr()
    finally:
        try:
            doc.close()
        except Exception:
            pass

def _snapshot_output_key(base_path: str, generation: int, layer_hash: str) -> str:
    source = "|".join([str(base_path), str(int(generation)), str(layer_hash), "incr-snapshot-v1"])
    return "incr_" + hashlib.sha256(source.encode("utf-8", errors="ignore")).hexdigest()[:24]

def build_secure_memory_snapshot(
    source_descriptor: dict,
    configs: list[dict],
    target_states: dict[int, bool],
    *,
    generation: int,
    identity_seed: str,
    doc_label: str = "",
) -> NamedDocumentMapping:
    """Materialize one committed OCG state without writing a PDF to disk.

    This function is used only by the secure-storage branch.  The established
    path-based incremental snapshot code below remains unchanged for normal
    local/network On-Map PDFs.
    """
    opened = None
    source_mapping = None
    try:
        opened, source_mapping = open_fitz_from_descriptor(dict(source_descriptor or {}), "")
        sync_persistent_ocg_state_on_target(
            opened,
            configs=[dict(x) for x in list(configs or [])],
            target_states={int(k): bool(v) for k, v in dict(target_states or {}).items()},
            doc_label=doc_label,
        )
        payload = opened.tobytes(garbage=0, deflate=False)
        if not payload:
            raise RuntimeError("secure memory snapshot serialization returned no data")
        if len(payload) > int(SECURE_SHARED_DOCUMENT_MAX_BYTES):
            raise RuntimeError(
                f"secure memory snapshot exceeds configured limit: {len(payload)} > {int(SECURE_SHARED_DOCUMENT_MAX_BYTES)}"
            )
        return NamedDocumentMapping.from_bytes(
            payload,
            identity_seed=str(identity_seed or doc_label or "secure-snapshot"),
            generation=int(generation),
        )
    finally:
        try:
            if opened is not None:
                opened.close()
        except Exception:
            pass
        try:
            if source_mapping is not None:
                source_mapping.close()
        except Exception:
            pass
