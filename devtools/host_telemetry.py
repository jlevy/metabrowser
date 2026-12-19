"""Out-of-band Linux host contention and service-scoped cgroup v2 telemetry.

Samples process-scoped cgroup v2 CPU throttling (from ``/proc/<pid>/cgroup``
rather than the host root ``/sys/fs/cgroup``), Linux Pressure Stall Information
(``/proc/pressure/{cpu,io,memory}``), aggregate host CPU steal ticks
(``/proc/stat``), and load averages before and after a measurement window.

Every reader stays completely outside browser startup assets and degrades
gracefully to ``available=False`` / ``None`` on macOS or when procfs/cgroupfs
files are absent or unreadable.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

TELEMETRY_SCHEMA = "host-contention-telemetry/v1"
DEFAULT_PROC_ROOT = Path("/proc")
DEFAULT_CGROUP_ROOT = Path("/sys/fs/cgroup")
_DEFAULT_CLK_TCK = 100


@dataclass(frozen=True, slots=True)
class CgroupCpuStat:
    """Point-in-time counters from a process's own cgroup v2 ``cpu.stat``."""

    cgroup_path: str
    usage_usec: int | None
    nr_throttled: int | None
    throttled_usec: int | None
    user_usec: int | None = None
    system_usec: int | None = None
    nr_periods: int | None = None


@dataclass(frozen=True, slots=True)
class PsiResourceSample:
    """Cumulative stall totals in microseconds from ``/proc/pressure/<resource>``."""

    some_total_usec: int | None
    full_total_usec: int | None


@dataclass(frozen=True, slots=True)
class CpuStatSample:
    """Aggregate host CPU ticks from the ``cpu `` summary line of ``/proc/stat``."""

    steal_ticks: int
    total_ticks: int


