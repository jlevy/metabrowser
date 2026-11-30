"""Measure how fast a large tree becomes usable, and stays usable.

The costs that matter here are not visible from a single timing. Opening a
large folder is fast or slow depending on *when* you ask: the walker is still
crawling, the aggregate cache is still filling, and background scan work and
foreground requests take CPU from each other under the GIL. A mean hides all
of that. So this harness reports the shape of each cost rather than one
number, and separates the paths that only look alike:

* A cold scan with nothing attached is discovery throughput alone. It is not the
  number a reader experiences, and it is not the number that regressed
  historically -- a client polling during the crawl slows the crawl down.
* A settled rollup has three distinct paths -- a real aggregation, a retained
  body served without one, and a ``304`` revalidation -- and only one of them
  costs anything. Averaging them together reports a cache hit rate, not a
  latency. The aggregated row is where the rollup's cost at corpus size is
  defended: the test suite asserts what a rollup returns, how much it emits and
  how much of the index it reads, and no elapsed time, which on a shared runner
  measures the runner.
* A tree request at the root and at a subtree are different requests. Reporting
  them against response size is what makes a cost proportional to the index
  visible as one, instead of looking like a large response.

Every phase writes JSON so two runs can be diffed. Pass ``--label`` to name a
run (a branch, a commit, "before"), ``--json`` to write it somewhere, and
``--baseline`` to print the comparison directly.

The client half -- request coalescing and validator behavior as the browser
actually experiences them -- is not visible from here. ``--browser-probe``
prints the in-page probe, ``devtools/bench-browser-probe.js``: load it in an open
folder view and call ``await metabrowser.bench.run({clients: 8})``. It reads the
``Server-Timing`` header every non-streaming route emits, because a request count
cannot tell a shared computation from a repeated one, and reports per query shape whether
validators work and what simultaneous clients cost.

Usage::

    uv --config-file uv.toml run --frozen python -m devtools.bench_serving \\
        --files 100000 --provider python --label before --json bench-before.json

    uv --config-file uv.toml run --frozen python -m devtools.bench_serving \\
        --files 100000 --provider python --label after --baseline bench-before.json

Run the two on the same machine and the same corpus size; the absolute numbers
move a lot with the filesystem and the page cache, and only the comparison
carries over. A corpus is reused when it already matches ``--files``, and the
corpus, server logs, and result JSON stay in ``.bench/``. Pass ``--metab`` on both
sides to compare installed artifacts: the harness resolves the console script and
records its ``--version`` output, so ``PATH`` order cannot change the build under
test. Record the comparison in the pull request of any change to the walker, the
derived index state, or the delivery layer.

The corpus generators here are also what the load-time loop and the release
comparison run on, which is easy to miss because that loop is otherwise a
separate tool. ``build_project_corpus`` is the one they use: it copies the
``node_modules`` that ``package-lock.json`` produces and the ``.venv`` that
``uv.lock`` produces rather than approximating a tree, so one commit and one
pair of locks give one tree. To build it without running a benchmark, see
"Building the corpus" in ``explorations/performance-loop/README.md``.
"""

from __future__ import annotations

import argparse
import ast
import configparser
import hashlib
import json
import os
import random
import re
import shutil
import socket
import statistics
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, cast

from metabrowser.inventory_engine.selection import DEFAULT_INVENTORY_PROVIDER, InventoryProvider

REPO = Path(__file__).resolve().parent.parent
PROBE_PATH = Path(__file__).resolve().parent / "bench-browser-probe.js"
# The `--provider` choices: every provider this checkout knows, so registering one in the
# enum registers it here.
INVENTORY_PROVIDERS = tuple(provider.value for provider in InventoryProvider)
INVENTORY_CONTRACT = "inventory-provider-v1"

# The bounds the folder Overview actually asks for. Measuring a shape the
# browser never requests would report a cost no reader pays.
OVERVIEW_QUERY = "path=&depth=0&top=0&ext_top=0&filename_top=20&remaining_top=20&ext_rank=dual"
TREEMAP_QUERY = "path=&depth=3"

# Extensions spread across the file-type registry's families, so the rollup's
# classification pass does representative work rather than tallying one type.
CORPUS_EXTS = (
    ".py", ".js", ".ts", ".md", ".json", ".txt", ".yaml", ".css", ".html",
    ".go", ".rs", ".java", ".c", ".h", ".sh", ".toml", ".csv", ".log", ".png", ".bin",
)  # fmt: skip

# Long enough that a slow machine still converges, short enough that a run
# that never will reports so instead of hanging. A scan that hits this is
# itself the finding, so it is recorded rather than raised.
SCAN_TIMEOUT_S = 600.0
# A selected build must identify itself promptly; otherwise the benchmark cannot
# establish which artifact produced its results.
BUILD_VERSION_TIMEOUT_S = 10.0

# The banner metab prints once it is listening, which also reports the port it
# settled on -- it picks another when the requested one is busy, so parsing
# this is more reliable than assuming the port we asked for.
_BANNER_RE = re.compile(r"http://(?P<host>[^:/]+):(?P<port>\d+)/view/")
# How often a phase asks whether discovery has ended. The answer is the host's own
# record (`DiscoveryRecord` in `inventory_engine/coordinator.py`), which
# `/_debug/inventory` reports with the time discovery took, so the interval decides
# only how soon the harness notices, never the time it records, and the record means
# the same for every provider. Each poll is one constant-work diagnostics read. On the
# 100,000-file `build_corpus` tree (Linux x86_64, 4 CPUs, 2026-11-17) one took a median
# 3.9 ms of wall time while discovery ran and 0.9 ms after it, so polling at this
# interval holds the server for under 2% of a scan; the record timed that discovery at
# 3,272 ms, against the 3,271 ms the Python provider logged for its own walk.
DISCOVERY_POLL_S = 0.25


def _cpu_seconds(value: str) -> float | None:
    """Parse the portable ``ps time`` shape into elapsed CPU seconds."""

    try:
        day_text, clock = value.split("-", 1) if "-" in value else ("0", value)
        clock_parts = clock.split(":")
        parts = [int(part) for part in clock_parts[:-1]]
        seconds = float(clock_parts[-1])
        if len(parts) == 2:
            hours, minutes = parts
        elif len(parts) == 1:
            hours, minutes = 0, parts[0]
        else:
            return None
        return int(day_text) * 86_400 + hours * 3_600 + minutes * 60 + seconds
    except (IndexError, ValueError):
        return None


@dataclass
class Timing:
    """One latency sample set, reported as a distribution rather than a mean."""

    samples: list[float] = field(default_factory=list)

    def add(self, ms: float) -> None:
        self.samples.append(ms)

    def summary(self) -> dict[str, Any]:
        if not self.samples:
            return {"n": 0}
        ordered = sorted(self.samples)
        return {
            "n": len(ordered),
            "p50": round(statistics.median(ordered), 1),
            "p95": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 1),
            "max": round(ordered[-1], 1),
        }


@dataclass(frozen=True)
class MetabBuild:
    """One resolved console script and the version it reports."""

    executable: Path
    version: str


@dataclass(frozen=True)
class WheelAttestation:
    """Proof that a resolved console script imports the bytes from one wheel."""

    wheel_sha256: str
    launcher_sha256: str
    environment_sha256: str


