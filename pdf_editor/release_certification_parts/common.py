from __future__ import annotations

import os
import time
from typing import Any

from PySide6.QtWidgets import QApplication

def _process_rss_bytes() -> int:
    """Best-effort resident-memory measurement without third-party packages."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        import resource
        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return value * (1024 if value < 10**9 else 1)
    except Exception:
        return 0

def _wait_until(app: QApplication, predicate, timeout_sec: float = 6.0) -> bool:
    deadline = time.monotonic() + max(0.1, float(timeout_sec))
    while time.monotonic() < deadline:
        app.processEvents()
        try:
            if bool(predicate()):
                return True
        except Exception:
            pass
        time.sleep(0.02)
    app.processEvents()
    try:
        return bool(predicate())
    except Exception:
        return False

def _action_snapshot(window: Any) -> dict[str, Any]:
    actions = list(getattr(window, "_all_actions", []) or [])
    names = [str(action.text() or "").strip() for action in actions]
    return {
        "count": len(actions),
        "nonempty_names": sum(1 for name in names if name),
        "required": {
            key: bool(getattr(window, key, None) is not None)
            for key in (
                "open_action",
                "save_as_action",
                "prev_page_action",
                "next_page_action",
                "zoom_in_action",
                "zoom_out_action",
                "fit_page_action",
                "fit_width_action",
            )
        },
    }