@dataclass(frozen=True, slots=True)
class HostTelemetrySample:
    """One out-of-band host and service-cgroup snapshot."""

    platform: str
    pid: int
    monotonic_ns: int
    clk_tck: int | None
    cgroup: CgroupCpuStat | None
    cgroup_error: str | None
    psi_cpu: PsiResourceSample | None
    psi_io: PsiResourceSample | None
    psi_memory: PsiResourceSample | None
    cpu_stat: CpuStatSample | None
    loadavg: tuple[float, float, float] | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize a snapshot so it can cross process boundaries (e.g. pending.json)."""
        return {
            "platform": self.platform,
            "pid": self.pid,
            "monotonic_ns": self.monotonic_ns,
            "clk_tck": self.clk_tck,
            "cgroup": (
                {
                    "cgroup_path": self.cgroup.cgroup_path,
                    "usage_usec": self.cgroup.usage_usec,
                    "nr_throttled": self.cgroup.nr_throttled,
                    "throttled_usec": self.cgroup.throttled_usec,
                    "user_usec": self.cgroup.user_usec,
                    "system_usec": self.cgroup.system_usec,
                    "nr_periods": self.cgroup.nr_periods,
                }
                if self.cgroup is not None
                else None
            ),
            "cgroup_error": self.cgroup_error,
            "psi_cpu": _psi_to_dict(self.psi_cpu),
            "psi_io": _psi_to_dict(self.psi_io),
            "psi_memory": _psi_to_dict(self.psi_memory),
            "cpu_stat": (
                {
                    "steal_ticks": self.cpu_stat.steal_ticks,
                    "total_ticks": self.cpu_stat.total_ticks,
                }
                if self.cpu_stat is not None
                else None
            ),
            "loadavg": list(self.loadavg) if self.loadavg is not None else None,
        }

    @classmethod
    def from_dict(cls, data: object) -> HostTelemetrySample | None:
        """Restore a serialized snapshot, returning ``None`` if malformed."""
        mapping = _as_mapping(data)
        if mapping is None:
            return None
        platform = mapping.get("platform")
        pid = mapping.get("pid")
        monotonic_ns = mapping.get("monotonic_ns")
        if (
            not isinstance(platform, str)
            or not isinstance(pid, int)
            or isinstance(pid, bool)
            or not isinstance(monotonic_ns, int)
            or isinstance(monotonic_ns, bool)
        ):
            return None
        clk_tck_raw = mapping.get("clk_tck")
        clk_tck = (
            clk_tck_raw
            if isinstance(clk_tck_raw, int)
            and not isinstance(clk_tck_raw, bool)
            and clk_tck_raw > 0
            else None
        )
        cgroup_raw = _as_mapping(mapping.get("cgroup"))
        cgroup: CgroupCpuStat | None = None
        if cgroup_raw is not None:
            cgroup_path = cgroup_raw.get("cgroup_path")
            if isinstance(cgroup_path, str):
                cgroup = CgroupCpuStat(
                    cgroup_path=cgroup_path,
                    usage_usec=_opt_int(cgroup_raw.get("usage_usec")),
                    nr_throttled=_opt_int(cgroup_raw.get("nr_throttled")),
                    throttled_usec=_opt_int(cgroup_raw.get("throttled_usec")),
                    user_usec=_opt_int(cgroup_raw.get("user_usec")),
                    system_usec=_opt_int(cgroup_raw.get("system_usec")),
                    nr_periods=_opt_int(cgroup_raw.get("nr_periods")),
                )
        cpu_raw = _as_mapping(mapping.get("cpu_stat"))
        cpu_stat: CpuStatSample | None = None
        if cpu_raw is not None:
            steal = _opt_int(cpu_raw.get("steal_ticks"))
            total = _opt_int(cpu_raw.get("total_ticks"))
            if steal is not None and total is not None:
                cpu_stat = CpuStatSample(steal_ticks=steal, total_ticks=total)
        loadavg_raw = mapping.get("loadavg")
        loadavg: tuple[float, float, float] | None = None
        if isinstance(loadavg_raw, list):
            items = cast("list[object]", loadavg_raw)
            if len(items) == 3:
                nums = [
                    float(item)
                    for item in items
                    if isinstance(item, (int, float)) and not isinstance(item, bool)
                ]
                if len(nums) == 3:
                    loadavg = (nums[0], nums[1], nums[2])
        cgroup_error = mapping.get("cgroup_error")
        return cls(
            platform=platform,
            pid=pid,
            monotonic_ns=monotonic_ns,
            clk_tck=clk_tck,
            cgroup=cgroup,
            cgroup_error=cgroup_error if isinstance(cgroup_error, str) else None,
            psi_cpu=_psi_from_dict(mapping.get("psi_cpu")),
            psi_io=_psi_from_dict(mapping.get("psi_io")),
            psi_memory=_psi_from_dict(mapping.get("psi_memory")),
            cpu_stat=cpu_stat,
            loadavg=loadavg,
        )


def _as_mapping(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    return cast("dict[str, Any]", value)


def _opt_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _psi_to_dict(sample: PsiResourceSample | None) -> dict[str, int | None] | None:
    if sample is None:
        return None
    return {
        "some_total_usec": sample.some_total_usec,
        "full_total_usec": sample.full_total_usec,
    }


def _psi_from_dict(raw: object) -> PsiResourceSample | None:
    mapping = _as_mapping(raw)
    if mapping is None:
        return None
    return PsiResourceSample(
        some_total_usec=_opt_int(mapping.get("some_total_usec")),
        full_total_usec=_opt_int(mapping.get("full_total_usec")),
    )


def _system_clk_tck() -> int | None:
    if hasattr(os, "sysconf"):
        try:
            value = int(os.sysconf("SC_CLK_TCK"))
        except (OSError, ValueError):
            return None
        return value if value > 0 else None
    return None


def parse_proc_cgroup_v2_path(text: str) -> str | None:
    """Extract the unified cgroup v2 path from ``/proc/<pid>/cgroup`` content.

    Linux unified cgroup v2 lines have hierarchy ID ``0`` and an empty
    controller list: ``0::/system.slice/actions.runner.service``.
    """
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy_id, controllers, cgroup_path = parts
        if hierarchy_id == "0" and controllers == "" and cgroup_path.startswith("/"):
            return cgroup_path
    return None


def resolve_service_cgroup_dir(cgroup_root: Path, cgroup_path: str) -> Path | None:
    """Resolve a process's cgroup v2 path safely under *cgroup_root*.

    Never falls back to *cgroup_root* when *cgroup_path* names a nested service
    slice or escapes the hierarchy via ``..``.
    """
    if not cgroup_path.startswith("/") or "\x00" in cgroup_path:
        return None
    relative_parts = [part for part in cgroup_path.split("/") if part and part != "."]
    if any(part == ".." for part in relative_parts):
        return None
    base = cgroup_root.resolve()
    target = (base.joinpath(*relative_parts) if relative_parts else base).resolve()
    if target != base and not target.is_relative_to(base):
        return None
    return target


def parse_cgroup_cpu_stat(text: str, cgroup_path: str) -> CgroupCpuStat:
    """Parse key/value microsecond and throttle counters from cgroup v2 ``cpu.stat``."""
    values: dict[str, int] = {}
    for raw_line in text.splitlines():
        parts = raw_line.split()
        if len(parts) != 2:
            continue
        key, raw_value = parts
        try:
            values[key] = int(raw_value)
        except ValueError:
            continue
    return CgroupCpuStat(
        cgroup_path=cgroup_path,
        usage_usec=values.get("usage_usec"),
        nr_throttled=values.get("nr_throttled"),
        throttled_usec=values.get("throttled_usec"),
        user_usec=values.get("user_usec"),
        system_usec=values.get("system_usec"),
        nr_periods=values.get("nr_periods"),
    )


def read_service_cgroup_cpu_stat(
    pid: int,
    *,
    proc_root: Path = DEFAULT_PROC_ROOT,
    cgroup_root: Path = DEFAULT_CGROUP_ROOT,
) -> tuple[CgroupCpuStat | None, str | None]:
    """Read ``cpu.stat`` from *pid*'s actual cgroup v2 path, never root by fallback."""
    proc_cgroup = proc_root / str(pid) / "cgroup"
    try:
        cgroup_text = proc_cgroup.read_text(encoding="utf-8")
    except OSError:
        return None, "proc-cgroup-unavailable"
    cgroup_path = parse_proc_cgroup_v2_path(cgroup_text)
    if cgroup_path is None:
        return None, "cgroup-v2-entry-missing"
    cgroup_dir = resolve_service_cgroup_dir(cgroup_root, cgroup_path)
    if cgroup_dir is None:
        return None, "cgroup-path-invalid"
    cpu_stat_file = cgroup_dir / "cpu.stat"
    try:
        stat_text = cpu_stat_file.read_text(encoding="utf-8")
    except OSError:
        return None, f"cgroup-cpu-stat-unavailable:{cgroup_path}"
    return parse_cgroup_cpu_stat(stat_text, cgroup_path), None


