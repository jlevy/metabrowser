"""Tests for shared CLI tool installation helpers and bounded plugin subprocess runners."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from metabrowser.plugin_api import (
    ToolExecutionError,
    run_bounded_tool,
    stream_bounded_tool_lines,
)
from metabrowser.tool_install import (
    CliToolStatusCache,
    Remedy,
    format_tool_location,
    install_method,
    parse_release_tuple,
    version_below_minimum,
)


def test_install_method_detects_cargo_and_uv_tool(tmp_path: Path) -> None:
    cargo_bin = tmp_path / ".cargo" / "bin" / "fdu"
    cargo_bin.parent.mkdir(parents=True)
    cargo_bin.write_text("", encoding="utf-8")
    assert install_method(str(cargo_bin)) == "cargo"

    uv_env = tmp_path / "uv" / "tools" / "fdu"
    uv_bin = uv_env / "bin" / "fdu"
    uv_bin.parent.mkdir(parents=True)
    uv_bin.write_text("", encoding="utf-8")
    (uv_env / "uv-receipt.toml").write_text("[tool]\n", encoding="utf-8")
    symlink = tmp_path / "local-bin" / "fdu"
    symlink.parent.mkdir(parents=True)
    symlink.symlink_to(uv_bin)
    assert install_method(str(symlink)) == "uv_tool"

    custom = tmp_path / "custom" / "fdu"
    custom.parent.mkdir(parents=True)
    custom.write_text("", encoding="utf-8")
    assert install_method(str(custom)) == "other"


def test_semver_helpers_and_location_formatting() -> None:
    assert parse_release_tuple("0.8.1") == (0, 8, 1)
    assert parse_release_tuple("2.81") == (2, 81, 0)
    assert parse_release_tuple("0.8.1-beta.1") == (0, 8, 1)
    assert parse_release_tuple("unknown") is None
    assert parse_release_tuple(None) is None

    assert version_below_minimum("0.7.9", (0, 8, 0)) is True
    assert version_below_minimum("0.8.0", (0, 8, 0)) is False
    assert version_below_minimum("0.8.1", (0, 8, 0)) is False
    assert version_below_minimum(None, (0, 8, 0)) is False
    assert version_below_minimum("dev", (0, 8, 0)) is False

    assert format_tool_location(None, None, "0.8.0") == "not found on PATH"
    assert (
        format_tool_location("/usr/local/bin/fdu", "0.8.1", "0.8.0")
        == "/usr/local/bin/fdu (version 0.8.1; needs 0.8.0 or later)"
    )
    assert (
        format_tool_location("/usr/local/bin/fdu", None, "0.8.0")
        == "/usr/local/bin/fdu (version unknown; needs 0.8.0 or later)"
    )
    assert Remedy("Install fdu.", command="uv tool install fdu").to_json() == {
        "text": "Install fdu.",
        "command": "uv tool install fdu",
        "url": None,
    }


def test_cli_tool_status_cache_single_flight_and_forget() -> None:
    async def _exercise() -> None:
        cache: CliToolStatusCache[int] = CliToolStatusCache(ttl_s=60.0)
        calls = 0
        gate = asyncio.Event()

        async def _probe() -> int:
            nonlocal calls
            calls += 1
            await gate.wait()
            return calls

        t1 = asyncio.create_task(cache.get_or_run(("k",), _probe))
        t2 = asyncio.create_task(cache.get_or_run(("k",), _probe))
        await asyncio.sleep(0)
        gate.set()
        r1, r2 = await asyncio.gather(t1, t2)
        assert (r1, r2) == (1, 1)
        assert calls == 1
        assert cache.kept(("k",)) == 1
        assert cache.kept(("other",)) is None

        # Cached hit does not re-run.
        assert await cache.get_or_run(("k",), _probe) == 1
        assert calls == 1

        # Forget forces a fresh run.
        cache.forget()
        assert cache.kept(("k",)) is None
        assert await cache.get_or_run(("k",), _probe) == 2
        assert calls == 2

    asyncio.run(_exercise())


def test_run_bounded_tool_captures_output_and_enforces_bounds() -> None:
    async def _exercise() -> None:
        res = await run_bounded_tool(
            [
                sys.executable,
                "-c",
                "import os, sys; print(os.environ.get('NO_COLOR')); sys.exit(2)",
            ],
            timeout_s=5.0,
            max_stdout_bytes=1024,
        )
        assert res.returncode == 2
        assert res.stdout.strip() == b"1"

        with pytest.raises(ToolExecutionError) as missing_exc:
            await run_bounded_tool(
                ["/no/such/binary/metabrowser-test-xyz"],
                timeout_s=5.0,
                max_stdout_bytes=1024,
            )
        assert missing_exc.value.code == "tool_missing"

        with pytest.raises(ToolExecutionError) as timeout_exc:
            await run_bounded_tool(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                timeout_s=0.1,
                max_stdout_bytes=1024,
            )
        assert timeout_exc.value.code == "tool_timeout"

        with pytest.raises(ToolExecutionError) as limit_exc:
            await run_bounded_tool(
                [sys.executable, "-c", "print('x' * 5000)"],
                timeout_s=5.0,
                max_stdout_bytes=256,
            )
        assert limit_exc.value.code == "tool_output_limit"

    asyncio.run(_exercise())


def test_stream_bounded_tool_lines_handles_long_lines_and_bounds() -> None:
    async def _exercise() -> None:
        # Exceeds asyncio StreamReader's default 64 KiB readline limit.
        seen: list[bytes] = []
        rc, _stderr = await stream_bounded_tool_lines(
            [
                sys.executable,
                "-c",
                "import sys; sys.stdout.write('a' * 90000 + '\\nline2\\n'); sys.stdout.flush()",
            ],
            on_line=seen.append,
            timeout_s=5.0,
            max_lines=10,
            max_line_bytes=128 * 1024,
            max_total_bytes=256 * 1024,
        )
        assert rc == 0
        assert len(seen) == 2
        assert len(seen[0]) == 90000
        assert seen[1] == b"line2"

        # Exceeding max_lines aborts with tool_output_limit.
        seen_limited: list[bytes] = []
        with pytest.raises(ToolExecutionError) as line_cap:
            await stream_bounded_tool_lines(
                [sys.executable, "-c", "for i in range(20): print(i)"],
                on_line=seen_limited.append,
                timeout_s=5.0,
                max_lines=5,
            )
        assert line_cap.value.code == "tool_output_limit"
        assert len(seen_limited) == 5

        # Timeout aborts and reaps cleanly.
        with pytest.raises(ToolExecutionError) as timeout_exc:
            await stream_bounded_tool_lines(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                on_line=lambda _line: None,
                timeout_s=0.1,
                max_lines=10,
            )
        assert timeout_exc.value.code == "tool_timeout"

    asyncio.run(_exercise())
