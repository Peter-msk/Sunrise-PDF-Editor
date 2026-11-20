from __future__ import annotations

from .base import BackendDecision, NativeBackendKind, request_is_secure
from ..config_env import (
    ONMAP_NATIVE_BACKEND_MODE,
    ONMAP_NATIVE_INPROCESS_ENABLED,
    ONMAP_NATIVE_OUTPROCESS_ENABLED,
    SECURE_PREFER_INPROCESS_BACKEND,
    env_enabled_not_false,
    env_lower,
)


def normalize_backend_mode(value: str | None) -> str:
    value = str(value or "auto").strip().lower().replace("-", "_")
    aliases = {
        "internal": "inprocess",
        "inside": "inprocess",
        "dll": "inprocess",
        "external": "outprocess",
        "host": "outprocess",
        "exe": "outprocess",
        "dual": "auto",
    }
    value = aliases.get(value, value)
    return value if value in {"auto", "inprocess", "outprocess"} else "auto"


def _runtime_mode(configured_mode: str | None) -> str:
    if configured_mode is not None:
        return normalize_backend_mode(configured_mode)
    return normalize_backend_mode(env_lower("SPE_ONMAP_NATIVE_BACKEND", ONMAP_NATIVE_BACKEND_MODE or "auto"))


def _runtime_flags() -> tuple[bool, bool, bool]:
    return (
        env_enabled_not_false("SPE_ONMAP_NATIVE_INPROCESS", "1" if ONMAP_NATIVE_INPROCESS_ENABLED else "0"),
        env_enabled_not_false("SPE_ONMAP_NATIVE_OUTPROCESS", "1" if ONMAP_NATIVE_OUTPROCESS_ENABLED else "0"),
        env_enabled_not_false(
            "SPE_SECURE_PREFER_INPROCESS",
            "1" if SECURE_PREFER_INPROCESS_BACKEND else "0",
        ),
    )


def choose_native_backend(request: dict | None, configured_mode: str | None = None) -> BackendDecision:
    request = dict(request or {})
    secure = request_is_secure(request)
    requested = normalize_backend_mode(request.get("native_backend") or _runtime_mode(configured_mode))
    inproc, outproc, secure_prefer_inproc = _runtime_flags()

    if requested == "inprocess":
        if inproc:
            return BackendDecision(
                NativeBackendKind.IN_PROCESS,
                NativeBackendKind.OUT_OF_PROCESS if outproc else None,
                "user_or_environment_forced_inprocess",
                secure,
            )
        if outproc:
            return BackendDecision(
                NativeBackendKind.OUT_OF_PROCESS,
                None,
                "forced_inprocess_disabled_using_available_outprocess",
                secure,
            )
    if requested == "outprocess":
        if outproc:
            return BackendDecision(
                NativeBackendKind.OUT_OF_PROCESS,
                NativeBackendKind.IN_PROCESS if inproc else None,
                "user_or_environment_forced_outprocess",
                secure,
            )
        if inproc:
            return BackendDecision(
                NativeBackendKind.IN_PROCESS,
                None,
                "forced_outprocess_disabled_using_available_inprocess",
                secure,
            )

    if secure and secure_prefer_inproc and inproc:
        return BackendDecision(
            NativeBackendKind.IN_PROCESS,
            NativeBackendKind.OUT_OF_PROCESS if outproc else None,
            "secure_document_prefers_single_process",
            True,
        )
    if outproc:
        return BackendDecision(
            NativeBackendKind.OUT_OF_PROCESS,
            NativeBackendKind.IN_PROCESS if inproc else None,
            "normal_document_preserves_isolated_host_fast_path",
            secure,
        )
    if inproc:
        return BackendDecision(
            NativeBackendKind.IN_PROCESS,
            None,
            "outprocess_disabled_or_unavailable_by_policy",
            secure,
        )
    # Keep a deterministic first choice so the manager can emit a useful failure.
    return BackendDecision(
        NativeBackendKind.OUT_OF_PROCESS,
        None,
        "all_native_backends_disabled",
        secure,
    )