def parse_psi_pressure(text: str) -> PsiResourceSample:
    """Parse ``some`` and optional ``full`` cumulative stall totals from PSI text."""
    some_total: int | None = None
    full_total: int | None = None
    for raw_line in text.splitlines():
        parts = raw_line.split()
        if not parts or parts[0] not in ("some", "full"):
            continue
        kind = parts[0]
        total_value: int | None = None
        for token in parts[1:]:
            if token.startswith("total="):
                try:
                    total_value = int(token.partition("=")[2])
                except ValueError:
                    total_value = None
                break
        if kind == "some":
            some_total = total_value
        else:
            full_total = total_value
    return PsiResourceSample(some_total_usec=some_total, full_total_usec=full_total)


def read_psi_pressure(
    resource: str,
    *,
    proc_root: Path = DEFAULT_PROC_ROOT,
) -> PsiResourceSample | None:
    """Read ``/proc/pressure/<resource>`` (``cpu``, ``io``, or ``memory``)."""
    pressure_file = proc_root / "pressure" / resource
    try:
        text = pressure_file.read_text(encoding="utf-8")
    except OSError:
        return None
    sample = parse_psi_pressure(text)
    if sample.some_total_usec is None and sample.full_total_usec is None:
        return None
    return sample


def parse_proc_stat_cpu(text: str) -> CpuStatSample | None:
    """Parse aggregate ``cpu `` ticks and the 8th numeric field (``steal``) from ``/proc/stat``."""
    for raw_line in text.splitlines():
        if not raw_line.startswith("cpu "):
            continue
        parts = raw_line.split()[1:]
        if len(parts) < 8:
            return None
        try:
            ticks = [int(value) for value in parts]
        except ValueError:
            return None
        # Fields: user, nice, system, idle, iowait, irq, softirq, steal [, guest, guest_nice]
        # Note: Linux accounts guest/guest_nice inside user/nice already, so total CPU ticks
        # across the first 8 columns avoid double-counting guest time.
        return CpuStatSample(steal_ticks=ticks[7], total_ticks=sum(ticks[:8]))
    return None


