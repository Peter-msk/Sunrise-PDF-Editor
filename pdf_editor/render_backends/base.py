from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NativeBackendKind(str, Enum):
    IN_PROCESS = "inprocess"
    OUT_OF_PROCESS = "outprocess"


@dataclass(frozen=True)
class BackendDecision:
    primary: NativeBackendKind
    secondary: NativeBackendKind | None
    reason: str
    secure_document: bool


@dataclass
class BackendHealth:
    kind: NativeBackendKind
    available: bool = False
    active: bool = False
    failures: int = 0
    last_error: str = ""
    last_success_monotonic: float = 0.0
    capabilities: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "available": bool(self.available),
            "active": bool(self.active),
            "failures": int(self.failures),
            "last_error": str(self.last_error),
            "last_success_monotonic": float(self.last_success_monotonic),
            "capabilities": dict(self.capabilities),
        }


def request_is_secure(request: dict[str, Any] | None) -> bool:
    request = dict(request or {})
    transport = str(request.get("document_transport", "") or "").strip().lower()
    return bool(
        request.get("secure_direct_read")
        or request.get("secure_storage")
        or transport == "shared_memory_readonly"
    )
