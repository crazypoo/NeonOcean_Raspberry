"""NEON-LITE resource profiles, budgets and bounded admission.

This module is deliberately independent from the aquarium model.  It may
reduce optional presentation, media and background work, but it never drops
an ecology tick, changes a world ledger, or changes a persisted owner.

The public envelope is ``ResourceProfileV1`` / ``EffectiveCapabilitiesV1``.
All values are scalar, bounded and safe to expose to a companion device.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
import platform
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Mapping

from .memory_pressure import read_meminfo
from services.neonpack import atomic_json

SCHEMA_VERSION = 1
REVISION = 1
STATES = ("NORMAL", "CONSTRAINED", "CRITICAL", "RECOVERING")
_STATE_LEVEL = {"NORMAL": 0, "CONSTRAINED": 1, "CRITICAL": 2, "RECOVERING": 1}


@dataclass(frozen=True)
class Profile:
    """A conservative, non-ecological resource profile."""

    name: str
    max_memory_kib: int | None
    budgets_kib: Mapping[str, int]
    settings: Mapping[str, str]
    optional: Mapping[str, bool]

    def envelope(self) -> dict:
        return {
            "name": self.name,
            "maxMemoryKiB": self.max_memory_kib,
            "budgetsKiB": dict(self.budgets_kib),
            "settings": dict(self.settings),
            "optional": dict(self.optional),
        }


# Public protocol names.  Keeping the implementation dataclass small avoids
# allocating a second copy of every profile on a 512 MiB board.
ResourceProfileV1 = Profile


def EffectiveCapabilitiesV1(status: Mapping) -> dict:
    """Return only the safe, companion-facing capability projection."""
    if not isinstance(status, Mapping):
        return {"schemaVersion": SCHEMA_VERSION, "available": False}
    capabilities = status.get("capabilities", {})
    return {
        "schemaVersion": SCHEMA_VERSION,
        "revision": REVISION,
        "profile": status.get("profile", "ultra_lite"),
        "state": status.get("state", "CRITICAL"),
        "stateLevel": status.get("stateLevel", 2),
        "capabilities": {key: value for key, value in capabilities.items() if key in ("ecology", "persistence", "ble", "lan", "background", "liveview", "mesh", "sciencePrefetch") and type(value) is bool} if isinstance(capabilities, Mapping) else {},
    }


# The 512 MiB target intentionally leaves a large safety reserve.  These are
# admission budgets, not promises that the OS will allocate every byte.
PROFILES: dict[str, Profile] = {
    "ultra_lite": Profile(
        "ultra_lite",
        768 * 1024,
        {
            "os_gpu": 96 * 1024,
            "godot": 80 * 1024,
            "native": 48 * 1024,
            "python": 32 * 1024,
            "sqlite": 16 * 1024,
            "liveview": 24 * 1024,
            "auxiliary": 16 * 1024,
            "safety": 64 * 1024,
        },
        {
            "internal_scale": "0.375",
            "cache_stride": "3",
            "sim_budget_ms": "6",
            "steps_per_frame": "1",
            "render_fps": "30",
            "sqlite_cache_kib": "2048",
            "sqlite_wal_pages": "256",
        },
        # LiveView is retained as an explicit, on-demand low profile.  The
        # 24 MiB lease and state machine fence it before it can compete with
        # the ecology; it is not silently removed from the protocol.
        {"background": False, "liveview": True, "mesh": False, "science_prefetch": False},
    ),
    "lite": Profile(
        "lite",
        1536 * 1024,
        {
            "os_gpu": 128 * 1024,
            "godot": 112 * 1024,
            "native": 64 * 1024,
            "python": 48 * 1024,
            "sqlite": 24 * 1024,
            "liveview": 32 * 1024,
            "auxiliary": 24 * 1024,
            "safety": 72 * 1024,
        },
        {
            "internal_scale": "0.5",
            "cache_stride": "2",
            "sim_budget_ms": "8",
            "steps_per_frame": "1",
            "render_fps": "30",
            "sqlite_cache_kib": "4096",
            "sqlite_wal_pages": "512",
        },
        {"background": False, "liveview": True, "mesh": True, "science_prefetch": False},
    ),
    "standard": Profile(
        "standard",
        3072 * 1024,
        {
            "os_gpu": 160 * 1024,
            "godot": 192 * 1024,
            "native": 96 * 1024,
            "python": 64 * 1024,
            "sqlite": 32 * 1024,
            "liveview": 40 * 1024,
            "auxiliary": 40 * 1024,
            "safety": 96 * 1024,
        },
        {
            "internal_scale": "0.75",
            "cache_stride": "1",
            "sim_budget_ms": "10",
            "steps_per_frame": "2",
            "render_fps": "60",
            "sqlite_cache_kib": "8192",
            "sqlite_wal_pages": "1024",
        },
        {"background": True, "liveview": True, "mesh": True, "science_prefetch": True},
    ),
    "advanced": Profile(
        "advanced",
        None,
        {
            "os_gpu": 256 * 1024,
            "godot": 320 * 1024,
            "native": 160 * 1024,
            "python": 96 * 1024,
            "sqlite": 64 * 1024,
            "liveview": 64 * 1024,
            "auxiliary": 64 * 1024,
            "safety": 128 * 1024,
        },
        {
            "internal_scale": "1.0",
            "cache_stride": "1",
            "sim_budget_ms": "14",
            "steps_per_frame": "2",
            "render_fps": "60",
            "sqlite_cache_kib": "16384",
            "sqlite_wal_pages": "2048",
        },
        {"background": True, "liveview": True, "mesh": True, "science_prefetch": True},
    ),
}

_RANK = {name: index for index, name in enumerate(PROFILES)}
_PROFILE_ALIASES = {"ultra": "ultra_lite", "512mb": "ultra_lite", "512": "ultra_lite", "low": "lite", "auto": "auto"}


def _finite_number(value, default=None):
    return value if type(value) in (int, float) and math.isfinite(value) else default


def _memory_profile(total_kib: int) -> str:
    if total_kib <= 0:
        return "ultra_lite"
    if total_kib <= 768 * 1024:
        return "ultra_lite"
    if total_kib <= 1536 * 1024:
        return "lite"
    if total_kib <= 3072 * 1024:
        return "standard"
    return "advanced"


def _normalise_requested(value: object) -> str:
    if not isinstance(value, str):
        return "auto"
    value = value.strip().lower().replace("-", "_")
    return _PROFILE_ALIASES.get(value, value)


def select_profile(meminfo=None, env: Mapping[str, str] | None = None) -> dict:
    """Select a profile without making an unsafe assumption about RAM.

    Unknown RAM is treated as ``ultra_lite`` for optional work.  The result
    records that the hardware probe is incomplete so physical acceptance can
    never be inferred from a host run.
    """
    env = os.environ if env is None else env
    info = read_meminfo(meminfo)
    total = int(info.get("MemTotal", 0) or 0)
    detected = _memory_profile(total)
    requested_raw = env.get("NEONOCEAN_RESOURCE_PROFILE", "auto")
    requested = _normalise_requested(requested_raw)
    reasons: list[str] = []
    if total <= 0:
        reasons.append("memory_probe_unavailable")
    if requested not in ("auto", *PROFILES):
        requested = "auto"
        reasons.append("profile_request_invalid")
    chosen = detected if requested == "auto" else requested
    if requested != "auto" and _RANK[requested] > _RANK[detected]:
        chosen = detected
        reasons.append("profile_capped_by_memory")
    elif requested != "auto" and requested != detected:
        reasons.append("operator_selected_conservative_profile")
    profile = PROFILES[chosen]
    requested_display = requested_raw.strip()[:32] if isinstance(requested_raw, str) and requested_raw.strip().lower().replace("-", "_") in (*PROFILES, "auto", *(_PROFILE_ALIASES.keys())) else "invalid"
    return {
        "schemaVersion": SCHEMA_VERSION,
        "revision": REVISION,
        "profile": profile.name,
        "requestedProfile": requested_display,
        "detectedProfile": detected,
        "memoryTotalKiB": total,
        "reasons": reasons,
        "profileDefinition": profile.envelope(),
    }


def apply_profile(env: dict[str, str], meminfo=None) -> dict:
    """Materialise a profile into child-process environment defaults.

    Existing explicit preferences remain visible.  Safety-sensitive optional
    work is disabled by default on the ultra-lite target and can only be
    admitted later after a healthy sample, never by an env flag alone.
    """
    # Keep the operator request separate from the effective value exposed to
    # children. This matters for ``auto`` on a non-Pi 512 MiB runner: Godot
    # must see ``ultra_lite`` rather than the literal request ``auto``.
    requested = env.get("NEONOCEAN_RESOURCE_PROFILE_REQUEST", env.get("NEONOCEAN_RESOURCE_PROFILE", "auto"))
    selection_env = dict(env)
    selection_env["NEONOCEAN_RESOURCE_PROFILE"] = requested
    selected = select_profile(meminfo, selection_env)
    profile = PROFILES[selected["profile"]]
    env.setdefault("NEONOCEAN_RESOURCE_PROFILE_REQUEST", str(requested))
    env["NEONOCEAN_RESOURCE_PROFILE"] = profile.name
    env["NEONOCEAN_RESOURCE_PROFILE_REVISION"] = str(REVISION)
    env["NEONOCEAN_RESOURCE_MEMORY_KIB"] = str(selected["memoryTotalKiB"])
    env.setdefault("NEONOCEAN_RESOURCE_STATE", "NORMAL")
    if profile.name != "advanced":
        env.setdefault("NEONOCEAN_LOW_MEMORY", "1")
    for source, target in (
        ("internal_scale", "NEONOCEAN_INTERNAL_SCALE"),
        ("cache_stride", "NEONOCEAN_CACHE_STRIDE"),
        ("sim_budget_ms", "NEONOCEAN_SIM_BUDGET_MS"),
        ("steps_per_frame", "NEONOCEAN_STEPS_PER_FRAME"),
    ):
        env.setdefault(target, profile.settings[source])
    env.setdefault("NEONOCEAN_DYNAMIC_SCALE", "1")
    env.setdefault("NEONOCEAN_ATLAS", "0" if profile.name in ("ultra_lite", "lite") else "1")
    env.setdefault("NEONOCEAN_GPU_WEEDS", "0" if profile.name == "ultra_lite" else "1")
    env.setdefault("NEONOCEAN_BATCH_CREATURES", "1")
    env.setdefault("NEONOCEAN_RESOURCE_OPTIONAL_BACKGROUND", "1" if profile.optional["background"] else "0")
    env.setdefault("NEONOCEAN_RESOURCE_OPTIONAL_LIVEVIEW", "1" if profile.optional["liveview"] else "0")
    return selected


def _read_number(path: Path, divisor: float = 1.0):
    try:
        return float(path.read_text().strip()) / divisor
    except (OSError, ValueError, TypeError):
        return None


def _command(argv: list[str], runner: Callable | None = None) -> str:
    """Run a fixed, read-only hardware probe with a short deadline."""
    try:
        if runner is not None:
            result = runner(argv)
            return result if isinstance(result, str) else ""
        result = subprocess.run(argv, capture_output=True, text=True, timeout=0.6, check=False)
        return result.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def probe_hardware(runner: Callable | None = None) -> dict:
    """Collect only scalar, non-identifying hardware facts."""
    model = ""
    try:
        raw = Path("/proc/device-tree/model").read_bytes()
        model = raw.replace(b"\x00", b"").decode("utf-8", "replace")[:96]
    except (OSError, UnicodeError):
        pass
    throttled = _command(["vcgencmd", "get_throttled"], runner)
    gpu = _command(["vcgencmd", "get_mem", "gpu"], runner)
    return {
        "architecture": platform.machine()[:32],
        "cpuCores": max(1, min(256, int(os.cpu_count() or 1))),
        "modelClass": "raspberry_pi" if "raspberry pi" in model.lower() else "unknown",
        "model": model,
        "gpuMemory": gpu[:32],
        "throttled": throttled[:32],
        "kernel": platform.release()[:64],
    }


def read_psi(text: str | None = None) -> dict:
    if text is None:
        try:
            text = Path("/proc/pressure/memory").read_text()
        except OSError:
            return {}
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            continue
        kind = fields[0]
        values = {}
        for field in fields[1:]:
            key, _, raw = field.partition("=")
            try:
                value = float(raw)
                if math.isfinite(value):
                    values[key] = value
            except ValueError:
                continue
        if values:
            result[kind] = values
    return result


def _level_for_pressure(total: int, available: int | None, psi: Mapping) -> tuple[int, list[str]]:
    reasons = []
    if total <= 0 or available is None:
        return 2, ["memory_probe_unavailable"]
    critical = max(64 * 1024, int(total * 0.06))
    warning = max(128 * 1024, int(total * 0.12))
    level = 2 if available < critical else 1 if available < warning else 0
    if level == 2:
        reasons.append("memory_critical")
    elif level == 1:
        reasons.append("memory_constrained")
    some = psi.get("some", {}) if isinstance(psi, Mapping) else {}
    full = psi.get("full", {}) if isinstance(psi, Mapping) else {}
    psi10 = max(float(some.get("avg10", 0)), float(full.get("avg10", 0)))
    if psi10 >= 20:
        level = max(level, 2)
        reasons.append("memory_psi_critical")
    elif psi10 >= 5:
        level = max(level, 1)
        reasons.append("memory_psi_constrained")
    return level, reasons


class ResourceState:
    """Hysteretic state machine shared by all optional subsystems."""

    def __init__(self, clock: Callable[[], float] = time.time, recovery_samples: int = 5):
        self.clock = clock
        self.state = "NORMAL"
        self.level = 0
        self.recovery_samples = max(1, int(recovery_samples))
        self.cool = 0
        self.last_timestamp = None

    def update(self, target_level: int, timestamp: float | None = None) -> str:
        target_level = max(0, min(2, int(target_level)))
        if target_level > self.level:
            self.level = target_level
            self.cool = 0
            self.state = "CRITICAL" if self.level == 2 else "CONSTRAINED"
        elif target_level < self.level:
            self.cool += 1
            if self.cool >= self.recovery_samples:
                self.level = target_level
                self.cool = 0
                self.state = "NORMAL" if self.level == 0 else "CONSTRAINED"
            else:
                self.state = "RECOVERING"
        else:
            self.cool = 0
            self.state = "CRITICAL" if self.level == 2 else "CONSTRAINED" if self.level == 1 else "NORMAL"
        if timestamp is not None and math.isfinite(timestamp):
            self.last_timestamp = timestamp
        return self.state


class ResourceLeaseManager:
    """Bounded leases for optional CPU/memory users.

    When ``store_path`` is supplied, the same bounded lease table is protected
    by an OS file lock.  This lets the supervisor, BLE process and future
    LiveView worker share admission without making the ecology process depend
    on a daemon or a network service.
    """

    PRIORITY = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

    def __init__(self, budgets: Mapping[str, int], clock: Callable[[], float] = time.monotonic, store_path: str | Path | None = None):
        self.budgets = {str(k): max(0, int(v)) for k, v in budgets.items()}
        self.clock = clock
        self.leases: dict[str, dict] = {}
        self.counter = 0
        self.store_path = Path(store_path) if store_path else None

    @contextmanager
    def _state(self):
        if self.store_path is None:
            yield
            return
        import fcntl
        self.store_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_path = self.store_path.with_name(self.store_path.name + ".lock")
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._load_shared()
            try:
                yield
            finally:
                self._save_shared()
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _load_shared(self):
        if self.store_path is None or not self.store_path.exists():
            return
        try:
            raw = self.store_path.read_bytes()
            if len(raw) > 65536:
                return
            value = json.loads(raw)
            if value.get("schemaVersion") != 1 or not isinstance(value.get("leases"), dict):
                return
            leases = {}
            for token, row in value["leases"].items():
                if not isinstance(token, str) or not isinstance(row, dict):
                    continue
                resource = row.get("resource")
                amount = row.get("amountKiB")
                expires = row.get("expiresAt")
                if resource in self.budgets and type(amount) is int and 0 < amount <= self.budgets[resource] and _finite_number(expires):
                    leases[token[:64]] = {
                        "resource": resource, "amountKiB": amount,
                        "owner": str(row.get("owner", ""))[:64], "priority": str(row.get("priority", "P2")),
                        "expiresAt": float(expires),
                    }
            self.leases = leases
            self.counter = max(0, min(2**31 - 1, int(value.get("counter", 0))))
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            # A corrupt optional lease file must fail closed for optional work;
            # the in-memory table is reset rather than trusting partial data.
            self.leases = {}

    def _save_shared(self):
        if self.store_path is None:
            return
        bounded = {
            "schemaVersion": 1,
            "counter": self.counter,
            "leases": {token: dict(row) for token, row in list(self.leases.items())[:256]},
        }
        atomic_json(self.store_path, bounded)

    def _reap(self, now=None):
        now = self.clock() if now is None else now
        for token, lease in list(self.leases.items()):
            if lease["expiresAt"] <= now:
                self.leases.pop(token, None)

    def used(self, resource: str, now=None) -> int:
        with self._state():
            self._reap(now)
            return sum(row["amountKiB"] for row in self.leases.values() if row["resource"] == resource)

    def acquire(self, resource: str, amount_kib: int, owner: str, priority: str = "P2", ttl: float = 5.0, now=None) -> str | None:
        with self._state():
            self._reap(now)
            if resource not in self.budgets or not isinstance(owner, str) or not owner or priority not in self.PRIORITY:
                return None
            if type(amount_kib) is not int or amount_kib <= 0 or amount_kib > self.budgets[resource]:
                return None
            if type(ttl) not in (int, float) or not math.isfinite(ttl) or not 0 < ttl <= 300:
                return None
            current = sum(row["amountKiB"] for row in self.leases.values() if row["resource"] == resource)
            if current + amount_kib > self.budgets[resource]:
                return None
            self.counter += 1
            token = hashlib.sha256(f"{owner}:{self.counter}:{self.clock()}".encode()).hexdigest()[:24]
            stamp = self.clock() if now is None else now
            self.leases[token] = {"resource": resource, "amountKiB": amount_kib, "owner": owner[:64], "priority": priority, "expiresAt": stamp + ttl}
            return token

    def renew(self, token: str, ttl: float = 5.0, now=None) -> bool:
        with self._state():
            self._reap(now)
            row = self.leases.get(token)
            if row is None or type(ttl) not in (int, float) or not 0 < ttl <= 300:
                return False
            stamp = self.clock() if now is None else now
            row["expiresAt"] = stamp + ttl
            return True

    def release(self, token: str) -> bool:
        with self._state():
            return self.leases.pop(token, None) is not None

    def snapshot(self, now=None) -> dict:
        with self._state():
            self._reap(now)
            return {"budgetsKiB": dict(self.budgets), "usedKiB": {key: sum(row["amountKiB"] for row in self.leases.values() if row["resource"] == key) for key in self.budgets}, "leases": len(self.leases)}


class ResourceCoordinator:
    """One sampling and admission authority for a supervised session."""

    def __init__(self, runtime: str | Path | None, env: dict[str, str] | None = None, clock: Callable[[], float] = time.time, probe: Callable[[], dict] | None = None):
        self.runtime = Path(runtime) if runtime else None
        self.env = env if env is not None else os.environ
        self.clock = clock
        self.selection = apply_profile(self.env)
        self.profile = PROFILES[self.selection["profile"]]
        self.state = ResourceState(clock=clock)
        self.leases = ResourceLeaseManager(self.profile.budgets_kib, clock=time.monotonic, store_path=(self.runtime / "resource-leases-v1.json") if self.runtime else None)
        self.probe = probe or probe_hardware
        self.last = {}
        self.samples = 0
        self.cpu_previous = None

    def _cpu_sample(self) -> dict:
        try:
            fields = [int(value) for value in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
            total = sum(fields)
            idle = fields[3] + fields[4]
            busy = None
            if self.cpu_previous is not None and total > self.cpu_previous[0]:
                busy = round(max(0.0, min(100.0, 100.0 * (1.0 - (idle - self.cpu_previous[1]) / (total - self.cpu_previous[0])))), 1)
            self.cpu_previous = (total, idle)
            return {"busyPercent": busy, "jiffies": total}
        except (OSError, ValueError, IndexError):
            return {"busyPercent": None}

    def permits(self, resource: str, optional: bool = True) -> bool:
        budget_resource = {
            "background": "python",
            "liveview": "liveview",
            "mesh": "auxiliary",
            "science": "auxiliary",
            "auxiliary": "auxiliary",
        }.get(resource, resource)
        if budget_resource not in self.profile.budgets_kib:
            return False
        if self.state.level >= 2:
            return not optional and budget_resource in ("native", "godot", "safety")
        if self.state.level >= 1 and resource in ("background", "liveview", "auxiliary", "mesh", "science"):
            return False
        key = {"background": "background", "liveview": "liveview", "mesh": "mesh", "science": "science_prefetch"}.get(resource)
        return self.profile.optional.get(key, True) if key else True

    def sample(self, meminfo=None, thermal: Mapping | None = None, psi: Mapping | None = None, now: float | None = None) -> dict:
        now = self.clock() if now is None else now
        info = read_meminfo(meminfo)
        total = int(info.get("MemTotal", 0) or 0)
        available = info.get("MemAvailable")
        swap_used = max(0, int(info.get("SwapTotal", 0) or 0) - int(info.get("SwapFree", 0) or 0))
        psi = read_psi() if psi is None else psi
        memory_level, reasons = _level_for_pressure(total, available, psi)
        thermal = thermal or {}
        temperature = thermal.get("temperatureTenths", -32768)
        thermal_level = int(thermal.get("level", 0) or 0)
        flags = int(thermal.get("throttled", 0) or 0)
        if type(temperature) in (int, float) and temperature >= 800:
            thermal_level = max(thermal_level, 2)
            reasons.append("thermal_critical")
        elif type(temperature) in (int, float) and temperature >= 750:
            thermal_level = max(thermal_level, 1)
            reasons.append("thermal_constrained")
        if flags & 0xF:
            thermal_level = max(thermal_level, 1)
            reasons.append("hardware_throttle")
        target = max(memory_level, min(2, thermal_level))
        state = self.state.update(target, now)
        self.samples += 1
        hardware = self.probe() if self.samples == 1 else self.last.get("hardware", {})
        cpu = self._cpu_sample()
        capabilities = {
            "ecology": True,
            "persistence": True,
            "ble": True,
            "lan": True,
            "background": self.permits("background"),
            "liveview": self.permits("liveview"),
            "mesh": self.permits("mesh"),
            "sciencePrefetch": self.permits("science"),
        }
        result = {
            "schemaVersion": SCHEMA_VERSION,
            "revision": REVISION,
            "timestamp": now,
            "profile": self.profile.name,
            "requestedProfile": self.selection.get("requestedProfile", "auto"),
            "detectedProfile": self.selection.get("detectedProfile", self.profile.name),
            "state": state,
            "stateLevel": self.state.level,
            "memory": {"totalKiB": total, "availableKiB": available if isinstance(available, int) else -1, "swapUsedKiB": swap_used, "level": memory_level},
            "thermal": {"temperatureTenths": temperature if type(temperature) in (int, float) else -32768, "level": thermal_level, "throttled": flags & 0xFFFFFFFF},
            "cpu": cpu,
            "psi": {k: {name: value for name, value in row.items() if name in ("avg10", "avg60", "avg300")} for k, row in psi.items() if isinstance(row, Mapping)},
            "reasons": sorted(set(reasons))[:16],
            "capabilities": capabilities,
            "budgetsKiB": dict(self.profile.budgets_kib),
            "leases": self.leases.snapshot(),
            "hardware": hardware if isinstance(hardware, dict) else {},
        }
        self.last = result
        self.env["NEONOCEAN_RESOURCE_STATE"] = state
        if self.runtime:
            self.write(result)
        return result

    def write(self, value: Mapping | None = None) -> Path | None:
        if self.runtime is None:
            return None
        self.runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        value = self.last if value is None else value
        # Keep the file deliberately small and stable for low-memory readers.
        bounded = dict(value)
        bounded["reasons"] = list(bounded.get("reasons", []))[:16]
        bounded["hardware"] = {key: bounded.get("hardware", {}).get(key) for key in ("architecture", "cpuCores", "modelClass", "gpuMemory", "throttled") if key in bounded.get("hardware", {})}
        path = self.runtime / "resource-v1.json"
        atomic_json(path, bounded)
        return path


def read_status(path: str | Path | None, now: float | None = None, max_age: float = 10.0) -> dict:
    """Read a bounded status projection; malformed or stale data fails closed."""
    if not path:
        return {}
    now = time.time() if now is None else now
    try:
        p = Path(path)
        with p.open("rb") as stream:
            raw = stream.read(32769)
        if len(raw) > 32768:
            return {}
        value = json.loads(raw)
        stamp = value.get("timestamp")
        level = value.get("stateLevel", 0)
        if value.get("schemaVersion") != SCHEMA_VERSION or type(stamp) not in (int, float) or not math.isfinite(stamp) or type(level) is not int or not 0 <= level <= 2:
            return {}
        age = now - stamp
        if age < 0 or age > max_age:
            return {"stale": True}
        if value.get("state") not in STATES or value.get("profile") not in PROFILES:
            return {}
        result = {"schemaVersion": 1, "revision": value.get("revision"), "profile": value["profile"], "requestedProfile": value.get("requestedProfile", "auto"), "detectedProfile": value.get("detectedProfile", value["profile"]), "state": value["state"], "stateLevel": level, "timestamp": stamp, "sampleAgeSeconds": age, "stale": False}
        for key in ("memory", "thermal", "cpu", "psi", "capabilities", "budgetsKiB", "reasons", "leases"):
            if key in value:
                result[key] = value[key]
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return {}


def resource_fingerprint() -> str:
    """Stable implementation fingerprint used by ledgers and diagnostics."""
    source = Path(__file__).read_bytes()
    return hashlib.sha256(source).hexdigest()

