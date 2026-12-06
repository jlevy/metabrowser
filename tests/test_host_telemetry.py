"""Unit tests for out-of-band Linux host contention and service-scoped cgroup v2 telemetry."""

from __future__ import annotations

from pathlib import Path

from devtools.host_telemetry import (
    HostTelemetrySample,
    diff_host_telemetry,
    format_contention_brief,
    parse_proc_cgroup_v2_path,
    parse_proc_stat_cpu,
    parse_psi_pressure,
    read_service_cgroup_cpu_stat,
    resolve_service_cgroup_dir,
    sample_host_telemetry,
)


def _write_fake_linux_proc(
    proc_root: Path,
    cgroup_root: Path,
    *,
    pid: int,
    cgroup_rel_path: str,
    usage_usec: int,
    nr_throttled: int,
    throttled_usec: int,
    root_usage_usec: int = 999_999_999,
    psi_cpu_some: int = 10_000,
    psi_io_some: int = 2_000,
    psi_io_full: int = 500,
    psi_mem_some: int = 100,
    psi_mem_full: int = 0,
    steal_ticks: int = 5,
    total_other_ticks: int = 995,
    loadavg: str = "0.42 0.38 0.31 1/200 1234",
    include_nested_cpu_stat: bool = True,
) -> None:
    proc_pid = proc_root / str(pid)
    proc_pid.mkdir(parents=True, exist_ok=True)
    (proc_pid / "cgroup").write_text(f"0::{cgroup_rel_path}\n", encoding="utf-8")

    cgroup_root.mkdir(parents=True, exist_ok=True)
    # Deliberately populate root /sys/fs/cgroup/cpu.stat with unmistakable numbers so
    # any accidental fallback to the root cgroup is caught immediately.
    (cgroup_root / "cpu.stat").write_text(
        f"usage_usec {root_usage_usec}\nnr_throttled 999\nthrottled_usec 999999\n",
        encoding="utf-8",
    )
    nested_dir = cgroup_root / cgroup_rel_path.lstrip("/")
    nested_dir.mkdir(parents=True, exist_ok=True)
    if include_nested_cpu_stat:
        (nested_dir / "cpu.stat").write_text(
            f"usage_usec {usage_usec}\n"
            "user_usec 5000\n"
            "system_usec 1000\n"
            "nr_periods 50\n"
            f"nr_throttled {nr_throttled}\n"
            f"throttled_usec {throttled_usec}\n",
            encoding="utf-8",
        )

    pressure = proc_root / "pressure"
    pressure.mkdir(parents=True, exist_ok=True)
    (pressure / "cpu").write_text(
        f"some avg10=0.10 avg60=0.05 avg300=0.01 total={psi_cpu_some}\n",
        encoding="utf-8",
    )
    (pressure / "io").write_text(
        f"some avg10=0.00 avg60=0.00 avg300=0.00 total={psi_io_some}\n"
        f"full avg10=0.00 avg60=0.00 avg300=0.00 total={psi_io_full}\n",
        encoding="utf-8",
    )
    (pressure / "memory").write_text(
        f"some avg10=0.00 avg60=0.00 avg300=0.00 total={psi_mem_some}\n"
        f"full avg10=0.00 avg60=0.00 avg300=0.00 total={psi_mem_full}\n",
        encoding="utf-8",
    )
    # Include guest and guest_nice (columns 9 & 10) to prove they are not double-counted.
    (proc_root / "stat").write_text(
        f"cpu  {total_other_ticks} 0 0 0 0 0 0 {steal_ticks} 500 250\ncpu0 100 0 0 0 0 0 0 1 0 0\n",
        encoding="utf-8",
    )
    (proc_root / "loadavg").write_text(f"{loadavg}\n", encoding="utf-8")


