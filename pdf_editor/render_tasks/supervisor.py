from __future__ import annotations

"""Qt-free render task arbitration for Sunrise PDF Editor.

This supervisor owns interactive viewport renders, automatic layer commits,
Atlas preparation and speculative prefetch lifecycle into one per-document
supervisor.  The supervisor is deliberately independent from PySide6 and
PyMuPDF so its cancellation/latest-wins rules can be tested without a GUI.

It does *not* perform rendering.  Callers still own their worker/process/QThread
objects, but every request must first obtain a ticket and every result must be
accepted only while that ticket remains current.
"""

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
import threading
import time
from typing import Any, Iterable


class RenderTaskKind(str, Enum):
    CURRENT_VIEWPORT = "current_viewport"
    PREFETCH = "prefetch"
    LAYER_COMMIT = "layer_commit"
    ATLAS_BUILD = "atlas_build"
    SNAPSHOT_WRITE = "snapshot_write"


@dataclass(frozen=True)
class RenderTaskTicket:
    kind: str
    request_id: str
    generation: int
    priority: int
    key: str = ""
    started_at: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskStartDecision:
    allowed: bool
    ticket: RenderTaskTicket | None = None
    cancelled: tuple[RenderTaskTicket, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class RetryDecision:
    current: bool
    attempt: int
    terminal: bool
    delay_ms: int
    reason: str = ""


_KIND_PREFIX = {
    RenderTaskKind.CURRENT_VIEWPORT.value: "viewport",
    RenderTaskKind.PREFETCH.value: "prefetch",
    RenderTaskKind.LAYER_COMMIT.value: "layer",
    RenderTaskKind.ATLAS_BUILD.value: "atlas",
    RenderTaskKind.SNAPSHOT_WRITE.value: "snapshot",
}


class RenderTaskSupervisor:
    """Per-document latest-wins task owner.

    Rules:
    - current viewport work is always allowed and supersedes older current and
      speculative prefetch tickets;
    - layer commits supersede visible/prefetch render requests, while a second
      layer commit waits for the current transaction to finish;
    - prefetch and Atlas work may start only when interactive work is idle;
    - stale worker results never mutate current task state;
    - retry streak and backoff are owned here instead of being spread across UI
      modules.
    """

    def __init__(self, doc_token: str = "") -> None:
        self.doc_token = str(doc_token or "doc")
        self._lock = threading.RLock()
        self._active: dict[str, RenderTaskTicket] = {}
        self._generation: dict[str, int] = {}
        self._failure_streak: dict[str, int] = {}
        self._history: deque[dict[str, Any]] = deque(maxlen=96)

    @staticmethod
    def _kind_value(kind: str | RenderTaskKind) -> str:
        return kind.value if isinstance(kind, RenderTaskKind) else str(kind)

    def _record(self, event: str, **payload: Any) -> None:
        self._history.append({"event": str(event), "at": time.monotonic(), **payload})

    def active_ticket(self, kind: str | RenderTaskKind) -> RenderTaskTicket | None:
        with self._lock:
            return self._active.get(self._kind_value(kind))

    def is_current(self, kind: str | RenderTaskKind, request_id: str) -> bool:
        with self._lock:
            ticket = self._active.get(self._kind_value(kind))
            return bool(ticket is not None and str(ticket.request_id) == str(request_id))


    def can_start(self, kind: str | RenderTaskKind) -> tuple[bool, str]:
        value = self._kind_value(kind)
        with self._lock:
            active = set(self._active)
            if value == RenderTaskKind.CURRENT_VIEWPORT.value:
                return True, "interactive_latest_wins"
            if value == RenderTaskKind.LAYER_COMMIT.value:
                if RenderTaskKind.LAYER_COMMIT.value in active:
                    return False, "layer_commit_in_progress"
                return True, "layer_transaction_priority"
            if value == RenderTaskKind.PREFETCH.value:
                blockers = {
                    RenderTaskKind.CURRENT_VIEWPORT.value,
                    RenderTaskKind.PREFETCH.value,
                    RenderTaskKind.LAYER_COMMIT.value,
                    RenderTaskKind.ATLAS_BUILD.value,
                    RenderTaskKind.SNAPSHOT_WRITE.value,
                }
                hit = sorted(active & blockers)
                return (False, f"busy:{','.join(hit)}") if hit else (True, "idle_prefetch")
            if value == RenderTaskKind.ATLAS_BUILD.value:
                blockers = {
                    RenderTaskKind.CURRENT_VIEWPORT.value,
                    RenderTaskKind.PREFETCH.value,
                    RenderTaskKind.LAYER_COMMIT.value,
                    RenderTaskKind.ATLAS_BUILD.value,
                    RenderTaskKind.SNAPSHOT_WRITE.value,
                }
                hit = sorted(active & blockers)
                return (False, f"busy:{','.join(hit)}") if hit else (True, "idle_atlas")
            if value == RenderTaskKind.SNAPSHOT_WRITE.value:
                blockers = {
                    RenderTaskKind.LAYER_COMMIT.value,
                    RenderTaskKind.SNAPSHOT_WRITE.value,
                }
                hit = sorted(active & blockers)
                return (False, f"busy:{','.join(hit)}") if hit else (True, "snapshot_allowed")
            return False, "unknown_render_task_kind"

    def begin(
        self,
        kind: str | RenderTaskKind,
        *,
        priority: int = 0,
        key: str = "",
        metadata: dict[str, Any] | None = None,
        request_prefix: str = "",
    ) -> TaskStartDecision:
        value = self._kind_value(kind)
        with self._lock:
            allowed, reason = self.can_start(value)
            if not allowed:
                self._record("blocked", kind=value, reason=reason)
                return TaskStartDecision(False, reason=reason)

            cancelled: list[RenderTaskTicket] = []
            if value == RenderTaskKind.CURRENT_VIEWPORT.value:
                for old_kind in (RenderTaskKind.CURRENT_VIEWPORT.value, RenderTaskKind.PREFETCH.value):
                    old = self._active.pop(old_kind, None)
                    if old is not None:
                        cancelled.append(old)
            elif value == RenderTaskKind.LAYER_COMMIT.value:
                for old_kind in (RenderTaskKind.CURRENT_VIEWPORT.value, RenderTaskKind.PREFETCH.value):
                    old = self._active.pop(old_kind, None)
                    if old is not None:
                        cancelled.append(old)

            generation = int(self._generation.get(value, 0)) + 1
            self._generation[value] = generation
            prefix = str(request_prefix or _KIND_PREFIX.get(value, value or "task"))
            request_id = f"{prefix}-{self.doc_token}-{generation}-{time.monotonic_ns()}"
            ticket = RenderTaskTicket(
                kind=value,
                request_id=request_id,
                generation=generation,
                priority=int(priority),
                key=str(key or ""),
                started_at=time.monotonic(),
                metadata=dict(metadata or {}),
            )
            self._active[value] = ticket
            for old in cancelled:
                self._record("cancelled", kind=old.kind, request_id=old.request_id, reason=f"superseded_by:{value}")
            self._record("started", kind=value, request_id=request_id, generation=generation, priority=int(priority), key=str(key or ""))
            return TaskStartDecision(True, ticket=ticket, cancelled=tuple(cancelled), reason=reason)

    def cancel(self, kind: str | RenderTaskKind, request_id: str = "", *, reason: str = "cancelled") -> RenderTaskTicket | None:
        value = self._kind_value(kind)
        with self._lock:
            current = self._active.get(value)
            if current is None:
                return None
            if request_id and str(current.request_id) != str(request_id):
                return None
            self._active.pop(value, None)
            self._record("cancelled", kind=value, request_id=current.request_id, reason=str(reason))
            return current

    def cancel_many(self, kinds: Iterable[str | RenderTaskKind], *, reason: str = "cancelled") -> tuple[RenderTaskTicket, ...]:
        cancelled: list[RenderTaskTicket] = []
        with self._lock:
            for kind in kinds:
                value = self._kind_value(kind)
                current = self._active.pop(value, None)
                if current is not None:
                    cancelled.append(current)
                    self._record("cancelled", kind=value, request_id=current.request_id, reason=str(reason))
        return tuple(cancelled)

    def complete(self, kind: str | RenderTaskKind, request_id: str, *, success: bool = True, reason: str = "") -> bool:
        value = self._kind_value(kind)
        with self._lock:
            current = self._active.get(value)
            if current is None or str(current.request_id) != str(request_id):
                self._record("completion_stale", kind=value, request_id=str(request_id), success=bool(success))
                return False
            self._active.pop(value, None)
            if success:
                self._failure_streak[value] = 0
            self._record("completed", kind=value, request_id=str(request_id), success=bool(success), reason=str(reason))
            return True

    def note_failure(
        self,
        kind: str | RenderTaskKind,
        request_id: str,
        *,
        terminal_after: int = 3,
        base_delay_ms: int = 500,
        max_delay_ms: int = 4000,
        reason: str = "",
    ) -> RetryDecision:
        value = self._kind_value(kind)
        with self._lock:
            current = self._active.get(value)
            if not request_id or current is None or str(current.request_id) != str(request_id):
                self._record("failure_stale", kind=value, request_id=str(request_id), reason=str(reason))
                return RetryDecision(False, int(self._failure_streak.get(value, 0)), False, 0, "stale")
            if current is not None:
                self._active.pop(value, None)
            attempt = int(self._failure_streak.get(value, 0)) + 1
            self._failure_streak[value] = attempt
            terminal = attempt >= max(1, int(terminal_after))
            exponent = max(0, attempt - 1)
            delay = min(max(0, int(max_delay_ms)), max(0, int(base_delay_ms)) * (2 ** exponent))
            self._record("failed", kind=value, request_id=str(request_id), attempt=attempt, terminal=terminal, delay_ms=delay, reason=str(reason))
            return RetryDecision(True, attempt, terminal, delay, str(reason))


    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "doc_token": self.doc_token,
                "active": {
                    kind: {
                        "request_id": ticket.request_id,
                        "generation": ticket.generation,
                        "priority": ticket.priority,
                        "key": ticket.key,
                        "age_ms": int(max(0.0, time.monotonic() - ticket.started_at) * 1000.0),
                    }
                    for kind, ticket in self._active.items()
                },
                "generation": dict(self._generation),
                "failure_streak": dict(self._failure_streak),
                "history": list(self._history),
            }


def get_render_task_supervisor(doc: Any) -> RenderTaskSupervisor:
    supervisor = getattr(doc, "render_task_supervisor", None)
    if isinstance(supervisor, RenderTaskSupervisor):
        return supervisor
    supervisor = RenderTaskSupervisor(doc_token=str(id(doc)))
    try:
        setattr(doc, "render_task_supervisor", supervisor)
    except Exception:
        pass
    return supervisor


__all__ = [
    "RenderTaskKind",
    "RenderTaskTicket",
    "TaskStartDecision",
    "RetryDecision",
    "RenderTaskSupervisor",
    "get_render_task_supervisor",
]