def read_proc_stat_cpu(*, proc_root: Path = DEFAULT_PROC_ROOT) -> CpuStatSample | None:
    """Read aggregate CPU steal and total ticks from ``/proc/stat``."""
    try:
        text = (proc_root / "stat").read_text(encoding="utf-8")
    except OSError:
        return None
    return parse_proc_stat_cpu(text)


def read_loadavg(*, proc_root: Path = DEFAULT_PROC_ROOT) -> tuple[float, float, float] | None:
    """Read 1m/5m/15m load averages from ``/proc/loadavg`` or ``os.getloadavg()``."""
    loadavg_file = proc_root / "loadavg"
    try:
        parts = loadavg_file.read_text(encoding="utf-8").split()
        if len(parts) >= 3:
            return (round(float(parts[0]), 3), round(float(parts[1]), 3), round(float(parts[2]), 3))
    except (OSError, ValueError):
        pass
    if proc_root == DEFAULT_PROC_ROOT and hasattr(os, "getloadavg"):
        try:
            one, five, fifteen = os.getloadavg()
            return (round(one, 3), round(five, 3), round(fifteen, 3))
        except OSError:
            return None
    return None


def sample_host_telemetry(
    pid: int | None = None,
    *,
    proc_root: Path = DEFAULT_PROC_ROOT,
    cgroup_root: Path = DEFAULT_CGROUP_ROOT,
    clk_tck: int | None = None,
) -> HostTelemetrySample:
    """Capture one point-in-time out-of-band host and cgroup snapshot."""
    target_pid = os.getpid() if pid is None else pid
    cgroup, cgroup_error = read_service_cgroup_cpu_stat(
        target_pid, proc_root=proc_root, cgroup_root=cgroup_root
    )
    resolved_clk_tck = clk_tck if clk_tck is not None else _system_clk_tck()
    return HostTelemetrySample(
        platform=sys.platform,
        pid=target_pid,
        monotonic_ns=time.monotonic_ns(),
        clk_tck=resolved_clk_tck,
        cgroup=cgroup,
        cgroup_error=cgroup_error,
        psi_cpu=read_psi_pressure("cpu", proc_root=proc_root),
        psi_io=read_psi_pressure("io", proc_root=proc_root),
        psi_memory=read_psi_pressure("memory", proc_root=proc_root),
        cpu_stat=read_proc_stat_cpu(proc_root=proc_root),
        loadavg=read_loadavg(proc_root=proc_root),
    )


def _counter_delta(before: int | None, after: int | None) -> int | None:
    if before is None or after is None:
        return None
    delta = after - before
    return delta if delta >= 0 else None


def _psi_delta(
    before: PsiResourceSample | None,
    after: PsiResourceSample | None,
) -> dict[str, int | None]:
    if before is None or after is None:
        return {"some_total_usec_delta": None, "full_total_usec_delta": None}
    return {
        "some_total_usec_delta": _counter_delta(before.some_total_usec, after.some_total_usec),
        "full_total_usec_delta": _counter_delta(before.full_total_usec, after.full_total_usec),
    }