def test_service_scoped_cgroup_v2_reads_nested_slice_not_root(tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    cgroup_root = tmp_path / "cgroup"
    nested = "/system.slice/actions.runner.service/job-42.scope"

    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=4242,
        cgroup_rel_path=nested,
        usage_usec=100_000,
        nr_throttled=1,
        throttled_usec=5_000,
        psi_cpu_some=10_000,
        psi_io_some=2_000,
        psi_io_full=500,
        psi_mem_some=100,
        psi_mem_full=0,
        steal_ticks=10,
        total_other_ticks=990,
        loadavg="0.50 0.40 0.30 1/100 4242",
    )
    before = sample_host_telemetry(4242, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100)

    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=4242,
        cgroup_rel_path=nested,
        usage_usec=650_000,
        nr_throttled=4,
        throttled_usec=29_000,
        psi_cpu_some=28_500,
        psi_io_some=5_500,
        psi_io_full=1_200,
        psi_mem_some=100,
        psi_mem_full=0,
        steal_ticks=25,
        total_other_ticks=1_475,
        loadavg="1.25 0.65 0.35 2/100 4243",
    )
    after = sample_host_telemetry(4242, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100)

    delta = diff_host_telemetry(before, after)
    assert delta["schema"] == "host-contention-telemetry/v1"
    assert delta["cgroup_v2"] == {
        "available": True,
        "path": nested,
        "usage_usec_delta": 550_000,
        "nr_throttled_delta": 3,
        "throttled_usec_delta": 24_000,
    }
    assert delta["psi"] == {
        "available": True,
        "cpu": {"some_total_usec_delta": 18_500, "full_total_usec_delta": None},
        "io": {"some_total_usec_delta": 3_500, "full_total_usec_delta": 700},
        "memory": {"some_total_usec_delta": 0, "full_total_usec_delta": 0},
    }
    # steal_delta = 15, total_delta = (1475 + 25) - (990 + 10) = 500 => 3.0%, 150.0 ms at 100 Hz
    assert delta["cpu_stat"] == {
        "available": True,
        "steal_ticks_delta": 15,
        "total_ticks_delta": 500,
        "steal_pct": 3.0,
        "steal_ms_approx": 150.0,
    }
    assert delta["loadavg"] == {
        "before": [0.5, 0.4, 0.3],
        "after": [1.25, 0.65, 0.35],
    }

    brief = format_contention_brief(delta)
    assert brief is not None
    assert "steal=3% (15 ticks)" in brief
    assert "cgroup_throttled=3 (24.0ms)" in brief
    assert "psi_cpu_some=18.5ms" in brief
    assert "load1=1.25" in brief


def test_nested_cgroup_never_falls_back_to_root_when_service_stat_is_absent(tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    cgroup_root = tmp_path / "cgroup"
    nested = "/system.slice/missing-stat.service"

    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=9001,
        cgroup_rel_path=nested,
        usage_usec=1,
        nr_throttled=0,
        throttled_usec=0,
        include_nested_cpu_stat=False,
    )

    stat, error = read_service_cgroup_cpu_stat(9001, proc_root=proc_root, cgroup_root=cgroup_root)
    assert stat is None
    assert error == f"cgroup-cpu-stat-unavailable:{nested}"


def test_cgroup_path_parser_and_traversal_guard(tmp_path: Path) -> None:
    hybrid = "12:memory:/legacy\n0::/user.slice/user-1000.slice/session-2.scope\n"
    assert parse_proc_cgroup_v2_path(hybrid) == "/user.slice/user-1000.slice/session-2.scope"
    assert parse_proc_cgroup_v2_path("1:name=systemd:/only-v1\n") is None

    cgroup_root = tmp_path / "cgroup"
    cgroup_root.mkdir()
    assert resolve_service_cgroup_dir(cgroup_root, "/../etc") is None
    assert resolve_service_cgroup_dir(cgroup_root, "relative/path") is None
    assert resolve_service_cgroup_dir(cgroup_root, "/") == cgroup_root.resolve()


