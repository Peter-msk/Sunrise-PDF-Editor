from __future__ import annotations

from dataclasses import dataclass
import re

_ALLOWED_OPERATION = {"allow", "maintenance", "block"}
_ALLOWED_UPDATE = {"allow", "block", "required"}
_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$", re.IGNORECASE)


class ControlError(RuntimeError):
    """Raised when a Sunrise Control document cannot be trusted or normalized."""


@dataclass(frozen=True)
class ControlDecision:
    source: str
    operation: str = "allow"
    update: str = "allow"
    minimum_version: str = ""
    update_required_now: bool = False
    message: str = ""
    control_revision: int = 0


def normalize_operation(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized not in _ALLOWED_OPERATION:
        raise ControlError(f"unsupported operation policy: {normalized!r}")
    return normalized


def normalize_update(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized not in _ALLOWED_UPDATE:
        raise ControlError(f"unsupported update policy: {normalized!r}")
    return normalized


def version_tuple(value: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.fullmatch(str(value or "").strip())
    if match is None:
        raise ControlError(f"invalid semantic version: {value!r}")
    return tuple(int(part) for part in match.groups())


def requires_update(current_version: str, minimum_version: str) -> bool:
    minimum = str(minimum_version or "").strip()
    if not minimum:
        return False
    return version_tuple(current_version) < version_tuple(minimum)
