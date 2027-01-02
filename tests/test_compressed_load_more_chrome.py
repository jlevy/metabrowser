"""Headless Chrome test for compressed Load more error recovery (A1) and header size discovery (A10)."""

from __future__ import annotations

import base64
import json
import os
import random
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from metabrowser.cli.http_readiness import wait_for_http_ok_then
from metabrowser.gz_io import compress_zstd
from metabrowser.settings import TEXT_PREVIEW_CHUNK_BYTES
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "compressed-load-more-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

BANNER_BUDGET_S = 30.0
SERVING_BUDGET_S = 15.0
SESSION_TIMEOUT_S = 90
SERVER_STOP_S = 5.0
LIFECYCLE_S = (
    BANNER_BUDGET_S
    + SERVING_BUDGET_S
    + SESSION_TIMEOUT_S
    + GROUP_STOP_S
    + 2 * SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _stop(server: subprocess.Popen[str]) -> None:
    assert server.stdin is not None
    server.stdin.close()
    try:
        server.wait(timeout=SERVER_STOP_S)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=SERVER_STOP_S)


def _stage_fixtures(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    # 1. Valid first frame slightly larger than TEXT_PREVIEW_CHUNK_BYTES (2 MiB) so the initial
    #    preview succeeds with has_more=True, followed by a truncated/corrupt second zstd frame
    #    that Load more hits when reading past the initial window.
    rng = random.Random(42)
    # Pseudo-random base64 lines so the compressed file exceeds 512 KiB on disk (skipping
    # the initial speculative exact-size tail probe) while keeping valid UTF-8 text.
    chunks: list[bytes] = [b"PREFIX-LINE-000000\n"]
    total = len(chunks[0])
    while total < TEXT_PREVIEW_CHUNK_BYTES + 4096:
        line = base64.b64encode(rng.randbytes(48)) + b"\n"
        chunks.append(line)
        total += len(line)
    frame1 = compress_zstd(b"".join(chunks))
    damaged_frame2 = compress_zstd(b"second-frame-line\n" * 400)[:-16]
    (root / "damaged_tail.txt.zst").write_bytes(frame1 + damaged_frame2)

    # 2. Complete valid compressed file (~2.7 MiB uncompressed, >512 KiB compressed on disk)
    #    so initial open omits size_uncompressed and a single Load more click reaches EOF.
    tail_chunks: list[bytes] = []
    tail_total = 0
    while tail_total < 700_000:
        line = base64.b64encode(rng.randbytes(48)) + b"\n"
        tail_chunks.append(line)
        tail_total += len(line)
    tail_chunks.append(b"END-OF-COMPRESSED-FILE\n")
    (root / "complete_two_chunks.txt.zst").write_bytes(
        compress_zstd(b"".join(chunks) + b"".join(tail_chunks))
    )


def _await_banner(server: subprocess.Popen[str], log: Path) -> int:
    import time

    deadline = time.monotonic() + BANNER_BUDGET_S
    while time.monotonic() < deadline:
        if match := _SERVING_LINE.search(log.read_text(encoding="utf-8", errors="replace")):
            return int(match.group(1))
        if server.poll() is not None:
            pytest.fail(f"the server exited before its banner: {log.read_text()[-2000:]!r}")
        time.sleep(0.05)
    pytest.fail(f"no banner within {BANNER_BUDGET_S:g} s: {log.read_text()[-2000:]!r}")


def _await_serving(server: subprocess.Popen[str], port: int, log: Path) -> None:
    outcome: list[str] = []
    wait_for_http_ok_then(
        "127.0.0.1",
        port,
        f"http://127.0.0.1:{port}/view/",
        on_ready=lambda: outcome.append("ready"),
        on_error=outcome.append,
        is_cancelled=lambda: server.poll() is not None,
        timeout_s=SERVING_BUDGET_S,
    )
    if outcome != ["ready"]:
        pytest.fail(f"the server did not serve: {outcome} {log.read_text()[-2000:]!r}")


def test_compressed_load_more_error_and_eof_header_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    node = require_node()
    root = tmp_path / "served"
    _stage_fixtures(root)
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["METABROWSER_CACHE_DIR"] = str(tmp_path / "cache")
    env["METABROWSER_CONFIG_DIR"] = str(tmp_path / "config")
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [
                str(_METAB),
                "serve",
                str(root),
                "--no-open",
                "--port",
                str(_free_port()),
                "--exit-on-eof",
            ],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            start_new_session=True,
        )
    try:
        port = _await_banner(server, log)
        _await_serving(server, port, log)
        result = run_in_own_group(
            [str(node), str(SESSION), f"http://127.0.0.1:{port}"],
            timeout_s=SESSION_TIMEOUT_S,
            env={**os.environ, "CHROME_BIN": str(chrome), "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop(server)
    if result.timed_out:
        pytest.fail(f"Chrome session timed out after {SESSION_TIMEOUT_S} s:\n{result.stderr}")
    assert result.returncode == 0, (
        f"Chrome session failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}\n"
        f"server log:\n{log.read_text(encoding='utf-8', errors='replace')}"
    )
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["checks"] >= 10
