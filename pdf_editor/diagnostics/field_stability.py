from __future__ import annotations

"""Privacy-minimal local field-stability session ledger.

No document names, paths, PDF content, user identity, network data, or telemetry are
recorded. The ledger exists only under the user's local Sunrise application-data
folder and is best-effort: a logging failure must never prevent the PDF editor from
starting or closing.
"""

import json
import os
import platform
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from sunrise_group_paths import ensure_product_data_dir
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_field_stability_dir() -> Path:
    root = ensure_product_data_dir() / "field_stability"
    root.mkdir(parents=True, exist_ok=True)
    return root


@dataclass(frozen=True)
class FieldSession:
    session_id: str
    pid: int
    started_monotonic: float
    root: Path
    active_marker: Path


def _append_event(root: Path, payload: dict[str, Any]) -> None:
    path = root / "session_log.jsonl"
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(line)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except Exception:
            pass


def _write_active(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        if os.name == "nt":
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except Exception:
        return False


def _recover_stale_markers(root: Path) -> None:
    for marker in root.glob("active_session_*.json"):
        try:
            previous = json.loads(marker.read_text(encoding="utf-8"))
            pid = int(previous.get("pid") or 0) if isinstance(previous, dict) else 0
            if _pid_alive(pid):
                continue
            if isinstance(previous, dict) and previous.get("session_id"):
                _append_event(root, {
                    "event": "previous_session_unclean",
                    "detected_at": _utc_now(),
                    "session_id": str(previous.get("session_id")),
                    "app_version": str(previous.get("app_version") or ""),
                    "started_at": str(previous.get("started_at") or ""),
                    "pid": pid,
                })
            marker.unlink(missing_ok=True)
        except Exception:
            try:
                _append_event(root, {"event": "previous_session_marker_unreadable", "detected_at": _utc_now()})
                marker.unlink(missing_ok=True)
            except Exception:
                pass


def start_field_session(*, app_version: str, enabled: bool = True, root: Path | None = None) -> FieldSession | None:
    if not enabled:
        return None
    try:
        base = (root or default_field_stability_dir()).resolve()
        base.mkdir(parents=True, exist_ok=True)
        _recover_stale_markers(base)
        session_id = uuid.uuid4().hex
        pid = os.getpid()
        started_monotonic = time.monotonic()
        event = {
            "event": "session_start",
            "session_id": session_id,
            "pid": pid,
            "app_version": str(app_version),
            "started_at": _utc_now(),
            "platform": "windows" if os.name == "nt" else platform.system().lower(),
        }
        _append_event(base, event)
        marker = base / f"active_session_{pid}_{session_id}.json"
        _write_active(marker, event)
        return FieldSession(
            session_id=session_id,
            pid=pid,
            started_monotonic=started_monotonic,
            root=base,
            active_marker=marker,
        )
    except Exception:
        return None


def finish_field_session(session: FieldSession | None, *, clean: bool = True) -> None:
    if session is None:
        return
    try:
        duration = max(0.0, time.monotonic() - float(session.started_monotonic))
        _append_event(session.root, {
            "event": "session_end" if clean else "session_abort",
            "session_id": session.session_id,
            "pid": session.pid,
            "ended_at": _utc_now(),
            "uptime_seconds": round(duration, 3),
            "clean": bool(clean),
        })
        session.active_marker.unlink(missing_ok=True)
    except Exception:
        # Field evidence must never block application shutdown.
        pass
