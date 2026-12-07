"""Bounded runtime coordination primitives for the Raspberry Pi supervisor.

The aquarium has one ecology owner, but several optional workers still need
to share a clock, backoff policy and error surface.  This module is deliberately
stdlib-only and contains no thread or process creation.  It is safe to use
from the supervisor, tests and future companion transports without becoming a
second persistence or simulation authority.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
import threading
import time
from typing import Any, Callable, Mapping

SCHEMA_VERSION = 1
MAX_TASKS = 64
MAX_ERRORS = 128
MAX_TEXT = 256
MAX_OWNER = 96
_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def _bounded_text(value: Any, label: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value or len(value) > limit:
        raise ValueError("runtime " + label)
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise ValueError("runtime " + label)
    return value


@dataclass
class _Task:
    name: str
    interval: float
    priority: int
    next_due: float
    failures: int = 0
    running: bool = False
    last_error: str | None = None
    last_run: float | None = None


class DueScheduler:
    """Deterministic, fair due-time scheduler.

    Scheduling is cooperative: callers claim a due task, run it outside this
    class, then call :meth:`success` or :meth:`failure`.  Equal-priority tasks
    rotate in registration order so a continuously due task cannot starve
    other workers.  Backoff is bounded and never blocks the caller.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic, *, max_tasks: int = MAX_TASKS):
        self.clock = clock
        self.max_tasks = max(1, min(int(max_tasks), MAX_TASKS))
        self._lock = threading.RLock()
        self._tasks: dict[str, _Task] = {}
        self._order: list[str] = []
        self._cursor = 0

    def register(self, name: str, interval: float, *, priority: int = 0, start_at: float | None = None) -> None:
        name = _bounded_text(name, "task name", 64)
        if not _finite(interval) or not 0.05 <= float(interval) <= 86400.0:
            raise ValueError("runtime task interval")
        if type(priority) is not int or not -32 <= priority <= 32:
            raise ValueError("runtime task priority")
        now = self.clock() if start_at is None else start_at
        if not _finite(now):
            raise ValueError("runtime task start")
        with self._lock:
            if name not in self._tasks and len(self._tasks) >= self.max_tasks:
                raise ValueError("runtime task capacity")
            old = self._tasks.get(name)
            self._tasks[name] = _Task(name, float(interval), priority, float(now),
                                       old.failures if old else 0,
                                       old.running if old else False,
                                       old.last_error if old else None,
                                       old.last_run if old else None)
            if old is None:
                self._order.append(name)

    def unregister(self, name: str) -> bool:
        with self._lock:
            if name not in self._tasks:
                return False
            del self._tasks[name]
            self._order = [item for item in self._order if item != name]
            self._cursor = min(self._cursor, len(self._order)) if self._order else 0
            return True

    def due(self, now: float | None = None, *, limit: int = 8) -> list[str]:
        now = self.clock() if now is None else now
        if not _finite(now) or type(limit) is not int or not 1 <= limit <= self.max_tasks:
            raise ValueError("runtime due request")
        with self._lock:
            ready = [task for task in self._tasks.values() if not task.running and task.next_due <= now]
            if not ready:
                return []
            # Stable priority and due order, with a rotating tie-breaker.
            positions = {name: (index - self._cursor) % max(1, len(self._order)) for index, name in enumerate(self._order)}
            ready.sort(key=lambda task: (task.priority, task.next_due, positions.get(task.name, 0)))
            selected = [task.name for task in ready[:limit]]
            for name in selected:
                self._tasks[name].running = True
            if self._order:
                self._cursor = (self._cursor + len(selected)) % len(self._order)
            return selected

    def claim(self, name: str, now: float | None = None) -> bool:
        """Claim one due task for callers that interleave independent work."""
        with self._lock:
            task = self._tasks.get(name)
            if task is None:
                raise KeyError(name)
            now = self.clock() if now is None else now
            if not _finite(now):
                raise ValueError("runtime due timestamp")
            if task.running or task.next_due > now:
                return False
            task.running = True
            return True

    def reserve(self, name: str, now: float | None = None) -> bool:
        """Reserve a periodic task when the caller does not need a completion callback."""
        with self._lock:
            task = self._tasks.get(name)
            if task is None:
                raise KeyError(name)
            now = self.clock() if now is None else now
            if not _finite(now):
                raise ValueError("runtime due timestamp")
            if task.running or task.next_due > now:
                return False
            task.running = False
            task.last_run = float(now)
            task.next_due = float(now) + task.interval
            return True

    def success(self, name: str, now: float | None = None) -> None:
        with self._lock:
            task = self._tasks.get(name)
            if task is None:
                raise KeyError(name)
            now = self.clock() if now is None else now
            if not _finite(now):
                raise ValueError("runtime task timestamp")
            task.running = False
            task.failures = 0
            task.last_error = None
            task.last_run = float(now)
            task.next_due = float(now) + task.interval

    def failure(self, name: str, code: str, now: float | None = None) -> float:
        code = _bounded_text(code, "error code", 96)
        with self._lock:
            task = self._tasks.get(name)
            if task is None:
                raise KeyError(name)
            now = self.clock() if now is None else now
            if not _finite(now):
                raise ValueError("runtime task timestamp")
            task.running = False
            task.failures = min(16, task.failures + 1)
            task.last_error = code
            task.last_run = float(now)
            delay = min(max(task.interval, 0.25) * (2 ** min(task.failures, 6)), 3600.0)
            task.next_due = float(now) + delay
            return delay

    def cancel(self, name: str) -> bool:
        with self._lock:
            task = self._tasks.get(name)
            if task is None:
                return False
            task.running = False
            return True

    def next_delay(self, now: float | None = None) -> float | None:
        with self._lock:
            now = self.clock() if now is None else now
            pending = [task.next_due for task in self._tasks.values() if not task.running]
            if not pending:
                return None
            return max(0.0, min(pending) - now)

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        with self._lock:
            now = self.clock() if now is None else now
            rows = []
            for name in self._order[: self.max_tasks]:
                task = self._tasks.get(name)
                if task is None:
                    continue
                rows.append({
                    "name": task.name, "interval": task.interval, "priority": task.priority,
                    "dueIn": round(task.next_due - now, 3), "running": task.running,
                    "failures": task.failures, "lastError": task.last_error, "lastRun": task.last_run,
                })
            return {"schemaVersion": SCHEMA_VERSION, "tasks": rows, "nextDelay": self.next_delay(now)}


