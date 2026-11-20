from __future__ import annotations

import mmap
import os
from pathlib import Path
from typing import Any, Callable

from .common import diag_event
from .config_env import (
    ONMAP_SHARED_MEMORY_MAX_TILE_BYTES,
    ONMAP_SHARED_MEMORY_FALLBACK_TO_FILE_ENABLED,
)

TraceFn = Callable[[str, dict], None]


def _safe_diag(event: str, **payload: Any) -> None:
    try:
        diag_event(str(event), **dict(payload))
    except Exception:
        pass


def release_native_file_payload(msg: dict) -> None:
    """Release Native Host file-backed RGB payloads.

    Used when a stale native result is dropped before the normal GUI consumer
    reads the payload.  shared_memory is intentionally not handled here because
    it requires a Native Host release_transport handshake.
    """
    try:
        if str((msg or {}).get("transport", "")) in {"file_rgb", "mmap_file_rgb"}:
            fp = str((msg or {}).get("file_path", "") or "")
            if fp:
                Path(fp).unlink(missing_ok=True)
    except Exception:
        pass


def release_worker_payload(result: dict, *, worker: Any | None = None, reason: str = "client_release") -> None:
    """Release any non-queue worker tile payload.

    This covers three ownership models:
    - file_rgb / mmap_file_rgb: GUI owns temp file cleanup.
    - pdfium_native shared_memory: Native Host owns handle; GUI asks it to release.
    - Python fallback shared_memory: GUI owns SharedMemory unlink.
    """
    result = dict(result or {})
    transport = str(result.get("transport", ""))
    if transport in {"file_rgb", "mmap_file_rgb"}:
        path = str(result.get("file_path", "") or "")
        if path:
            try:
                Path(path).unlink(missing_ok=True)
                _safe_diag("worker_transport_file_released", transport=transport, file_path=path, reason=str(reason))
            except Exception as exc:
                _safe_diag("worker_transport_file_release_failed", transport=transport, file_path=path, error=str(exc), reason=str(reason))
        return
    if transport != "shared_memory":
        return
    if str(result.get("backend", "")) == "pdfium_native":
        transport_id = str(result.get("transport_id", "") or "")
        if transport_id and worker is not None and hasattr(worker, "release_transport"):
            try:
                worker.release_transport(dict(result or {}))
                _safe_diag("worker_native_transport_release_requested", transport_id=transport_id, shm_name=str(result.get("shm_name", "") or ""), reason=str(reason))
            except Exception as exc:
                _safe_diag("worker_native_transport_release_failed", transport_id=transport_id, error=str(exc), reason=str(reason))
        return
    name = str(result.get("shm_name", "") or "")
    if not name:
        return
    try:
        from multiprocessing.shared_memory import SharedMemory
        shm = SharedMemory(name=name)
        try:
            shm.close()
        finally:
            try:
                shm.unlink()
            except FileNotFoundError:
                pass
        _safe_diag("worker_shared_memory_released", shm_name=name, reason=str(reason))
    except Exception as exc:
        _safe_diag("worker_shared_memory_release_failed", shm_name=name, error=str(exc), reason=str(reason))


def worker_result_samples(result: dict, *, worker: Any | None = None) -> bytes:
    """Return RGB bytes from a worker/native tile result and release transport.

    The returned value is always a bytes copy suitable for QImage(...).copy().
    """
    result = dict(result or {})
    transport = str(result.get("transport", ""))
    if transport in {"file_rgb", "mmap_file_rgb"}:
        path = str(result.get("file_path", "") or "")
        nbytes = int(result.get("sample_nbytes", 0) or 0)
        if not path:
            raise ValueError("invalid native file tile payload")
        if transport == "mmap_file_rgb" and nbytes > 0:
            with Path(path).open("rb") as f:
                with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                    data = bytes(mm[:nbytes])
        else:
            data = Path(path).read_bytes()
        try:
            Path(path).unlink(missing_ok=True)
        except Exception:
            pass
        if nbytes and len(data) != nbytes:
            _safe_diag("worker_transport_size_mismatch", transport=transport, file_path=path, expected=int(nbytes), actual=int(len(data)))
        _safe_diag("worker_transport_consumed", transport=transport, file_path=path, nbytes=int(len(data)))
        return data
    if transport == "shared_memory":
        name = str(result.get("shm_name", "") or "")
        nbytes = int(result.get("shm_size", result.get("sample_nbytes", 0)) or 0)
        if not name or nbytes <= 0:
            raise ValueError("invalid shared memory tile payload")
        if nbytes > int(ONMAP_SHARED_MEMORY_MAX_TILE_BYTES):
            _safe_diag("worker_shared_memory_payload_too_large", shm_name=name, nbytes=int(nbytes), max_bytes=int(ONMAP_SHARED_MEMORY_MAX_TILE_BYTES), fallback=bool(ONMAP_SHARED_MEMORY_FALLBACK_TO_FILE_ENABLED))
            release_worker_payload(result, worker=worker, reason="payload_too_large")
            raise RuntimeError("shared memory tile payload exceeds configured safety limit")
        if str(result.get("backend", "")) == "pdfium_native":
            if os.name != "nt":
                raise RuntimeError("native shared_memory transport is only enabled on Windows")
            try:
                with mmap.mmap(-1, int(nbytes), tagname=name, access=mmap.ACCESS_READ) as mm:  # type: ignore[call-arg]
                    data = bytes(mm[:nbytes])
                _safe_diag("worker_native_shared_memory_consumed", transport_id=str(result.get("transport_id", "") or ""), shm_name=name, nbytes=int(nbytes))
                return data
            finally:
                release_worker_payload(result, worker=worker, reason="gui_consumed")
        from multiprocessing.shared_memory import SharedMemory
        shm = SharedMemory(name=name)
        try:
            data = bytes(shm.buf[:nbytes])
        finally:
            try:
                shm.close()
            finally:
                try:
                    shm.unlink()
                except FileNotFoundError:
                    pass
        _safe_diag("worker_shared_memory_consumed", shm_name=name, nbytes=int(nbytes))
        return data
    return bytes(result.get("samples") or b"")