_INSTALLED_WHEEL_PROBE = """
import hashlib
import importlib.metadata
import json
import platform
import re
import sys

request = json.loads(sys.stdin.read())
distribution = importlib.metadata.distribution("metabrowser")
direct_url_text = distribution.read_text("direct_url.json")
direct_url = json.loads(direct_url_text) if direct_url_text else {}
files = {}
for relative in request["paths"]:
    path = distribution.locate_file(importlib.metadata.PackagePath(relative))
    if not path.is_file():
        files[relative] = None
        continue
    content = path.read_bytes()
    files[relative] = {"sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}

environment = []
for installed in importlib.metadata.distributions():
    name = installed.metadata.get("Name", "")
    normalized = re.sub(r"[-_.]+", "-", name).lower()
    if normalized == "metabrowser":
        continue
    record = installed.read_text("RECORD") or ""
    environment.append(
        [normalized, installed.version, hashlib.sha256(record.encode()).hexdigest()]
    )

print(json.dumps({
    "distribution_name": distribution.metadata.get("Name", ""),
    "distribution_version": distribution.version,
    "editable": bool(direct_url.get("dir_info", {}).get("editable")),
    "files": files,
    "package_files": sorted(
        entry.as_posix()
        for entry in (distribution.files or ())
        if entry.as_posix().startswith("metabrowser/")
        and "__pycache__" not in entry.parts
        and not entry.as_posix().endswith((".pyc", ".pyo"))
    ),
    "environment": {
        "python": sys.version,
        "implementation": platform.python_implementation(),
        "machine": platform.machine(),
        "distributions": sorted(environment),
    },
}))
"""


def _normalized_project_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _wheel_release_manifest(
    wheel: Path,
) -> tuple[str, str, str, dict[str, dict[str, Any]]]:
    """Return project, version, and exact installable bytes from one wheel."""

    try:
        with zipfile.ZipFile(wheel) as archive:
            names = [name for name in archive.namelist() if not name.endswith("/")]
            metadata_names = [name for name in names if name.endswith(".dist-info/METADATA")]
            record_names = [name for name in names if name.endswith(".dist-info/RECORD")]
            entry_point_names = [
                name for name in names if name.endswith(".dist-info/entry_points.txt")
            ]
            if len(metadata_names) != 1 or len(record_names) != 1 or len(entry_point_names) != 1:
                raise SystemExit(
                    "release artifact must contain one wheel metadata, RECORD, and entry points"
                )
            metadata = archive.read(metadata_names[0]).decode("utf-8")
            fields = {
                key.lower(): value.strip()
                for line in metadata.splitlines()
                if ":" in line
                for key, value in [line.split(":", 1)]
                if key.lower() in {"name", "version"}
            }
            project = fields.get("name", "")
            version = fields.get("version", "")
            if _normalized_project_name(project) != "metabrowser" or not version:
                raise SystemExit("release artifact is not a versioned Metabrowser wheel")
            entry_points = configparser.ConfigParser()
            entry_points.read_string(archive.read(entry_point_names[0]).decode("utf-8"))
            entry_point = entry_points.get("console_scripts", "metab", fallback="")
            if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", entry_point):
                raise SystemExit("release artifact has no supported `metab` console entry point")
            expected: dict[str, dict[str, Any]] = {}
            record_name = record_names[0]
            for name in names:
                if name == record_name:
                    continue
                content = archive.read(name)
                expected[name] = {
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "size": len(content),
                }
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise SystemExit(f"could not inspect release artifact {wheel}: {error}") from error
    return project, version, entry_point, expected


# What uv writes in place of a shebang when the interpreter's path cannot be one: longer
# than the 127 characters a kernel reads, or holding a space. `sh` runs the second line,
# which hands this file to the interpreter, and the interpreter reads the three lines as a
# string. The path is quoted for `sh`, and uv writes a single quote in it as `'"'"'`.
_WRAPPED_LAUNCHER: Final = re.compile(
    r"""#!/bin/sh\n'''exec' '((?:[^']|'"'"')+)' "\$0" "\$@"\n' '''\n"""
)
_SHELLS: Final = frozenset({"sh", "bash", "dash", "zsh"})


def split_console_launcher(source: bytes) -> tuple[Path, str] | None:
    """The interpreter a uv console script runs under, and the Python it gives it.

    A probe of what a build imports has to run in that interpreter, and the first line
    names it only when the path fits in a shebang. ``None`` when the first line is no
    shebang, when it names a relative or absent interpreter, and when it names a shell in
    any shape but the wrapped one above, which includes uv's ``--relocatable`` wrapper:
    a shell is an interpreter, and not one that can run the probe.
    """

    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        return None
    wrapped = _WRAPPED_LAUNCHER.match(text)
    if wrapped is not None:
        interpreter = Path(wrapped.group(1).replace("'\"'\"'", "'"))
        body = text[wrapped.end() :]
    else:
        first, _, body = text.partition("\n")
        if not first.startswith("#!"):
            return None
        interpreter = Path(first.removeprefix("#!"))
        if interpreter.name in _SHELLS:
            return None
    if not interpreter.is_absolute() or not interpreter.is_file():
        return None
    return interpreter, body


def _validate_console_launcher(body: str, entry_point: str) -> None:
    """Accept only the semantics of uv's generated POSIX console launcher."""

    module, function = entry_point.split(":", 1)
    template = f"""\
import sys
from {module} import {function}
if __name__ == "__main__":
    if sys.argv[0].endswith("-script.pyw"):
        sys.argv[0] = sys.argv[0][:-11]
    elif sys.argv[0].endswith(".exe"):
        sys.argv[0] = sys.argv[0][:-4]
    sys.exit({function}())
"""
    try:
        actual = ast.dump(ast.parse(body), include_attributes=False)
        expected = ast.dump(ast.parse(template), include_attributes=False)
    except SyntaxError as error:
        raise SystemExit(
            "external benchmark console script is not a valid Python launcher"
        ) from error
    if actual != expected:
        raise SystemExit(
            "external benchmark console script does not invoke the wheel's entry point"
        )


def attest_installed_wheel(build: MetabBuild, wheel: Path) -> WheelAttestation:
    """Verify that ``build`` imports every shipped byte from ``wheel`` exactly."""

    if not wheel.is_file():
        raise SystemExit(f"release artifact is not a file: {wheel}")
    project, version, entry_point, expected = _wheel_release_manifest(wheel)
    try:
        launcher = build.executable.read_bytes()
    except OSError as error:
        raise SystemExit("external benchmark requires a uv-installed console script") from error
    parts = split_console_launcher(launcher)
    if parts is None:
        raise SystemExit("external benchmark requires a uv-installed console script")
    interpreter, body = parts
    _validate_console_launcher(body, entry_point)
    try:
        result = subprocess.run(
            [str(interpreter), "-c", _INSTALLED_WHEEL_PROBE],
            input=json.dumps({"paths": sorted(expected)}),
            capture_output=True,
            text=True,
            timeout=BUILD_VERSION_TIMEOUT_S,
            check=False,
        )
        loaded: Any = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise SystemExit(f"could not attest installed Metabrowser distribution: {error}") from error
    if result.returncode != 0 or not isinstance(loaded, dict):
        detail = result.stderr.strip() or "invalid attestation response"
        raise SystemExit(f"could not attest installed Metabrowser distribution: {detail}")
    payload = cast("dict[str, Any]", loaded)
    if payload.get("editable") is True:
        raise SystemExit("external release evidence cannot use an editable Metabrowser install")
    if (
        _normalized_project_name(str(payload.get("distribution_name", "")))
        != _normalized_project_name(project)
        or payload.get("distribution_version") != version
        or build.version.split()[-1] != version
    ):
        raise SystemExit("installed Metabrowser version does not match the release artifact")
    installed = payload.get("files")
    if not isinstance(installed, dict):
        raise SystemExit("installed Metabrowser attestation did not report package files")
    installed_files = cast("dict[str, Any]", installed)
    mismatches = [name for name, facts in expected.items() if installed_files.get(name) != facts]
    if mismatches:
        sample = ", ".join(mismatches[:3])
        raise SystemExit(f"installed Metabrowser bytes do not match release artifact: {sample}")
    installed_package_files = payload.get("package_files")
    expected_package_files = sorted(name for name in expected if name.startswith("metabrowser/"))
    if installed_package_files != expected_package_files:
        raise SystemExit(
            "installed Metabrowser package contains files outside the release artifact"
        )
    environment = payload.get("environment")
    if not isinstance(environment, dict):
        raise SystemExit("installed Metabrowser attestation did not report its environment")

    environment_payload = cast("dict[str, Any]", environment)
    environment_bytes = json.dumps(
        environment_payload, sort_keys=True, separators=(",", ":")
    ).encode()
    return WheelAttestation(
        wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
        launcher_sha256=hashlib.sha256(launcher).hexdigest(),
        environment_sha256=hashlib.sha256(environment_bytes).hexdigest(),
    )