class ErrorReporter:
    """Rate-independent bounded error aggregation for diagnostics."""

    def __init__(self, clock: Callable[[], float] = time.time, *, max_errors: int = MAX_ERRORS):
        self.clock = clock
        self.max_errors = max(1, min(int(max_errors), MAX_ERRORS))
        self._lock = threading.RLock()
        self._rows: dict[tuple[str, str], dict[str, Any]] = {}
        self._total = 0

    def record(self, scope: str, code: str, detail: Any = None, *, now: float | None = None) -> None:
        scope = _bounded_text(scope, "error scope", 64)
        code = _bounded_text(code, "error code", 96)
        now = self.clock() if now is None else now
        if not _finite(now):
            raise ValueError("runtime error timestamp")
        with self._lock:
            self._total = min(2**31 - 1, self._total + 1)
            key = (scope, code)
            row = self._rows.get(key)
            bounded = None if detail is None else str(detail).replace("\n", " ")[:MAX_TEXT]
            if row is None:
                if len(self._rows) >= self.max_errors:
                    oldest = min(self._rows, key=lambda candidate: self._rows[candidate]["lastAt"])
                    self._rows.pop(oldest, None)
                self._rows[key] = {"scope": scope, "code": code, "count": 1, "firstAt": float(now), "lastAt": float(now), "detail": bounded}
            else:
                row["count"] = min(2**31 - 1, int(row["count"]) + 1)
                row["lastAt"] = float(now)
                if bounded:
                    row["detail"] = bounded

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            rows = sorted(self._rows.values(), key=lambda row: (row["lastAt"], row["scope"], row["code"]))
            return {"schemaVersion": SCHEMA_VERSION, "errors": [dict(row) for row in rows[: self.max_errors]], "total": self._total}


class SingleFlight:
    """Small owner-neutral guard for one worker per logical job."""

    def __init__(self, max_keys: int = 32):
        self.max_keys = max(1, min(int(max_keys), 64))
        self._lock = threading.RLock()
        self._active: set[str] = set()

    def try_acquire(self, key: str) -> bool:
        key = _bounded_text(key, "flight key", 96)
        with self._lock:
            if key in self._active:
                return False
            if len(self._active) >= self.max_keys:
                return False
            self._active.add(key)
            return True

    def release(self, key: str) -> bool:
        key = _bounded_text(key, "flight key", 96)
        with self._lock:
            if key not in self._active:
                return False
            self._active.remove(key)
            return True

    def active(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._active))


class CommandEnvelope:
    """Validate the common command identity/revision envelope.

    Payload-specific validation remains with each service.  This layer only
    prevents ambiguous ownership, replay and unbounded identifiers.
    """

    @staticmethod
    def validate(command: Mapping[str, Any], *, required: bool = False, allowed: set[str] | None = None) -> dict[str, Any]:
        if not isinstance(command, Mapping):
            raise ValueError("runtime command envelope")
        value = dict(command)
        if allowed is not None and not set(value) <= set(allowed):
            raise ValueError("runtime command fields")
        required_fields = {"schemaVersion", "requestId", "op"} if required else set()
        if required_fields - set(value):
            raise ValueError("runtime command envelope fields")
        if "schemaVersion" in value and value["schemaVersion"] != SCHEMA_VERSION:
            raise ValueError("runtime command schema")
        if "requestId" in value:
            request_id = value["requestId"]
            if not isinstance(request_id, str) or not _ID_RE.fullmatch(request_id):
                raise ValueError("runtime command request id")
        if "op" in value:
            op = value["op"]
            if not isinstance(op, str) or not _ID_RE.fullmatch(op):
                raise ValueError("runtime command op")
        if "revision" in value and (type(value["revision"]) is not int or not 0 <= value["revision"] <= 2**63 - 1):
            raise ValueError("runtime command revision")
        for field, limit in (("worldId", 128), ("worldEpoch", 128), ("owner", MAX_OWNER)):
            if field in value and (not isinstance(value[field], str) or not 0 < len(value[field]) <= limit):
                raise ValueError("runtime command " + field)
        if "payload" in value and not isinstance(value["payload"], Mapping):
            raise ValueError("runtime command payload")
        return value


class RuntimeCoordinator:
    """Composition root used by the supervisor and diagnostic endpoints."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.scheduler = DueScheduler(clock)
        self.errors = ErrorReporter()
        self.single_flight = SingleFlight()

    def failure(self, task: str, code: str, detail: Any = None) -> float:
        delay = self.scheduler.failure(task, code)
        self.errors.record(task, code, detail)
        return delay

    def snapshot(self) -> dict[str, Any]:
        return {"schemaVersion": SCHEMA_VERSION, "scheduler": self.scheduler.snapshot(), "errors": self.errors.snapshot(), "singleFlight": list(self.single_flight.active())}

