from __future__ import annotations

import atexit
import json
import logging
import os
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any


# Interactive On-Map paths can emit hundreds of diagnostic events per second.
# Never perform file open/write/close or logging-handler I/O on the Qt GUI
# thread.  A bounded daemon queue keeps diagnostics useful without allowing a
# slow disk, antivirus scanner, or redirected profile directory to freeze zoom,
# panning, or layer toggles.
_TRACE_QUEUE_MAX = max(256, int(os.environ.get("SPE_DIAG_QUEUE_MAX", "4096") or 4096))
_TRACE_BATCH_MAX = max(8, int(os.environ.get("SPE_DIAG_BATCH_MAX", "128") or 128))
_TRACE_FLUSH_INTERVAL = max(0.03, float(os.environ.get("SPE_DIAG_FLUSH_SECONDS", "0.20") or 0.20))
_TRACE_MIRROR_MAIN_LOG = str(os.environ.get("SPE_DIAG_MIRROR_ERROR_LOG", "0") or "0").strip().lower() in {
    "1", "true", "yes", "on",
}

# Opt-in monotonic samples allow accurate cross-thread request latency without
# depending on clock adjustment or asynchronous file-write scheduling.
_ONMAP_PERF_TRACE_ENABLED = str(os.environ.get("SPE_ONMAP_PERF_TRACE", "0") or "0").strip().lower() in {
    "1", "true", "yes", "on",
}
_TRACE_QUEUE: queue.Queue[tuple[str, str, dict[str, Any], datetime] | None] = queue.Queue(maxsize=_TRACE_QUEUE_MAX)
_TRACE_START_LOCK = threading.Lock()
_TRACE_RATE_LOCK = threading.Lock()
_TRACE_THREAD: threading.Thread | None = None
_TRACE_STOPPING = False
_TRACE_DROPPED = 0
_TRACE_LAST_EMIT: dict[tuple[str, str], float] = {}

# High-frequency progress events are sampled.  Start/finish/failure/exception
# events are never included here and therefore remain lossless unless the queue
# itself is saturated.
_NOISY_EVENT_MIN_INTERVAL: dict[str, float] = {
    "continuous_zoom_frame": 0.25,
    "viewport_tile_reuse": 0.50,
    "viewport_scroll_reuse_skip": 0.50,
    "viewport_scroll_ignored_during_smooth_zoom": 0.50,
    "viewport_fitpage_pan_reuse": 0.50,
    "viewport_fitpage_pan_delayed": 0.35,
    "viewport_scroll_delayed_worker_inflight": 0.35,
    "viewport_scroll_render_scheduled": 0.35,
    "onmap_resize_render_deferred": 0.50,
    "standard_smooth_zoom_placeholder": 0.25,
}


def append_text_log(path: str | Path, text: str) -> None:
    """Synchronous append reserved for rare crash/fatal paths."""
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8", errors="replace") as f:
            f.write(str(text))
            if not str(text).endswith("\n"):
                f.write("\n")
    except Exception:
        pass


def safe_diag_payload(payload: dict[str, Any]) -> dict[str, Any]:
    safe_payload: dict[str, Any] = {}
    for key, value in dict(payload or {}).items():
        try:
            if isinstance(value, (str, int, float, bool)) or value is None:
                safe_payload[str(key)] = value
            else:
                safe_payload[str(key)] = repr(value)
        except Exception:
            safe_payload[str(key)] = "<unrepr>"
    return safe_payload


def _is_critical_event(event: str) -> bool:
    value = str(event or "").lower()
    return any(token in value for token in ("failed", "failure", "exception", "error", "crash", "fatal", "timeout"))


def _rate_limited(path: str, event: str, payload: dict[str, Any]) -> bool:
    interval = _NOISY_EVENT_MIN_INTERVAL.get(str(event))
    if interval is None:
        return False
    doc_key = str(payload.get("doc", "") or "")
    key = (f"{path}|{doc_key}", str(event))
    now = time.monotonic()
    with _TRACE_RATE_LOCK:
        last = float(_TRACE_LAST_EMIT.get(key, 0.0) or 0.0)
        if now - last < interval:
            return True
        _TRACE_LAST_EMIT[key] = now
        # Bound the sampler map for long multi-document sessions.
        if len(_TRACE_LAST_EMIT) > 2048:
            cutoff = now - 120.0
            stale = [item for item, stamp in _TRACE_LAST_EMIT.items() if stamp < cutoff]
            for item in stale[:1024]:
                _TRACE_LAST_EMIT.pop(item, None)
    return False