def resolve_metab_build(requested: str) -> MetabBuild:
    """Resolve and identify the exact Metabrowser executable under test."""
    resolved = shutil.which(requested)
    if resolved is None:
        raise SystemExit(f"metab executable is not runnable: {requested}")
    executable = Path(resolved).resolve()
    try:
        result = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            timeout=BUILD_VERSION_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"could not identify metab executable {requested}: {error}") from error
    output = (result.stdout or result.stderr).strip()
    if result.returncode != 0 or not output:
        raise SystemExit(
            f"metab executable did not report a version: {requested} (exit {result.returncode})"
        )
    return MetabBuild(executable=executable, version=output.splitlines()[-1])


def _http(
    url: str, etag: str | None = None, timeout: float = 120.0
) -> tuple[int, str | None, bytes, float]:
    """One request, returning ``(status, etag, body, elapsed_ms)``.

    Failures are returned rather than raised: a refused connection during
    startup is a measurement outcome, not an exception the caller wants.
    """
    headers = {"If-None-Match": etag} if etag else {}
    request = urllib.request.Request(url, headers=headers)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            elapsed_ms = (time.perf_counter() - started) * 1000
            return response.status, response.headers.get("ETag"), body, elapsed_ms
    except urllib.error.HTTPError as error:
        elapsed_ms = (time.perf_counter() - started) * 1000
        return error.code, error.headers.get("ETag"), error.read(), elapsed_ms
    except (urllib.error.URLError, OSError, TimeoutError):
        return 0, None, b"", (time.perf_counter() - started) * 1000


# ── Corpus ───────────────────────────────────────────────────


def build_corpus(root: Path, target_files: int) -> dict[str, Any]:
    """Create (or reuse) a synthetic tree of *target_files* files.

    Wide at the top and deep in one branch, because both shapes are load
    bearing: breadth is what level-order discovery has to get through before
    the nav tree is usable, and depth is what aggregate eviction walks. A
    marker file records the size, so rerunning at the same size reuses the
    tree instead of paying to rebuild it.
    """
    shape_version = 2
    marker = root / ".bench-corpus.json"
    if marker.is_file():
        try:
            existing: dict[str, Any] = json.loads(marker.read_text())
        except (OSError, ValueError):
            existing = {}
        if existing.get("files") == target_files and existing.get("shape") == shape_version:
            return existing

    if root.exists():
        shutil.rmtree(root)
    rng = random.Random(1234)

    directories: list[Path] = []
    for top in range(12):
        for mid in range(10):
            for leaf in range(8):
                directories.append(root / f"top{top:02d}" / f"mid{mid:02d}" / f"leaf{leaf:02d}")
    deep = root
    for level in range(12):
        deep = deep / f"deep{level:02d}"
        directories.append(deep)
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)

    # The default corpus path is under this repository's ignored ``.bench``
    # directory. Establish an independent Git boundary so the synthetic files are
    # tracked inputs rather than inheriting that outer ignore rule; otherwise the
    # Quick File catalog is correctly empty and cannot measure catalog delivery.
    (root / ".git").mkdir()
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")

    made = 0
    per_directory = target_files // len(directories) + 1
    for directory in directories:
        for index in range(per_directory):
            if made >= target_files:
                break
            path = directory / f"file{index:04d}{rng.choice(CORPUS_EXTS)}"
            path.write_bytes(b"x" * rng.choice((64, 256, 1024, 4096, 16384)))
            made += 1
        if made >= target_files:
            break

    info: dict[str, Any] = {
        "files": made,
        "shape": shape_version,
        "dirs": len(directories),
        "ignored_files": 0,
        "path": str(root),
    }
    marker.write_text(json.dumps(info))
    return info


# ── Server lifecycle ─────────────────────────────────────────