def diff_host_telemetry(
    before: HostTelemetrySample,
    after: HostTelemetrySample,
) -> dict[str, Any]:
    """Compute a JSON-serializable contention summary between two snapshots."""
    elapsed_ms = round(max(0, after.monotonic_ns - before.monotonic_ns) / 1_000_000.0, 2)

    cgroup_summary: dict[str, Any]
    if (
        before.cgroup is not None
        and after.cgroup is not None
        and before.cgroup.cgroup_path == after.cgroup.cgroup_path
    ):
        cgroup_summary = {
            "available": True,
            "path": after.cgroup.cgroup_path,
            "usage_usec_delta": _counter_delta(before.cgroup.usage_usec, after.cgroup.usage_usec),
            "nr_throttled_delta": _counter_delta(
                before.cgroup.nr_throttled, after.cgroup.nr_throttled
            ),
            "throttled_usec_delta": _counter_delta(
                before.cgroup.throttled_usec, after.cgroup.throttled_usec
            ),
        }
    else:
        reason = after.cgroup_error or before.cgroup_error or "cgroup-path-changed"
        cgroup_summary = {
            "available": False,
            "path": after.cgroup.cgroup_path
            if after.cgroup is not None
            else (before.cgroup.cgroup_path if before.cgroup is not None else None),
            "reason": reason,
            "usage_usec_delta": None,
            "nr_throttled_delta": None,
            "throttled_usec_delta": None,
        }

    psi_cpu = _psi_delta(before.psi_cpu, after.psi_cpu)
    psi_io = _psi_delta(before.psi_io, after.psi_io)
    psi_memory = _psi_delta(before.psi_memory, after.psi_memory)
    psi_available = any(
        value is not None
        for resource in (psi_cpu, psi_io, psi_memory)
        for value in resource.values()
    )

    cpu_stat_summary: dict[str, Any]
    if before.cpu_stat is not None and after.cpu_stat is not None:
        steal_delta = _counter_delta(before.cpu_stat.steal_ticks, after.cpu_stat.steal_ticks)
        total_delta = _counter_delta(before.cpu_stat.total_ticks, after.cpu_stat.total_ticks)
        steal_pct = (
            round((steal_delta / total_delta) * 100.0, 3)
            if steal_delta is not None and total_delta is not None and total_delta > 0
            else None
        )
        clk = after.clk_tck or before.clk_tck or _DEFAULT_CLK_TCK
        steal_ms_approx = (
            round((steal_delta / clk) * 1000.0, 1) if steal_delta is not None and clk > 0 else None
        )
        cpu_stat_summary = {
            "available": True,
            "steal_ticks_delta": steal_delta,
            "total_ticks_delta": total_delta,
            "steal_pct": steal_pct,
            "steal_ms_approx": steal_ms_approx,
        }
    else:
        cpu_stat_summary = {
            "available": False,
            "steal_ticks_delta": None,
            "total_ticks_delta": None,
            "steal_pct": None,
            "steal_ms_approx": None,
        }

    return {
        "schema": TELEMETRY_SCHEMA,
        "platform": after.platform,
        "pid": after.pid,
        "elapsed_ms": elapsed_ms,
        "cgroup_v2": cgroup_summary,
        "psi": {
            "available": psi_available,
            "cpu": psi_cpu,
            "io": psi_io,
            "memory": psi_memory,
        },
        "cpu_stat": cpu_stat_summary,
        "loadavg": {
            "before": list(before.loadavg) if before.loadavg is not None else None,
            "after": list(after.loadavg) if after.loadavg is not None else None,
        },
    }


def format_contention_brief(telemetry: object) -> str | None:
    """Format a compact one-line summary of observed host contention, if available."""
    mapping = _as_mapping(telemetry)
    if mapping is None:
        return None
    parts: list[str] = []
    cpu_stat = _as_mapping(mapping.get("cpu_stat"))
    if cpu_stat is not None and cpu_stat.get("available") is True:
        steal_pct = cpu_stat.get("steal_pct")
        steal_ticks = cpu_stat.get("steal_ticks_delta")
        if isinstance(steal_pct, (int, float)) and not isinstance(steal_pct, bool):
            parts.append(f"steal={steal_pct:g}% ({steal_ticks} ticks)")
    cgroup = _as_mapping(mapping.get("cgroup_v2"))
    if cgroup is not None and cgroup.get("available") is True:
        nr_throttled = cgroup.get("nr_throttled_delta")
        throttled_usec = cgroup.get("throttled_usec_delta")
        if (
            isinstance(nr_throttled, int)
            and not isinstance(nr_throttled, bool)
            and isinstance(throttled_usec, int)
            and not isinstance(throttled_usec, bool)
        ):
            parts.append(f"cgroup_throttled={nr_throttled} ({throttled_usec / 1000.0:.1f}ms)")
    psi = _as_mapping(mapping.get("psi"))
    if psi is not None and psi.get("available") is True:
        cpu_psi = _as_mapping(psi.get("cpu"))
        if cpu_psi is not None:
            some_usec = cpu_psi.get("some_total_usec_delta")
            if isinstance(some_usec, int) and not isinstance(some_usec, bool):
                parts.append(f"psi_cpu_some={some_usec / 1000.0:.1f}ms")
    loadavg = _as_mapping(mapping.get("loadavg"))
    if loadavg is not None:
        after_raw = loadavg.get("after")
        if isinstance(after_raw, list):
            after_list = cast("list[object]", after_raw)
            if after_list:
                parts.append(f"load1={after_list[0]}")
    return ", ".join(parts) if parts else None