def test_graceful_unavailable_fallback_when_proc_and_cgroup_do_not_exist(tmp_path: Path) -> None:
    missing_proc = tmp_path / "no-proc"
    missing_cgroup = tmp_path / "no-cgroup"

    before = sample_host_telemetry(123, proc_root=missing_proc, cgroup_root=missing_cgroup)
    after = sample_host_telemetry(123, proc_root=missing_proc, cgroup_root=missing_cgroup)
    delta = diff_host_telemetry(before, after)

    assert delta["cgroup_v2"]["available"] is False
    assert delta["cgroup_v2"]["usage_usec_delta"] is None
    assert delta["psi"]["available"] is False
    assert delta["psi"]["cpu"] == {"some_total_usec_delta": None, "full_total_usec_delta": None}
    assert delta["cpu_stat"] == {
        "available": False,
        "steal_ticks_delta": None,
        "total_ticks_delta": None,
        "steal_pct": None,
        "steal_ms_approx": None,
    }
    assert delta["loadavg"] == {"before": None, "after": None}
    assert format_contention_brief(delta) is None


def test_snapshot_dict_roundtrip_and_parsers(tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    cgroup_root = tmp_path / "cgroup"
    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=77,
        cgroup_rel_path="/system.slice/demo.service",
        usage_usec=1234,
        nr_throttled=0,
        throttled_usec=0,
    )
    sample = sample_host_telemetry(77, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100)
    restored = HostTelemetrySample.from_dict(sample.to_dict())
    assert restored == sample

    assert (
        parse_psi_pressure("some avg10=1.0 total=42\nfull avg10=0.5 total=17\n").full_total_usec
        == 17
    )
    assert parse_proc_stat_cpu("cpu  10 20 30 40 5 1 2 7\n") is not None
    assert parse_proc_stat_cpu("cpu  10 20 30\n") is None


def test_cgroup_nul_byte_and_edge_deltas_degrade_safely(tmp_path: Path) -> None:
    cgroup_root = tmp_path / "cgroup"
    cgroup_root.mkdir()
    # Embedded NUL byte must return None cleanly without raising ValueError in Path.resolve().
    assert resolve_service_cgroup_dir(cgroup_root, "/system.slice/bad\x00service") is None

    proc_root = tmp_path / "proc"
    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=500,
        cgroup_rel_path="/system.slice/slice-a.service",
        usage_usec=10_000,
        nr_throttled=5,
        throttled_usec=5_000,
        psi_cpu_some=500,
        steal_ticks=10,
        total_other_ticks=990,
    )
    before = sample_host_telemetry(500, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100)

    # Same cgroup, zero total tick delta, and counter reset (after < before) on usage/psi.
    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=500,
        cgroup_rel_path="/system.slice/slice-a.service",
        usage_usec=2_000,
        nr_throttled=2,
        throttled_usec=1_000,
        psi_cpu_some=100,
        steal_ticks=10,
        total_other_ticks=990,
    )
    after_reset = sample_host_telemetry(
        500, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100
    )
    reset_delta = diff_host_telemetry(before, after_reset)
    assert reset_delta["cgroup_v2"]["usage_usec_delta"] is None
    assert reset_delta["cgroup_v2"]["nr_throttled_delta"] is None
    assert reset_delta["cgroup_v2"]["throttled_usec_delta"] is None
    assert reset_delta["psi"]["cpu"]["some_total_usec_delta"] is None
    assert reset_delta["cpu_stat"]["total_ticks_delta"] == 0
    assert reset_delta["cpu_stat"]["steal_pct"] is None

    # Cgroup path change between before and after must mark cgroup_v2 unavailable.
    _write_fake_linux_proc(
        proc_root,
        cgroup_root,
        pid=500,
        cgroup_rel_path="/system.slice/slice-b.service",
        usage_usec=20_000,
        nr_throttled=6,
        throttled_usec=6_000,
    )
    after_moved = sample_host_telemetry(
        500, proc_root=proc_root, cgroup_root=cgroup_root, clk_tck=100
    )
    moved_delta = diff_host_telemetry(before, after_moved)
    assert moved_delta["cgroup_v2"]["available"] is False
    assert moved_delta["cgroup_v2"]["reason"] == "cgroup-path-changed"
    assert moved_delta["cgroup_v2"]["usage_usec_delta"] is None
