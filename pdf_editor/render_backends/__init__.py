from __future__ import annotations

from .base import BackendDecision, BackendHealth, NativeBackendKind, request_is_secure
from .policy import choose_native_backend, normalize_backend_mode

__all__ = [
    "BackendDecision",
    "BackendHealth",
    "NativeBackendKind",
    "DualNativeRenderBackendManager",
    "choose_native_backend",
    "normalize_backend_mode",
    "request_is_secure",
]


def __getattr__(name: str):
    # Keep policy and metadata modules importable in headless build audits where
    # PySide6 is intentionally not installed.  The QObject manager is imported
    # only by the actual GUI worker.
    if name == "DualNativeRenderBackendManager":
        from .manager import DualNativeRenderBackendManager

        return DualNativeRenderBackendManager
    raise AttributeError(name)