class Server:
    """A ``metab`` subprocess, with its log tailed for the facts only it knows."""

    def __init__(
        self,
        root: Path,
        log_path: Path,
        build: MetabBuild,
        *,
        provider: str,
        state_root: Path | None = None,
    ) -> None:
        self._state_root = state_root
        self._root = root
        self._log_path = log_path
        self._build = build
        self._provider = provider
        self._process: subprocess.Popen[bytes] | None = None
        self._peak_rss_kb: int | None = None
        self.base_url = ""

    def __enter__(self) -> Server:
        # metab rejects port 0, so ask the kernel for a free one and hand over
        # the number. Another process can still take it in between; metab
        # falls forward to the next free port when that happens, which is why
        # the banner below is the authority on where it actually bound.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with self._log_path.open("wb") as handle:
            environment = os.environ.copy()
            if self._state_root is not None:
                for name in ("CACHE", "CONFIG", "STATE"):
                    environment[f"METABROWSER_{name}_DIR"] = str(self._state_root / name.lower())
            environment["METABROWSER_INVENTORY_PROVIDER"] = self._provider
            # `/_debug/inventory` reports the provider, its work, and the discovery
            # record every phase reads.
            environment["METABROWSER_DEBUG"] = "1"
            # A benchmark's server is not an open: it stays out of the recent targets,
            # and the record stays out of the startup it times.
            environment["METABROWSER_RECORD_RECENT"] = "0"
            # Fast scans report completion at DEBUG. Waiting for an INFO-only
            # transcript otherwise turns a finished small scan into a 600s timeout.
            environment["METABROWSER_LOG_LEVEL"] = "DEBUG"
            self._process = subprocess.Popen(
                [
                    str(self._build.executable),
                    str(self._root),
                    "--no-open",
                    "--port",
                    str(port),
                ],
                stdout=handle,
                stderr=subprocess.STDOUT,
                cwd=REPO,
                env=environment,
            )
        deadline = time.time() + 60
        while time.time() < deadline:
            match = _BANNER_RE.search(self._log_text())
            if match is not None:
                self.base_url = f"http://{match['host']}:{match['port']}"
                # The banner prints before the first request is served, so
                # wait for the socket to actually answer.
                for _ in range(200):
                    if _http(f"{self.base_url}/api/rollup?{OVERVIEW_QUERY}", timeout=5)[0] == 200:
                        return self
                    time.sleep(0.05)
            if self._process.poll() is not None:
                raise SystemExit(f"metab exited during startup; see {self._log_path}")
            time.sleep(0.05)
        raise SystemExit(f"metab did not start within 60s; see {self._log_path}")

    def __exit__(self, *_exc: object) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()

    def _log_text(self) -> str:
        try:
            return self._log_path.read_text(errors="replace")
        except OSError:
            return ""

    def walk_result(self) -> dict[str, Any] | None:
        """The host's record of discovery, or None while discovery runs.

        ``walk_ms`` runs from the provider's ``open()`` returning to the first state
        past discovery, and ``open_ms`` is the ``open()`` itself.
        """
        status, _etag, body, _elapsed_ms = _http(f"{self.base_url}/_debug/inventory", timeout=30)
        if status != 200:
            return None
        loaded: Any = json.loads(body)
        payload = cast("dict[str, Any]", loaded) if isinstance(loaded, dict) else {}
        discovery = payload.get("discovery")
        if not isinstance(discovery, dict):
            return None
        record = cast("dict[str, Any]", discovery)
        # ``await_walk`` polls this method. Sampling with ``ps`` on every miss
        # materially slows the process being measured; the retained index makes
        # completion RSS the representative high-water sample.
        self._sample_process_resources()
        return {
            "provider": payload.get("provider"),
            "contract": payload.get("contract"),
            "status": record.get("status"),
            "files": payload.get("files_indexed"),
            "walk_ms": record.get("elapsed_ms"),
            "open_ms": record.get("open_ms"),
        }

    def await_walk(self, timeout_s: float = SCAN_TIMEOUT_S) -> dict[str, Any] | None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            result = self.walk_result()
            if result is not None:
                return result
            time.sleep(DISCOVERY_POLL_S)
        return None

    def diagnostics(self) -> dict[str, Any]:
        """Read provider work plus the server process resource counters."""

        status, _etag, body, _elapsed_ms = _http(
            f"{self.base_url}/_debug/inventory",
            timeout=30,
        )
        payload: dict[str, Any] = {}
        if status == 200:
            loaded: Any = json.loads(body)
            if isinstance(loaded, dict):
                payload = cast("dict[str, Any]", loaded)
        payload["process"] = self._sample_process_resources()
        return payload

    def _sample_process_resources(self) -> dict[str, Any]:
        process = self._process
        exit_code = process.poll() if process is not None else None
        if process is None or exit_code is not None:
            return {
                "rss_kb": None,
                "peak_rss_kb": self._peak_rss_kb,
                "cpu_seconds": None,
                "exit_code": exit_code,
            }
        try:
            sample = subprocess.run(
                ["ps", "-o", "rss=", "-o", "time=", "-p", str(process.pid)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            sample = None
        fields = sample.stdout.split() if sample is not None and sample.returncode == 0 else []
        rss_kb = int(fields[0]) if fields and fields[0].isdigit() else None
        if rss_kb is not None:
            self._peak_rss_kb = max(self._peak_rss_kb or 0, rss_kb)
        cpu_seconds = _cpu_seconds(fields[1]) if len(fields) > 1 else None
        return {
            "rss_kb": rss_kb,
            "peak_rss_kb": self._peak_rss_kb,
            "cpu_seconds": cpu_seconds,
            "exit_code": None,
        }


# ── Phases ───────────────────────────────────────────────────


# Shape parameters taken from two real working trees rather than invented.
# Measured: median 2 files per directory in both, mean depth 9.5 and 12.8 with
# maxima of 18 and 22, and 527 and 88 nested ``.gitignore`` files carrying 5,500
# and 981 patterns. ``build_corpus`` above has 309 files per directory and no
# ``.gitignore`` at all, which is why a whole class of cost -- everything paid
# per directory, and everything paid per ignore pattern -- was invisible to it.
# See explorations/performance-loop/experiments/exp-005.
REALISTIC_MEDIAN_FILES_PER_DIR = 2
REALISTIC_MAX_DEPTH = 18
# One nested .gitignore per this many directories, each with this many patterns.
# The real trees run about one per 420 directories at ten patterns apiece.
REALISTIC_DIRS_PER_GITIGNORE = 400
REALISTIC_PATTERNS_PER_GITIGNORE = 10
# Fraction of files placed under a gitignored directory. Real trees are mostly
# build output, virtualenvs, and caches; the tracked tree is the minority.
REALISTIC_IGNORED_FRACTION = 0.55
IGNORED_DIR_NAMES = ("node_modules", ".venv", "target", "dist", "__pycache__", "build")
# How many ignored subtrees, and how deep each fans. Few and enormous, not many
# and small -- that distinction turned out to decide whether pruning the
# gitignore pre-walk is a win or a loss, and only the real trees showed it.
# Measured there: one tree keeps 232,190 files under two `target` directories,
# another 191,072 under seventeen `.venv` directories. A corpus that scatters
# the same file count across hundreds of small ignored directories prunes
# almost nothing and makes the pruning look like pure overhead.
REALISTIC_IGNORED_SUBTREES = 8
# Bodies are deliberately tiny. The walker stats files and never reads them, so
# file size buys no fidelity for anything this plan measures -- and a corpus
# with realistic bodies is tens of gigabytes, which is a real constraint on a
# machine that also has to hold the tree being compared against.
REALISTIC_BODY_BYTES = 64


# How many copies of the sample project the corpus holds. Each contributes the
# repository's own locked installs plus several copies of its own source, so a
# count here is roughly 22,000 files.
PROJECT_CORPUS_DEFAULT_PROJECTS = 10
# Copies of the real source tree per project, so the tracked half is a few
# thousand files rather than a few hundred -- the proportion a real repository
# has once its dependencies are installed.
PROJECT_CORPUS_SOURCE_COPIES = 4
PROJECT_CORPUS_IGNORED = ("node_modules", ".venv", "dist", "target", "__pycache__", "build")


def build_project_corpus(
    root: Path, projects: int = PROJECT_CORPUS_DEFAULT_PROJECTS
) -> dict[str, Any]:
    """A corpus assembled from this repository's own locked installs.

    The synthetic generators above approximate a real tree's shape from summary
    statistics, and exp-006 is the record of that going wrong: a corpus can
    match files-per-directory and depth and still be wrong about the structure
    under test. This one does not approximate. It copies the actual
    ``node_modules`` that ``package-lock.json`` produces, the actual ``.venv``
    that ``uv.lock`` produces, and the repository's own Python, JavaScript, and
    Markdown as the tracked half -- so the directory shapes, name lengths,
    nesting, and file-size distribution are a real dependency tree's rather
    than a guess at one.

    Deterministic in the way that matters: the inputs are two committed
    lockfiles and a git checkout, so the same commit and the same locks produce
    the same tree. It needs no network, because ``make install`` has already
    materialized both installs.

    Copies use APFS clones where available, which makes ten copies of a
    dependency tree cost almost no additional disk.
    """
    marker = root / ".bench-corpus.json"
    shape_version = 2
    if marker.is_file():
        try:
            existing: dict[str, Any] = json.loads(marker.read_text())
        except (OSError, ValueError):
            existing = {}
        if existing.get("projects") == projects and existing.get("shape") == shape_version:
            return existing

    sources = {name: REPO / name for name in ("src", "tests", "docs")}
    installs = {name: REPO / name for name in ("node_modules", ".venv")}
    missing = [str(path) for path in (*sources.values(), *installs.values()) if not path.is_dir()]
    if missing:
        raise SystemExit(
            "build_project_corpus needs the repository's own installs: run `make install` "
            f"first (missing: {', '.join(missing)})"
        )

    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    def copy_tree(src: Path, dst: Path) -> None:
        # -c asks for an APFS clone: the copies share blocks, so the corpus
        # costs about one dependency tree on disk rather than `projects` of
        # them, while every file still stats and reads normally.
        # Materialize a linked install root; copying the link leaves its contents
        # outside the containing corpus that the inventory walker visits.
        result = subprocess.run(
            ["cp", "-c", "-R", str(src.resolve()), str(dst)], check=False, capture_output=True
        )
        if result.returncode != 0:
            shutil.copytree(src, dst, symlinks=True)

    (root / ".gitignore").write_text(
        "\n".join(f"{name}/" for name in PROJECT_CORPUS_IGNORED) + "\n*.pyc\n.DS_Store\n"
    )
    (root / ".git").mkdir()
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")

    for index in range(projects):
        project = root / f"project{index:02d}"
        project.mkdir()
        # Tracked: real code, several copies, so the tracked half has the
        # thousands of files a working repository has.
        for copy_index in range(PROJECT_CORPUS_SOURCE_COPIES):
            for name, path in sources.items():
                copy_tree(path, project / f"{name}{copy_index}")
        # Nested .gitignore files, the way a real repository carries them. The
        # locked installs bring few of their own, and how many exist decides
        # how much a change to the pattern-loading path can matter -- the real
        # trees carry 88 and 527. Placed deterministically by walking the
        # tracked copies in sorted order so the same commit yields the same
        # tree.
        (project / ".gitignore").write_text("*.log\nbuild/\n.cache/\n")
        tracked_dirs = sorted(
            d for d in project.glob("src*/**/") if d.is_dir() and "__pycache__" not in d.parts
        )
        for position, directory in enumerate(tracked_dirs):
            if position % 4 == 0:
                (directory / ".gitignore").write_text(
                    "*.tmp\n*.bak\n*.orig\nbuild/\ndist/\n*.log\n.cache/\n*.pyc\ncoverage/\n*.swp\n"
                )
        # Ignored: the actual locked installs.
        for name, path in installs.items():
            copy_tree(path, project / name)

    files = dirs = 0
    for _, dirnames, filenames in os.walk(root):
        dirs += len(dirnames)
        files += len(filenames)
    info: dict[str, Any] = {
        "projects": projects,
        "shape": shape_version,
        "files": files,
        "dirs": dirs,
        "path": str(root),
    }
    marker.write_text(json.dumps(info))
    return info


def build_realistic_corpus(root: Path, target_files: int) -> dict[str, Any]:
    """A synthetic tree shaped like a real working tree, built the same way twice.

    ``build_corpus`` is wide and shallow with no ignore rules, which makes it a
    poor stand-in for the thing this project is for. Every per-directory cost is
    amortized across 309 files there and across 2 in practice, and the cost of
    loading nested ``.gitignore`` files does not exist there at all.

    Deterministic: same *target_files* in, same tree out, so two runs on it are
    comparable. A marker records the size and the shape version, and a shape
    change bumps the version so a stale tree is rebuilt rather than silently
    compared against a differently shaped one.
    """
    shape_version = 1
    marker = root / ".bench-corpus.json"
    if marker.is_file():
        try:
            existing: dict[str, Any] = json.loads(marker.read_text())
        except (OSError, ValueError):
            existing = {}
        if existing.get("files") == target_files and existing.get("shape") == shape_version:
            return existing

    if root.exists():
        shutil.rmtree(root)
    rng = random.Random(20260822)

    made = 0
    dirs_made = 0
    gitignores = 0
    ignored_files = 0
    ignored_budget = int(target_files * REALISTIC_IGNORED_FRACTION)

    def populate(directory: Path, depth: int, under_ignored: bool) -> None:
        nonlocal made, dirs_made, gitignores, ignored_files
        if made >= target_files:
            return
        directory.mkdir(parents=True, exist_ok=True)
        dirs_made += 1

        # A nested .gitignore every so often, naming the directories this level
        # actually contains, so the patterns match something.
        if dirs_made % REALISTIC_DIRS_PER_GITIGNORE == 0:
            lines = [
                f"*.{rng.choice(('tmp', 'log', 'cache', 'bak'))}"
                for _ in range(REALISTIC_PATTERNS_PER_GITIGNORE - 2)
            ]
            lines += ["build/", "*.pyc"]
            (directory / ".gitignore").write_text("\n".join(lines) + "\n")
            gitignores += 1

        # Median two, mean near three, p90 near seven -- the distribution both
        # real trees showed. The tail matters (some directories are full) but a
        # long one pulls the mean away from what a real tree does.
        count = 2 if rng.random() < 0.45 else rng.choice((0, 1, 1, 3, 4, 6, 9, 16))
        for index in range(count):
            if made >= target_files:
                return
            path = directory / f"file{index:03d}{rng.choice(CORPUS_EXTS)}"
            path.write_bytes(b"x" * REALISTIC_BODY_BYTES)
            made += 1
            if under_ignored:
                ignored_files += 1

        # Stop stochastically as well as at the cap: a real tree's depth has a
        # mean around 10 with a max near 20, which a hard cap alone cannot
        # produce -- every branch would bottom out at the same level.
        # Stop stochastically as well as at the cap, with the chance rising as
        # it gets deeper: a real tree's depth has a mean around ten under a max
        # near twenty, which a hard cap alone cannot produce -- every branch
        # would bottom out at the same level.
        if depth >= REALISTIC_MAX_DEPTH or (depth >= 3 and rng.random() < 0.06 * depth):
            return
        # Branch narrowly, which is what produces depth 10-20 at a realistic
        # file count instead of a wide shallow fan.
        # Wider near the top, narrow further down. That is what puts most
        # directories at a middling depth rather than in one long spine.
        fanout = rng.choice((2, 3, 4)) if depth <= 3 else rng.choice((1, 2, 2, 3))
        for child in range(fanout):
            if made >= target_files:
                return
            populate(directory / f"pkg{child:02d}", depth + 1, under_ignored)

    root.mkdir(parents=True, exist_ok=True)
    (root / ".gitignore").write_text(
        "\n".join(f"{name}/" for name in IGNORED_DIR_NAMES) + "\n*.pyc\n.DS_Store\n"
    )
    # A git root, so the gitignore machinery engages the way it does in practice.
    (root / ".git").mkdir(exist_ok=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    # The ignored bulk first: a handful of subtrees holding most of the files,
    # which is what a vendored or built directory looks like and what makes
    # pruning worth anything.
    per_subtree = ignored_budget // REALISTIC_IGNORED_SUBTREES
    for index in range(REALISTIC_IGNORED_SUBTREES):
        name = IGNORED_DIR_NAMES[index % len(IGNORED_DIR_NAMES)]
        holder = root / f"component{index:02d}"
        holder.mkdir(parents=True, exist_ok=True)
        target_here = made + per_subtree
        while made < target_here and made < target_files:
            populate(holder / name, 1, True)
    while made < target_files:
        populate(root / f"top{dirs_made:04d}", 1, False)

    info: dict[str, Any] = {
        "files": target_files,
        "shape": shape_version,
        "dirs": dirs_made,
        "gitignores": gitignores,
        "ignored_files": ignored_files,
        "path": str(root),
    }
    marker.write_text(json.dumps(info))
    return info


def phase_cold_scan(
    root: Path,
    log_dir: Path,
    build: MetabBuild,
    provider: str,
) -> dict[str, Any]:
    """Discovery throughput with nothing attached.

    Read from the host's discovery record, which a cheap poll fetches
    (`DISCOVERY_POLL_S`), rather than timed by the poll, because polling the
    folder's own routes is exactly what the next phase deliberately does.
    """
    with Server(root, log_dir / "cold.log", build, provider=provider) as server:
        result = server.await_walk()
        diagnostics = server.diagnostics()
    if result is None:
        return {
            "converged": False,
            "timeout_s": SCAN_TIMEOUT_S,
            "diagnostics": diagnostics,
        }
    return {"converged": True, **result, "diagnostics": diagnostics}


def phase_scan_with_client(
    root: Path,
    log_dir: Path,
    build: MetabBuild,
    provider: str,
) -> dict[str, Any]:
    """The scan a reader actually experiences.

    A client refreshing the folder view competes with the walker for CPU, so
    this is not the cold scan time. It also records when the first real count
    reached the wire -- the whole point of serving partial results -- and the
    rollup latency distribution while the index is moving, which is the case
    no cache can help because the validator changes on every request.
    """
    rollup = Timing()
    first_count_s: float | None = None
    walk: dict[str, Any] | None = None
    started = time.time()
    with Server(root, log_dir / "attached.log", build, provider=provider) as server:
        url = f"{server.base_url}/api/rollup?{OVERVIEW_QUERY}"
        while time.time() - started < SCAN_TIMEOUT_S:
            status, _etag, body, elapsed_ms = _http(url)
            if status != 200:
                continue
            rollup.add(elapsed_ms)
            payload: dict[str, Any] = json.loads(body)
            node: dict[str, Any] = payload.get("node") or {}
            if first_count_s is None and node.get("total_files"):
                first_count_s = round(time.time() - started, 2)
            if payload.get("index_status") in ("done", "truncated"):
                walk = server.walk_result()
                break
        wall_s = round(time.time() - started, 1)
        diagnostics = server.diagnostics()
    return {
        "converged": walk is not None,
        "wall_s": wall_s if walk is not None else None,
        "timed_out_at_s": None if walk is not None else SCAN_TIMEOUT_S,
        "walk_ms": walk["walk_ms"] if walk else None,
        "files": walk["files"] if walk else None,
        "first_count_s": first_count_s,
        "requests_issued": len(rollup.samples),
        "rollup_ms": rollup.summary(),
        "diagnostics": diagnostics,
    }


def phase_settled(
    root: Path,
    log_dir: Path,
    clients: int,
    build: MetabBuild,
    provider: str,
) -> dict[str, Any]:
    """Costs once the index has stopped moving.

    The three rollup paths are measured apart because they are three different
    amounts of work. Forcing a fresh revision -- by touching a file -- is what
    makes the aggregating path measurable at all on a settled index; every
    other request would be answered from the retained body.
    """
    marker = root / "metabrowser-bench-touch.tmp"
    marker.unlink(missing_ok=True)
    with Server(root, log_dir / "settled.log", build, provider=provider) as server:
        walk = server.await_walk()
        if walk is None:
            return {"converged": False}
        base = server.base_url
        overview = f"{base}/api/rollup?{OVERVIEW_QUERY}"
        treemap = f"{base}/api/rollup?{TREEMAP_QUERY}"
        navigation_url = f"{base}/api/tree?depth=0"
        catalog_url = f"{base}/api/catalog"

        aggregated, retained, revalidated = Timing(), Timing(), Timing()
        errors: list[str] = []

        navigation_first_ms: float | None = None
        navigation_reused = Timing()
        navigation_summary: object = None
        navigation_status, _etag, navigation_body, elapsed_ms = _http(navigation_url)
        if navigation_status == 200:
            navigation_first_ms = round(elapsed_ms, 1)
            payload: dict[str, Any] = json.loads(navigation_body)
            navigation_summary = payload.get("summary")
            if not isinstance(navigation_summary, dict):
                errors.append("initial navigation response did not contain a summary")
            else:
                typed_summary = cast("dict[str, Any]", navigation_summary)
                summary_files = typed_summary.get("files", 0)
                ignored_files = typed_summary.get("ignored_files", 0)
                if not isinstance(summary_files, int) or not isinstance(ignored_files, int):
                    errors.append("initial navigation summary contained nonnumeric counts")
                elif summary_files + ignored_files != walk.get("files"):
                    errors.append(
                        "initial navigation summary disagreed with the settled walker: "
                        f"summary={summary_files + ignored_files} walker={walk.get('files')}"
                    )
        else:
            errors.append(f"initial navigation request returned status={navigation_status}")
        for _ in range(10):
            status, _etag, body, reused_ms = _http(navigation_url)
            if status != 200:
                errors.append(f"reused navigation request returned status={status}")
                continue
            reused_payload = json.loads(body)
            if reused_payload.get("summary") != navigation_summary:
                errors.append("reused navigation response changed on a settled inventory")
                continue
            navigation_reused.add(reused_ms)

        catalog_first_ms: float | None = None
        catalog_bytes = 0
        catalog_retained = Timing()
        catalog_revalidated = Timing()
        catalog_status, catalog_etag, catalog_body, elapsed_ms = _http(catalog_url)
        if catalog_status == 200 and catalog_etag:
            catalog_first_ms = round(elapsed_ms, 1)
            catalog_bytes = len(catalog_body)
            catalog_payload = json.loads(catalog_body)
            catalog_files = catalog_payload.get("files")
            if catalog_payload.get("complete") is not True or not isinstance(catalog_files, list):
                errors.append("initial catalog response was incomplete or malformed")
            elif walk.get("files", 0) and not catalog_files:
                errors.append("initial catalog was empty although the settled walker found files")
            for _ in range(8):
                status, etag, body, retained_ms = _http(catalog_url)
                if status == 200 and etag == catalog_etag and body == catalog_body:
                    catalog_retained.add(retained_ms)
                else:
                    errors.append(
                        "retained catalog response changed: "
                        f"status={status} etag={etag!r} bytes={len(body)}"
                    )
                status, _etag, body, revalidated_ms = _http(catalog_url, etag=catalog_etag)
                if status == 304 and not body:
                    catalog_revalidated.add(revalidated_ms)
                else:
                    errors.append(
                        f"catalog revalidation returned status={status} bytes={len(body)}"
                    )
        else:
            errors.append(f"initial catalog returned status={catalog_status} etag={catalog_etag!r}")

        status, current_etag, _body, _elapsed_ms = _http(treemap)
        if status != 200 or not current_etag:
            return {
                "converged": False,
                "errors": [f"initial treemap returned status={status} etag={current_etag!r}"],
                "diagnostics": server.diagnostics(),
            }

        for round_index in range(8):
            # A write moves the index revision, so the next request cannot be
            # answered from the retained body and has to aggregate.
            marker.write_text(str(round_index))
            deadline = time.time() + 5.0
            changed: tuple[int, str | None, bytes, float] | None = None
            while time.time() < deadline:
                response = _http(treemap)
                if response[0] == 200 and response[1] and response[1] != current_etag:
                    changed = response
                    break
                time.sleep(0.05)
            if changed is None:
                errors.append(f"round {round_index}: watcher did not advance the treemap ETag")
                continue
            _status, etag, _body, elapsed_ms = changed
            current_etag = etag
            # Recorded regardless of whether this server emits a validator:
            # a build with no caching at all still has this path, and leaving
            # the row blank there would hide the number worth comparing.
            aggregated.add(elapsed_ms)
            # The same answer again. With a retained body this is a lookup;
            # without one it is a second aggregation, which is the point.
            retained_response = _http(treemap)
            if retained_response[0] == 200 and retained_response[1] == current_etag:
                retained.add(retained_response[3])
            else:
                errors.append(
                    f"round {round_index}: retained treemap returned "
                    f"status={retained_response[0]} etag={retained_response[1]!r}"
                )
            if not etag:
                continue
            # The same answer with the validator: a 304, carrying no body.
            status_304, _e, body_304, ms_304 = _http(treemap, etag=etag)
            if status_304 == 304 and not body_304:
                revalidated.add(ms_304)
            else:
                errors.append(
                    f"round {round_index}: revalidation returned "
                    f"status={status_304} bytes={len(body_304)}"
                )
        trees: list[dict[str, Any]] = []
        for path, depth in (("", 1), ("", 2), ("top00", 2), ("top00/mid00", 2)):
            timing, size = Timing(), 0
            for _ in range(10):
                tree_status, _etag, body, elapsed_ms = _http(
                    f"{base}/api/tree?path={path}&depth={depth}"
                )
                if tree_status == 200:
                    timing.add(elapsed_ms)
                    size = len(body)
                else:
                    errors.append(f"tree path={path!r} depth={depth} returned status={tree_status}")
            trees.append(
                {"path": path or "<root>", "depth": depth, "bytes": size, **timing.summary()}
            )

        staggered = Timing()
        for _ in range(clients):
            overview_response = _http(overview)
            if overview_response[0] == 200:
                staggered.add(overview_response[3])
            else:
                errors.append(f"staggered overview returned status={overview_response[0]}")
            time.sleep(0.02)

        # Arriving together is the case single-flight exists for: without it
        # each client aggregates the same answer independently.
        simultaneous = Timing()

        def one_client(_index: int) -> tuple[int, float]:
            response = _http(overview)
            return response[0], response[3]

        with ThreadPoolExecutor(max_workers=clients) as pool:
            for simultaneous_status, elapsed_ms in pool.map(one_client, range(clients)):
                if simultaneous_status == 200:
                    simultaneous.add(elapsed_ms)
                else:
                    errors.append(f"simultaneous overview returned status={simultaneous_status}")
        diagnostics = server.diagnostics()

    marker.unlink(missing_ok=True)
    return {
        "converged": not errors,
        "errors": errors,
        "rollup_aggregated_ms": aggregated.summary(),
        "rollup_retained_body_ms": retained.summary(),
        "rollup_revalidated_304_ms": revalidated.summary(),
        "navigation_first_ms": navigation_first_ms,
        "navigation_reused_ms": navigation_reused.summary(),
        "catalog_first_ms": catalog_first_ms,
        "catalog_bytes": catalog_bytes,
        "catalog_retained_body_ms": catalog_retained.summary(),
        "catalog_revalidated_304_ms": catalog_revalidated.summary(),
        "tree": trees,
        "clients": clients,
        "clients_staggered_ms": staggered.summary(),
        "clients_simultaneous_ms": simultaneous.summary(),
        "diagnostics": diagnostics,
    }


# ── Reporting ────────────────────────────────────────────────


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None:
        return "--"
    if isinstance(value, float):
        return f"{value:g}{suffix}"
    return f"{value}{suffix}"


def _ratio(before: Any, after: Any) -> str:
    """How *after* compares to *before*, as a speedup or a slowdown."""
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
        return "--"
    if before <= 0 or after <= 0:
        return "--"
    if after <= before:
        return f"{before / after:.1f}x faster"
    return f"{after / before:.1f}x slower"


def _phase_diagnostics(result: dict[str, Any], phase: str) -> dict[str, Any]:
    phase_result = result.get(phase)
    if not isinstance(phase_result, dict):
        return {}
    typed_phase = cast("dict[str, Any]", phase_result)
    value: Any = typed_phase.get("diagnostics", {})
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _record_inventory_identity(result: dict[str, Any], requested_provider: str) -> None:
    phases = tuple(
        phase for phase in ("cold_scan", "scan_with_client", "settled") if phase in result
    )
    if not phases:
        raise SystemExit("benchmark result contains no inventory phases")
    missing = [phase for phase in phases if not _phase_diagnostics(result, phase).get("provider")]
    if missing:
        raise SystemExit(
            f"benchmark phases did not report inventory identity: {', '.join(missing)}"
        )
    identities = {
        (diagnostic.get("provider"), diagnostic.get("contract"))
        for phase in phases
        if (diagnostic := _phase_diagnostics(result, phase)).get("provider")
    }
    if len(identities) != 1:
        raise SystemExit(
            f"benchmark phases reported inconsistent inventory identities: {identities}"
        )
    provider, contract = identities.pop()
    if provider != requested_provider:
        raise SystemExit(
            f"requested inventory provider {requested_provider!r}, but server reported {provider!r}"
        )
    if contract != INVENTORY_CONTRACT:
        raise SystemExit(
            f"expected inventory contract {INVENTORY_CONTRACT!r}, but server reported {contract!r}"
        )
    result["inventory"] = {
        "provider": provider,
        "contract": contract,
    }


def _rows(result: dict[str, Any]) -> list[tuple[str, Any]]:
    """The comparable scalars, flattened, in report order."""
    attached = result.get("scan_with_client", {})
    settled = result.get("settled", {})
    cold_diagnostics = _phase_diagnostics(result, "cold_scan")
    attached_diagnostics = _phase_diagnostics(result, "scan_with_client")
    settled_diagnostics = _phase_diagnostics(result, "settled")
    cold_process = cold_diagnostics.get("process", {})
    attached_process = attached_diagnostics.get("process", {})
    settled_process = settled_diagnostics.get("process", {})
    attached_work = attached_diagnostics.get("work", {})
    settled_work = settled_diagnostics.get("work", {})
    rows: list[tuple[str, Any]] = [
        ("cold scan, discovery (ms)", result.get("cold_scan", {}).get("walk_ms")),
        ("cold scan process CPU (s)", cold_process.get("cpu_seconds")),
        ("cold scan peak RSS (KiB)", cold_process.get("peak_rss_kb")),
        ("scan with a client attached (s)", attached.get("wall_s")),
        ("first folder count on the wire (s)", attached.get("first_count_s")),
        ("rollup during scan p50 (ms)", attached.get("rollup_ms", {}).get("p50")),
        ("rollup during scan p95 (ms)", attached.get("rollup_ms", {}).get("p95")),
        ("attached scan process CPU (s)", attached_process.get("cpu_seconds")),
        ("attached scan peak RSS (KiB)", attached_process.get("peak_rss_kb")),
        ("attached provider entries visited", attached_work.get("entries_visited")),
        (
            "attached provider CPU (ms)",
            round(attached_work.get("cpu_time_ns", 0) / 1_000_000, 1)
            if isinstance(attached_work.get("cpu_time_ns"), int)
            else None,
        ),
        ("attached binding copies (bytes)", attached_work.get("binding_bytes_copied")),
        ("settled rollup, aggregated p50 (ms)", settled.get("rollup_aggregated_ms", {}).get("p50")),
        (
            "settled rollup, retained body p50 (ms)",
            settled.get("rollup_retained_body_ms", {}).get("p50"),
        ),
        ("settled rollup, 304 p50 (ms)", settled.get("rollup_revalidated_304_ms", {}).get("p50")),
        ("settled navigation, first pass (ms)", settled.get("navigation_first_ms")),
        (
            "settled navigation, memo p50 (ms)",
            settled.get("navigation_reused_ms", {}).get("p50"),
        ),
        ("settled catalog, first body (ms)", settled.get("catalog_first_ms")),
        (
            "settled catalog, retained body p50 (ms)",
            settled.get("catalog_retained_body_ms", {}).get("p50"),
        ),
        (
            "settled catalog, 304 p50 (ms)",
            settled.get("catalog_revalidated_304_ms", {}).get("p50"),
        ),
        (
            f"{settled.get('clients', '?')} clients staggered p50 (ms)",
            settled.get("clients_staggered_ms", {}).get("p50"),
        ),
        (
            f"{settled.get('clients', '?')} clients simultaneous p50 (ms)",
            settled.get("clients_simultaneous_ms", {}).get("p50"),
        ),
        ("settled process CPU (s)", settled_process.get("cpu_seconds")),
        ("settled peak RSS (KiB)", settled_process.get("peak_rss_kb")),
        ("settled provider entries visited", settled_work.get("entries_visited")),
        (
            "settled provider CPU (ms)",
            round(settled_work.get("cpu_time_ns", 0) / 1_000_000, 1)
            if isinstance(settled_work.get("cpu_time_ns"), int)
            else None,
        ),
        ("settled binding copies (bytes)", settled_work.get("binding_bytes_copied")),
    ]
    for tree in settled.get("tree", []):
        # The label is the join key between two runs, so it carries only the
        # request. Response size moves a little run to run, and putting it here
        # would stop the rows lining up at all.
        rows.append((f"/api/tree {tree['path']} depth={tree['depth']} p50 (ms)", tree.get("p50")))
    return rows


def render_report(result: dict[str, Any], baseline: dict[str, Any] | None) -> str:
    corpus = result.get("corpus", {})
    inventory = result.get("inventory", {})
    lines = [
        "",
        f"Metabrowser serving benchmark -- {result.get('label')}",
        f"corpus: {corpus.get('files')} files in {corpus.get('dirs')} dirs",
        f"inventory: provider={inventory.get('provider')} contract={inventory.get('contract')}",
        "",
    ]
    attached = result.get("scan_with_client", {})
    if not attached.get("converged", True):
        lines.append(
            f"  NOTE: the scan did not converge within {attached.get('timed_out_at_s')}s "
            f"with a client attached ({attached.get('requests_issued')} requests issued)."
        )
        lines.append("")

    rows = _rows(result)
    if baseline is None:
        width = max(len(name) for name, _ in rows)
        for name, value in rows:
            lines.append(f"  {name:<{width}}  {_fmt(value)}")
    else:
        base_rows = dict(_rows(baseline))
        width = max(len(name) for name, _ in rows)
        lines.append(
            f"  {'':<{width}}  {baseline.get('label', 'baseline'):>12}  {result.get('label'):>12}   change"
        )
        for name, value in rows:
            before = base_rows.get(name)
            lines.append(
                f"  {name:<{width}}  {_fmt(before):>12}  {_fmt(value):>12}   {_ratio(before, value)}"
            )

    # Response sizes, so the tree rows above can be read as cost against the
    # size of the answer. A root request that costs more than a larger subtree
    # response is doing work proportional to something other than its output.
    trees = result.get("settled", {}).get("tree", [])
    if trees:
        lines.append("")
        lines.append("  tree response sizes:")
        for tree in trees:
            lines.append(f"    {tree['path']} depth={tree['depth']}: {tree['bytes']} bytes")
    catalog_bytes = result.get("settled", {}).get("catalog_bytes")
    if catalog_bytes:
        lines.append(f"  catalog response size: {catalog_bytes} bytes")
    lines.append("")
    return "\n".join(lines)


def render_markdown_summary(results: list[dict[str, Any]]) -> str:
    """The baseline benchmark's table: one row per saved ``--json`` result.

    Three figures a reader can compare across machines and inventory providers,
    all from the scan with a client attached: when the first folder count
    reached the wire, how long the scan took, and the highest server RSS the
    harness sampled. ``make benchmark`` prints this; docs/scale-benchmark.md
    records it.
    """

    lines = [
        "| Provider | Files | First folder counts (s) | Scan with a client attached (s) "
        "| Peak server RSS (MiB) |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for result in results:
        attached = result.get("scan_with_client", {})
        process = _phase_diagnostics(result, "scan_with_client").get("process", {})
        peak_kb = process.get("peak_rss_kb")
        peak_mib = round(peak_kb / 1024) if isinstance(peak_kb, int) else None
        files = result.get("corpus", {}).get("files")
        cells = (
            _fmt(result.get("inventory", {}).get("provider")),
            f"{files:,}" if isinstance(files, int) else _fmt(files),
            _fmt(attached.get("first_count_s")),
            _fmt(attached.get("wall_s")),
            _fmt(peak_mib),
        )
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# Every corpus shape, by the name the CLI takes. Two of these existed with no
# way to select them: the figures for scan ordering were measured on `project`,
# and reproducing them meant importing this module and calling the generator by
# hand. A measurement whose corpus has no flag does not get re-run.
#
# Each builder takes (root, size) so the CLI can treat them alike; `project`
# reads its size as a project count rather than a file count, which is why the
# caller picks which argument to pass.
CORPUS_BUILDERS = {
    "synthetic": build_corpus,
    "realistic": build_realistic_corpus,
    "project": build_project_corpus,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark Metabrowser scan and serve latency end to end.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--files", type=int, default=100_000, help="corpus size (default 100000)")
    parser.add_argument(
        "--corpus",
        choices=sorted(CORPUS_BUILDERS),
        default="synthetic",
        help=(
            "which tree shape to measure on (default synthetic). "
            "`realistic` is deep and narrow with nested .gitignore files; "
            "`project` is assembled from this repository's own locked installs "
            "and is the shape the scan-ordering figures were measured on"
        ),
    )
    parser.add_argument(
        "--projects",
        type=int,
        default=PROJECT_CORPUS_DEFAULT_PROJECTS,
        help="copies of the sample project for --corpus project (about 22000 files each)",
    )
    parser.add_argument("--label", default="run", help="name for this run, shown in the report")
    parser.add_argument(
        "--metab",
        default="metab",
        help="Metabrowser console script to benchmark (resolved and versioned before the run)",
    )
    parser.add_argument(
        "--provider",
        choices=INVENTORY_PROVIDERS,
        default=DEFAULT_INVENTORY_PROVIDER.value,
        help=f"inventory provider under test (default {DEFAULT_INVENTORY_PROVIDER.value})",
    )
    parser.add_argument("--corpus-dir", type=Path, default=None, help="where to build the tree")
    parser.add_argument("--clients", type=int, default=8, help="concurrent clients (default 8)")
    parser.add_argument("--json", type=Path, default=None, help="write the full result here")
    parser.add_argument(
        "--baseline", type=Path, default=None, help="compare against a previous --json"
    )
    parser.add_argument(
        "--skip-cold-scan",
        action="store_true",
        help="skip the unattached scan, which costs one full crawl",
    )
    parser.add_argument(
        "--browser-probe",
        action="store_true",
        help="print the in-page probe for the client-side half, then exit",
    )
    parser.add_argument(
        "--markdown",
        type=Path,
        nargs="+",
        default=None,
        metavar="RESULT_JSON",
        help="print the baseline benchmark's Markdown table from saved --json results, then exit",
    )
    args = parser.parse_args(argv)

    if args.browser_probe:
        print(PROBE_PATH.read_text())
        return 0
    if args.markdown is not None:
        print(render_markdown_summary([json.loads(path.read_text()) for path in args.markdown]))
        return 0

    build = resolve_metab_build(args.metab)
    print(f"build       {build.version} ({build.executable})", flush=True)

    # The corpus name is part of the corpus directory and part of the saved
    # result: a timing is only comparable against another measured on the same
    # shape, and a saved run that does not say which shape it used cannot be
    # compared to anything later.
    size = args.projects if args.corpus == "project" else args.files
    corpus_dir = args.corpus_dir or (REPO / ".bench" / f"corpus-{args.corpus}-{size}")
    log_dir = REPO / ".bench" / "logs"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    print(f"building {args.corpus} corpus (size {size}) at {corpus_dir} ...", flush=True)
    corpus = CORPUS_BUILDERS[args.corpus](corpus_dir, size)
    corpus = {"shape": args.corpus, **corpus}

    result: dict[str, Any] = {
        "label": args.label,
        "build": {"version": build.version, "executable": str(build.executable)},
        "inputs": {
            "provider": args.provider,
            "contract": INVENTORY_CONTRACT,
            "files": args.files,
            "clients": args.clients,
        },
        "corpus": corpus,
    }
    if not args.skip_cold_scan:
        print("phase 1/3: cold scan, nothing attached ...", flush=True)
        result["cold_scan"] = phase_cold_scan(corpus_dir, log_dir, build, args.provider)
    print("phase 2/3: scan with a client attached ...", flush=True)
    result["scan_with_client"] = phase_scan_with_client(corpus_dir, log_dir, build, args.provider)
    print("phase 3/3: settled index ...", flush=True)
    result["settled"] = phase_settled(
        corpus_dir,
        log_dir,
        args.clients,
        build,
        args.provider,
    )
    _record_inventory_identity(result, args.provider)

    baseline: dict[str, Any] | None = None
    if args.baseline is not None:
        baseline = json.loads(args.baseline.read_text())
    print(render_report(result, baseline))

    if args.json is not None:
        args.json.write_text(json.dumps(result, indent=2) + "\n")
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