def _format_line(event: str, payload: dict[str, Any], emitted_at: datetime | None = None) -> tuple[str, dict[str, Any]]:
    safe_payload = safe_diag_payload(payload)
    line = (emitted_at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    line += " " + str(event)
    if safe_payload:
        line += " " + json.dumps(safe_payload, ensure_ascii=False, sort_keys=True)
    return line, safe_payload


def _write_batch(batch: list[tuple[str, str, dict[str, Any], datetime]]) -> None:
    global _TRACE_DROPPED
    grouped: dict[str, list[str]] = {}
    mirrors: list[tuple[str, dict[str, Any]]] = []
    dropped = 0
    with _TRACE_RATE_LOCK:
        if _TRACE_DROPPED:
            dropped = int(_TRACE_DROPPED)
            _TRACE_DROPPED = 0
    for path, event, payload, emitted_at in batch:
        line, safe_payload = _format_line(event, payload, emitted_at)
        grouped.setdefault(path, []).append(line)
        if _TRACE_MIRROR_MAIN_LOG and _is_critical_event(event):
            mirrors.append((event, safe_payload))
    if dropped and grouped:
        first_path = next(iter(grouped))
        grouped[first_path].append(
            datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            + f" diagnostics_queue_dropped {{\"count\": {dropped}}}"
        )
    for path, lines in grouped.items():
        try:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8", errors="replace") as handle:
                handle.write("\n".join(lines))
                handle.write("\n")
        except Exception:
            pass
    for event, safe_payload in mirrors:
        try:
            logging.info("DIAG %s %s", event, safe_payload)
        except Exception:
            pass


def _trace_worker() -> None:
    while True:
        try:
            first = _TRACE_QUEUE.get(timeout=_TRACE_FLUSH_INTERVAL)
        except queue.Empty:
            if _TRACE_STOPPING:
                return
            continue
        if first is None:
            _TRACE_QUEUE.task_done()
            return
        batch = [first]
        deadline = time.monotonic() + _TRACE_FLUSH_INTERVAL
        while len(batch) < _TRACE_BATCH_MAX and time.monotonic() < deadline:
            try:
                item = _TRACE_QUEUE.get_nowait()
            except queue.Empty:
                break
            if item is None:
                _TRACE_QUEUE.task_done()
                _write_batch(batch)
                for _ in batch:
                    _TRACE_QUEUE.task_done()
                return
            batch.append(item)
        _write_batch(batch)
        for _ in batch:
            _TRACE_QUEUE.task_done()


def _ensure_trace_worker() -> bool:
    global _TRACE_THREAD
    if _TRACE_STOPPING:
        return False
    thread = _TRACE_THREAD
    if thread is not None and thread.is_alive():
        return True
    with _TRACE_START_LOCK:
        thread = _TRACE_THREAD
        if thread is not None and thread.is_alive():
            return True
        try:
            thread = threading.Thread(target=_trace_worker, name="SunriseDiagWriter", daemon=True)
            thread.start()
            _TRACE_THREAD = thread
            return True
        except Exception:
            _TRACE_THREAD = None
            return False


def diag_event_to_path(path: str | Path, event: str, payload: dict[str, Any] | None = None) -> None:
    """Queue one diagnostic event without blocking the caller's UI thread."""
    global _TRACE_DROPPED
    try:
        path_text = str(path)
        event_text = str(event)
        payload_copy = dict(payload or {})
        if _rate_limited(path_text, event_text, payload_copy):
            return
        # Record at producer time; the daemon writer may flush much later.
        emitted_at = datetime.now()
        if _ONMAP_PERF_TRACE_ENABLED:
            payload_copy["trace_mono_ns"] = time.monotonic_ns()
        item = (path_text, event_text, payload_copy, emitted_at)
        if not _ensure_trace_worker():
            # Diagnostics must never break or stall the application.  Only a rare
            # critical event receives a best-effort synchronous fallback.
            if _is_critical_event(event_text):
                line, _ = _format_line(event_text, payload_copy, emitted_at)
                append_text_log(path_text, line)
            return
        try:
            _TRACE_QUEUE.put_nowait(item)
        except queue.Full:
            if _is_critical_event(event_text):
                try:
                    _TRACE_QUEUE.put(item, timeout=0.01)
                    return
                except queue.Full:
                    line, _ = _format_line(event_text, payload_copy, emitted_at)
                    append_text_log(path_text, line)
                    return
            with _TRACE_RATE_LOCK:
                _TRACE_DROPPED += 1
    except Exception:
        pass


def flush_diagnostics(timeout: float = 1.0) -> bool:
    """Best-effort flush used by tests and orderly application shutdown."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    while time.monotonic() < deadline:
        if int(getattr(_TRACE_QUEUE, "unfinished_tasks", 0) or 0) <= 0:
            return True
        time.sleep(0.01)
    return int(getattr(_TRACE_QUEUE, "unfinished_tasks", 0) or 0) <= 0


def shutdown_diagnostics(timeout: float = 1.0) -> None:
    global _TRACE_STOPPING
    if _TRACE_STOPPING:
        return
    _TRACE_STOPPING = True
    flush_diagnostics(timeout=max(0.0, float(timeout) * 0.7))
    thread = _TRACE_THREAD
    if thread is None or not thread.is_alive():
        return
    try:
        _TRACE_QUEUE.put_nowait(None)
    except queue.Full:
        return
    thread.join(timeout=max(0.0, float(timeout) * 0.3))


atexit.register(shutdown_diagnostics)
