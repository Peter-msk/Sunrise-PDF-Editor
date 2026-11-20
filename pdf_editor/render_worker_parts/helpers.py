from __future__ import annotations

import multiprocessing as mp
from pathlib import Path
from typing import Any


def _rw_trace(result_q: mp.Queue, event: str, **payload: Any) -> None:
    try:
        result_q.put({"type": "trace", "event": str(event), "payload": dict(payload)})
    except Exception:
        pass


def _rw_file_signature(path: str) -> str:
    try:
        p = Path(path)
        st = p.stat()
        return f"{p.resolve()}|{int(st.st_size)}|{int(st.st_mtime_ns)}"
    except Exception:
        return str(path)

__all__ = ["_rw_trace", "_rw_file_signature"]
