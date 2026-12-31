"""Headless Chrome end-to-end test for fontset switching, local blobs, and live YAML reload."""

from __future__ import annotations

import hashlib
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from metabrowser.fonts import WOFF2_MAGIC, load_builtin_fontset, load_builtin_fontset_text
from metabrowser.fonts.cache import (
    _dump_manifest_yaml,
    installed_fontset_path,
    write_font_cache_file,
)
from metabrowser.fonts.schema import FontsetManifest, ResolvedFontFace
from metabrowser.home import CACHEDIR_TAG_CONTENT, CACHEDIR_TAG_PATH
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "fonts-live-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
RUN_BUDGET_S = 60
SERVER_START_TIMEOUT_S = 20
SERVER_TERM_S = 5
SERVER_KILL_S = 2
LIFECYCLE_S = (
    SERVER_START_TIMEOUT_S
    + RUN_BUDGET_S
    + GROUP_STOP_S
    + SERVER_TERM_S
    + SERVER_KILL_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _kpress_role_woff2(role: str) -> bytes:
    """Return a real local WOFF2 binary shipped by KPress so Chrome decodes & measures fonts offline."""
    import kpress

    fonts_dir = Path(kpress.__file__).resolve().parent / "format" / "static" / "fonts"
    filename = {
        "sans": "source-sans-3-latin-wght-normal.woff2",
        "serif": "pt-serif-latin-400-normal.woff2",
        "mono": "planetaire-mono-text-latin-400-normal.woff2",
    }[role]
    data = (fonts_dir / filename).read_bytes()
    assert data.startswith(WOFF2_MAGIC)
    return data


def _seed_cached_fontset(cache_dir: Path, fontset_id: str) -> Path:
    fs = load_builtin_fontset(fontset_id)
    write_font_cache_file(cache_dir, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
    faces: list[ResolvedFontFace] = []
    for role in ("sans", "serif", "mono"):
        if not fs.roles.by_name(role).has_remote_sources:
            continue
        raw = _kpress_role_woff2(role)
        digest = hashlib.sha256(raw).hexdigest()
        write_font_cache_file(cache_dir, f"fonts/blobs/{digest}.woff2", raw)
        faces.append(
            ResolvedFontFace(
                role=role,
                weight="200 900",
                style="normal",
                unicode_range="U+0000-00FF",
                sha256=digest,
                size_bytes=len(raw),
                source_url=f"https://fonts.gstatic.com/{fontset_id}-{role}.woff2",
            )
        )
    manifest = FontsetManifest(
        fontset_id=fontset_id,
        sources_digest=fs.sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=faces,
    )
    write_font_cache_file(
        cache_dir,
        f"fonts/manifests/{fontset_id}.yml",
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )
    inst = installed_fontset_path(cache_dir, fontset_id)
    write_font_cache_file(
        cache_dir,
        f"fonts/installed/{fontset_id}.fontset.yml",
        load_builtin_fontset_text(fontset_id).encode("utf-8"),
    )
    return inst


@contextmanager
def _serving(command: list[str], env: dict[str, str], deadline: float) -> Generator[str]:
    proc = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env
    )
    try:
        assert proc.stdout is not None
        found: list[str] = []
        said: list[str] = []

        def read() -> None:
            for line in proc.stdout or ():
                said.append(line)
                if match := re.search(r"Serving .* at (http://127\.0\.0\.1:\d+)/", line):
                    found.append(match.group(1))

        threading.Thread(target=read, daemon=True).start()
        while not found and time.monotonic() < deadline and proc.poll() is None:
            time.sleep(0.05)
        assert found, f"server failed to start: {''.join(said)[-2000:]}"
        yield found[0]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=SERVER_TERM_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=SERVER_KILL_S)


@pytest.mark.chrome
def test_fontset_menu_switching_local_blobs_and_live_yaml_reload_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    served = tmp_path / "served"
    served.mkdir()
    (served / "doc.md").write_text(
        "# Heading\n\n"
        "### Section with `parseTokens()`\n\n"
        "##### Bold Heading with `boldCode()`\n\n"
        "**Comparing Python `flock`-free locks too?** Inline math $E = mc^2$ and `code`.\n\n"
        "| Metric | Formula |\n"
        "| --- | --- |\n"
        "| Norm | $x^2 + \\alpha_0$ |\n",
        encoding="utf-8",
    )
    cache_dir = tmp_path / "cache"
    config_dir = tmp_path / "config"
    cache_dir.mkdir(mode=0o700)
    config_dir.mkdir(mode=0o700)

    _seed_cached_fontset(cache_dir, "kpress")
    _seed_cached_fontset(cache_dir, "public")
    noto_yaml = _seed_cached_fontset(cache_dir, "noto")

    command = [
        str(_METAB),
        "serve",
        str(served),
        "--no-open",
        "--port",
        str(_free_port()),
        "--cache-dir",
        str(cache_dir),
        "--config-dir",
        str(config_dir),
    ]
    env = {**os.environ, "METABROWSER_LOG_LEVEL": "WARNING"}
    with _serving(command, env, time.monotonic() + SERVER_START_TIMEOUT_S) as base:
        result = run_in_own_group(
            [require_node(), str(SESSION), base, str(noto_yaml)],
            timeout_s=RUN_BUDGET_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    assert not result.timed_out, result.stderr or result.stdout
    assert result.returncode == 0, result.stderr or result.stdout
    assert "fonts live Chrome: all checks passed" in result.stdout
