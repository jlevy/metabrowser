#!/usr/bin/env python3
"""What the macOS shutdown guardian (mb-dhfy) costs each Git and gh launch, in pairs.

On macOS the shutdown fix starts every acquisition Git and every GitHub CLI launch
through a ``python -I -S`` bootstrap (``metabrowser/git/_darwin_group_bootstrap.py``)
that forks a guardian and then execs the tool, and waits for the guardian to confirm
the group is gone once the tool exits (``metabrowser/git/darwin_group.py``). This
measures that cost against the build before the fix, on one host, through the
production entry points. Nothing here starts Git or gh for a timed step itself.

Each sample is one fresh process in one checkout's own locked environment. After one
untimed launch of each tool, so imports and the first spawn are not in the numbers, it
times, in this order:

- ``git_version``: ``git --version`` through ``metabrowser.cache.acquire._run`` with a
  working directory, the acquisition runner: ``run_git`` under ``ACQUISITION_POLICY``,
  which makes Git the leader of its own process group. Launch and exit and nothing
  else, so it is the fixed cost of one Git launch. ``GIT_VERSION_LAUNCHES`` launches;
  the sample is their median.
- ``gh_version``: ``gh --version`` through ``gh_version``, the GitHub plugin's runner
  (``gh._run``), with no network. The fixed cost of one gh launch.
  ``GH_VERSION_LAUNCHES`` launches; the sample is their median.
- ``git_fetch``: acquisition's first fetch, ``mirror_fetch_args(url, prune=False)``,
  through ``acquire._run`` into an empty bare store, from a local bare remote that
  ``git fast-import`` builds in a temporary directory (``_FIXTURE_*``): every branch
  and tag is transferred.
- ``git_refetch``: the refresh shape, ``mirror_fetch_args(url, prune=True)``, into the
  same store once it is current: negotiation, no transfer.
- ``gh_repo``, ``gh_pulls``, ``gh_commit``: three sequential ``gh_api`` reads of public
  endpoints of ``--repo``, each timed on its own, and ``gh_reads``, the three together.

Every timed launch also records two phases, from wrappers around the functions the
production callers name, so a difference can be put where it is paid:

- ``spawn``: from asking for a process to holding one whose output can be read.
  ``spawn_git_process`` for Git; for gh, ``spawn_tool`` after the fix and
  ``start_process_group`` before it. After the fix this includes the bootstrap's start
  and its guardian's ``READY``.
- ``cleanup``: after the tool's exit, ``complete_process_group`` after the fix (the
  guardian's confirmation that the group is gone) and ``_reaped`` or
  ``forget_process_group`` before it.

The wrappers add two clock reads each and change nothing that runs. A third wrapper,
around ``asyncio.create_subprocess_exec``, records what each launch actually executed,
and one around ``darwin_group.Guardian.start`` counts guardians. ``measure --expect``
refuses a sample whose launches did not take the path its side should:
``guardian`` (every timed launch went through the bootstrap with exactly one guardian,
and ``metabrowser.git.darwin_group`` is loaded), ``absent`` (that module does not exist
and every launch executed the tool directly), or ``unused`` (no guardian, whether or
not the module exists, as on Linux).

``pairs`` alternates the two checkouts, one sample each per pair, with the order
reversed every pair (control first in even pairs, candidate first in odd ones), so a
drift in the host lands on both sides equally. Pair 0 is a warm-up: it is recorded and
reported, and left out of every statistic. ``summarize`` reports, per metric, each
side's median, the median of the paired differences (candidate minus control, ms), the
median of the paired ratios, the extremes, and every pair.

Usage, from a checkout whose environment is synced (``uv sync --locked``), with the
same file at the same path in both checkouts:

    uv --config-file uv.toml run --no-sync python \\
        explorations/performance-loop/shutdown_launch_pairs.py pairs \\
        --control ../control --candidate . --pairs 20 --expect guardian \\
        --repo OWNER/NAME --commit SHA --out ../shutdown-timing

    uv --config-file uv.toml run --no-sync python \\
        explorations/performance-loop/shutdown_launch_pairs.py summarize ../shutdown-timing

``pairs`` runs each sample as ``uv run --no-sync python <this file> measure`` in its
checkout and writes ``run.json`` (host, checkouts, protocol) and ``samples.jsonl`` (one
record per sample, every launch in it) under ``--out``; ``summarize`` writes
``summary.json`` and ``summary.md`` beside them. ``--expect guardian`` is for a macOS
host, where the candidate must take the guardian and the control must not have it;
``--expect unused`` checks only that no guardian ran, for a smoke run elsewhere. gh reads
need a token in ``GH_TOKEN`` and count against its rate limit: three per sample.

``.github/workflows/shutdown-timing.yml`` runs this on a GitHub-hosted macOS runner.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import functools
import hashlib
import importlib
import importlib.util
import inspect
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Generator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal, cast

SCHEMA: Final = "shutdown-launch-pairs/1"
# Launches of each fixed-cost probe per sample. A sample takes their median, so one
# descheduled launch does not move it; every launch is still in the record.
GIT_VERSION_LAUNCHES: Final = 5
GH_VERSION_LAUNCHES: Final = 3
# The local remote: one branch of commits, a few side branches and tags. About 0.3 MB
# of pack, enough that a first fetch runs upload-pack and index-pack for real and small
# enough that the launches, not the transfer, are most of a local fetch.
_FIXTURE_COMMITS: Final = 120
_FIXTURE_FILES: Final = 40
_FIXTURE_FILES_PER_COMMIT: Final = 4
_FIXTURE_FILE_BYTES: Final = 2048
_FIXTURE_BRANCHES: Final = 3
_FIXTURE_TAGS: Final = 4
_GH_VERSION_TIMEOUT_S: Final = 30.0
_BOOTSTRAP_NAME: Final = "_darwin_group_bootstrap.py"
_DARWIN_GROUP: Final = "metabrowser.git.darwin_group"
_THIS: Final = Path(__file__).resolve()
_RELATIVE: Final = Path("explorations") / "performance-loop" / _THIS.name

type Expect = Literal["guardian", "absent", "unused"]
type Json = dict[str, Any]


# ── Tracing the production launch path ───────────────────────────────────────────


@dataclass
class _Trace:
    """What one timed call started, and where its time went."""

    spawn_ms: list[float] = field(default_factory=list[float])
    cleanup_ms: list[float] = field(default_factory=list[float])
    launches: list[Json] = field(default_factory=list[Json])
    guardians: int = 0
    depth: dict[str, int] = field(default_factory=dict[str, int])


class _State:
    trace: _Trace | None = None


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


@contextlib.contextmanager
def _phase(name: str) -> Generator[None]:
    """Time the outermost *name* phase of the current call; nested ones are inside it."""

    trace = _State.trace
    if trace is None:
        yield
        return
    depth = trace.depth.get(name, 0)
    trace.depth[name] = depth + 1
    started = time.perf_counter()
    try:
        yield
    finally:
        trace.depth[name] = depth
        if depth == 0:
            (trace.spawn_ms if name == "spawn" else trace.cleanup_ms).append(_ms(started))


def _wrap(owner: object, name: str, phase: str) -> None:
    """Replace *owner*.*name* with the same function timed as *phase*."""

    original: Callable[..., Any] = getattr(owner, name)
    if inspect.iscoroutinefunction(original):

        @functools.wraps(original)
        async def timed_async(*args: Any, **kwargs: Any) -> Any:
            with _phase(phase):
                return await original(*args, **kwargs)

        setattr(owner, name, timed_async)
        return

    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Any:
        with _phase(phase):
            return original(*args, **kwargs)

    setattr(owner, name, timed)


def _first(owner: object, *names: str) -> str:
    """The first of *names* that *owner* has: the same seam under its name on each side."""

    for name in names:
        if hasattr(owner, name):
            return name
    raise AssertionError(f"{getattr(owner, '__name__', owner)} has none of {names}")


def _launched(argv: Sequence[object]) -> Json:
    words = [os.fspath(cast(str, word)) for word in argv]
    bootstrap = len(words) > 3 and Path(words[3]).name == _BOOTSTRAP_NAME
    # After the bootstrap path come its three descriptor numbers, then the tool.
    target = words[7] if bootstrap and len(words) > 7 else words[0]
    return {"program": Path(words[0]).name, "bootstrap": bootstrap, "target": Path(target).name}


def _install_probes() -> None:
    """Wrap the seams both builds share by role; see the module docstring."""

    from metabrowser.builtin_plugins.github import gh
    from metabrowser.git import process

    _wrap(process, "spawn_git_process", "spawn")
    _wrap(process, _first(process, "complete_process_group", "_reaped"), "cleanup")
    _wrap(gh, _first(gh, "spawn_tool", "start_process_group"), "spawn")
    _wrap(gh, _first(gh, "complete_process_group", "forget_process_group"), "cleanup")

    exec_original = asyncio.create_subprocess_exec

    async def create_subprocess_exec(*argv: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        trace = _State.trace
        started = time.perf_counter()
        proc = await exec_original(*argv, **kwargs)
        if trace is not None:
            trace.launches.append({**_launched(argv), "exec_ms": round(_ms(started), 3)})
        return proc

    # Every launch path calls it as ``asyncio.create_subprocess_exec``, looked up per call.
    setattr(asyncio, "create_subprocess_exec", create_subprocess_exec)  # noqa: B010

    if importlib.util.find_spec(_DARWIN_GROUP) is None:
        return
    darwin_group = importlib.import_module(_DARWIN_GROUP)
    guardian_class: Any = darwin_group.Guardian
    start_original: Callable[..., Awaitable[asyncio.subprocess.Process]] = guardian_class.start

    async def start(self: object, *args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        proc = await start_original(self, *args, **kwargs)
        # The guardian this launch made owns the Process the caller gets.
        if darwin_group.owner(proc) is not self:
            raise AssertionError("a guardian started a process it does not own")
        if _State.trace is not None:
            _State.trace.guardians += 1
        return proc

    guardian_class.start = start


async def _timed(metric: str, index: int, call: Callable[[], Awaitable[Json]]) -> Json:
    """Run *call* once as one traced, timed call, and return its record."""

    trace = _Trace()
    _State.trace = trace
    started = time.perf_counter()
    try:
        detail = await call()
        total = _ms(started)
    finally:
        _State.trace = None
    return {
        "metric": metric,
        "index": index,
        "total_ms": round(total, 3),
        "spawn_ms": round(sum(trace.spawn_ms), 3),
        "cleanup_ms": round(sum(trace.cleanup_ms), 3),
        "launches": trace.launches,
        "guardians": trace.guardians,
        **({"detail": detail} if detail else {}),
    }


def _check_path(calls: Sequence[Json], expect: Expect) -> None:
    """Refuse a sample whose launches did not take the path *expect* names."""

    loaded = _DARWIN_GROUP in sys.modules
    available = importlib.util.find_spec(_DARWIN_GROUP) is not None
    if expect == "guardian" and not loaded:
        raise AssertionError(f"{_DARWIN_GROUP} was never imported")
    if expect == "absent" and available:
        raise AssertionError(f"{_DARWIN_GROUP} exists in a build that should not have it")
    for call in calls:
        launches = cast(list[Json], call["launches"])
        where = f"{call['metric']}[{call['index']}]"
        if len(launches) != 1:
            raise AssertionError(f"{where} launched {len(launches)} processes, not 1")
        launch = launches[0]
        if launch["target"] not in {"git", "gh"}:
            raise AssertionError(f"{where} ran {launch['target']}, not git or gh")
        if expect == "guardian":
            if call["guardians"] != 1 or not launch["bootstrap"]:
                raise AssertionError(f"{where} did not go through exactly one guardian")
        elif call["guardians"] != 0 or launch["bootstrap"]:
            raise AssertionError(f"{where} went through a guardian")


# ── The local remote ──────────────────────────────────────────────────────────────


def _fixture_git(args: Sequence[str], *, cwd: Path, stdin: bytes | None = None) -> None:
    """Set-up Git, untimed, with no user or system configuration."""

    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", *args], cwd=cwd, env=env, input=stdin, check=True, capture_output=True)


def _fast_import_stream() -> bytes:
    """A deterministic history for ``git fast-import``: commits, branches, and tags."""

    out = bytearray()

    def data(payload: bytes) -> None:
        out.extend(b"data %d\n" % len(payload))
        out.extend(payload)
        out.extend(b"\n")

    for number in range(1, _FIXTURE_COMMITS + 1):
        stamp = 1_700_000_000 + number * 60
        out.extend(b"commit refs/heads/main\nmark :%d\n" % number)
        out.extend(b"author Bench <bench@example.invalid> %d +0000\n" % stamp)
        out.extend(b"committer Bench <bench@example.invalid> %d +0000\n" % stamp)
        data(b"Change %d\n" % number)
        if number > 1:
            out.extend(b"from :%d\n" % (number - 1))
        for slot in range(_FIXTURE_FILES_PER_COMMIT):
            file = (number * _FIXTURE_FILES_PER_COMMIT + slot) % _FIXTURE_FILES
            seed = hashlib.sha256(b"%d/%d" % (number, file)).hexdigest().encode()
            body = (seed + b"\n") * (_FIXTURE_FILE_BYTES // (len(seed) + 1))
            out.extend(b"M 100644 inline src/file-%02d.txt\n" % file)
            data(body)
    step = _FIXTURE_COMMITS // (_FIXTURE_BRANCHES + 1)
    for branch in range(1, _FIXTURE_BRANCHES + 1):
        out.extend(b"reset refs/heads/side-%d\nfrom :%d\n\n" % (branch, branch * step))
    step = _FIXTURE_COMMITS // _FIXTURE_TAGS
    for tag in range(1, _FIXTURE_TAGS + 1):
        out.extend(b"reset refs/tags/v0.%d\nfrom :%d\n\n" % (tag, tag * step))
    return bytes(out)


def _build_fixture(root: Path) -> tuple[Path, Path]:
    """The local bare remote, and the empty bare store the first fetch fills."""

    remote = root / "remote.git"
    remote.mkdir()
    _fixture_git(["init", "--bare", "--quiet"], cwd=remote)
    _fixture_git(["fast-import", "--quiet"], cwd=remote, stdin=_fast_import_stream())
    _fixture_git(["symbolic-ref", "HEAD", "refs/heads/main"], cwd=remote)
    store = root / "store.git"
    store.mkdir()
    _fixture_git(["init", "--bare", "--quiet"], cwd=store)
    return remote, store


# ── One sample ────────────────────────────────────────────────────────────────────


def _median(values: Sequence[float]) -> float:
    return round(statistics.median(values), 3)


async def _sample(
    *, repo: str, commit: str, expect: Expect, work: Path, remote: Path, store: Path
) -> Json:
    from metabrowser.builtin_plugins.github.gh import gh_api, gh_version
    from metabrowser.cache.acquire import (
        _run as acquisition_run,  # pyright: ignore[reportPrivateUsage]
    )
    from metabrowser.cache.origin import mirror_fetch_args

    remote_url = str(remote)

    async def git_version() -> Json:
        await acquisition_run(["--version"], cwd=work)
        return {}

    async def gh_version_call() -> Json:
        version = await gh_version(timeout_s=_GH_VERSION_TIMEOUT_S)
        if version is None:
            raise AssertionError("gh --version named no version")
        return {}

    async def fetch(*, prune: bool) -> Json:
        porcelain = await acquisition_run(mirror_fetch_args(remote_url, prune=prune), git_dir=store)
        return {"porcelain_lines": len(porcelain.splitlines())}

    def read(path: str) -> Callable[[], Awaitable[Json]]:
        async def call() -> Json:
            response = await gh_api(path)
            return {"path": path, "status": response.status, "body_bytes": len(response.body)}

        return call

    # One launch of each tool before anything is timed: the imports and the first
    # spawn of a process are a cost a running server has already paid.
    first = [await _timed("first_git_launch", 0, git_version)]
    first.append(await _timed("first_gh_launch", 0, gh_version_call))

    calls: list[Json] = []
    for index in range(GIT_VERSION_LAUNCHES):
        calls.append(await _timed("git_version", index, git_version))
    for index in range(GH_VERSION_LAUNCHES):
        calls.append(await _timed("gh_version", index, gh_version_call))
    calls.append(await _timed("git_fetch", 0, functools.partial(fetch, prune=False)))
    calls.append(await _timed("git_refetch", 0, functools.partial(fetch, prune=True)))
    reads = {
        "gh_repo": f"repos/{repo}",
        "gh_pulls": f"repos/{repo}/pulls?state=closed&per_page=10",
        "gh_commit": f"repos/{repo}/commits/{commit}",
    }
    started = time.perf_counter()
    for metric, path in reads.items():
        calls.append(await _timed(metric, 0, read(path)))
    gh_reads_ms = _ms(started)

    _check_path([*first, *calls], expect)
    for call in calls:
        if call["metric"] in reads and call["detail"]["status"] != 200:
            raise AssertionError(f"{call['metric']} answered {call['detail']['status']}")
    if any(c["metric"] == "git_fetch" and not c["detail"]["porcelain_lines"] for c in calls):
        raise AssertionError("the first fetch wrote no refs")

    def of(metric: str, key: str = "total_ms") -> list[float]:
        return [float(call[key]) for call in calls if call["metric"] == metric]

    gh_reads = [call for call in calls if call["metric"] in reads]
    metrics: dict[str, float] = {
        "git_version_ms": _median(of("git_version")),
        "git_version_spawn_ms": _median(of("git_version", "spawn_ms")),
        "git_version_cleanup_ms": _median(of("git_version", "cleanup_ms")),
        "gh_version_ms": _median(of("gh_version")),
        "gh_version_spawn_ms": _median(of("gh_version", "spawn_ms")),
        "gh_version_cleanup_ms": _median(of("gh_version", "cleanup_ms")),
        "git_fetch_ms": of("git_fetch")[0],
        "git_fetch_spawn_ms": of("git_fetch", "spawn_ms")[0],
        "git_refetch_ms": of("git_refetch")[0],
        **{f"{metric}_ms": of(metric)[0] for metric in reads},
        "gh_reads_ms": round(gh_reads_ms, 3),
        "gh_reads_spawn_ms": round(sum(float(call["spawn_ms"]) for call in gh_reads), 3),
        "gh_reads_cleanup_ms": round(sum(float(call["cleanup_ms"]) for call in gh_reads), 3),
        "first_git_launch_ms": float(first[0]["total_ms"]),
        "first_gh_launch_ms": float(first[1]["total_ms"]),
    }
    return {"metrics": metrics, "first": first, "calls": calls}


def _tool_version(argv: Sequence[str]) -> str:
    found = shutil.which(argv[0])
    if found is None:
        return "missing"
    result = subprocess.run([found, *argv[1:]], capture_output=True, text=True, check=False)
    return f"{result.stdout.splitlines()[0] if result.stdout else '?'} ({found})"


def measure(args: argparse.Namespace) -> int:
    import metabrowser

    checkout = Path(args.checkout).resolve()
    package = Path(metabrowser.__file__).resolve()
    if not package.is_relative_to(checkout):
        raise AssertionError(f"metabrowser comes from {package}, not from {checkout}")
    _install_probes()
    load_before = os.getloadavg()
    started_at = datetime.now(UTC).isoformat(timespec="milliseconds")
    with tempfile.TemporaryDirectory(prefix="shutdown-pairs-") as scratch:
        work = Path(scratch).resolve()
        remote, store = _build_fixture(work)
        sample = asyncio.run(
            _sample(
                repo=args.repo,
                commit=args.commit,
                expect=args.expect,
                work=work,
                remote=remote,
                store=store,
            )
        )
    record: Json = {
        "schema": SCHEMA,
        "side": args.side,
        "pair": args.pair,
        "position": args.position,
        "warmup": args.pair == 0,
        "head": args.head,
        "expect": args.expect,
        "started_at": started_at,
        "load_before": [round(value, 2) for value in load_before],
        "load_after": [round(value, 2) for value in os.getloadavg()],
        "python": sys.version.split()[0],
        "metabrowser_file": str(package),
        "darwin_group_loaded": _DARWIN_GROUP in sys.modules,
        "darwin_group_available": importlib.util.find_spec(_DARWIN_GROUP) is not None,
        "script_sha256": hashlib.sha256(_THIS.read_bytes()).hexdigest(),
        **sample,
    }
    with Path(args.out).open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(record, sort_keys=True) + "\n")
    metrics = cast(dict[str, float], sample["metrics"])
    shown = ", ".join(f"{name}={value:.1f}" for name, value in metrics.items())
    print(f"pair {args.pair} {args.side}: {shown}", flush=True)
    return 0


# ── Alternating pairs ─────────────────────────────────────────────────────────────


def _head(checkout: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _host() -> Json:
    host: Json = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "load": [round(value, 2) for value in os.getloadavg()],
        "git": _tool_version(["git", "--version"]),
        "gh": _tool_version(["gh", "--version"]),
    }
    if sys.platform == "darwin":
        host["sw_vers"] = _tool_version(["sw_vers", "-productVersion"])
        host["cpu"] = _tool_version(["sysctl", "-n", "machdep.cpu.brand_string"])
    return host


def pairs(args: argparse.Namespace) -> int:
    sides = {"control": Path(args.control).resolve(), "candidate": Path(args.candidate).resolve()}
    expects: dict[str, Expect] = (
        {"control": "absent", "candidate": "guardian"}
        if args.expect == "guardian"
        else {"control": "unused", "candidate": "unused"}
    )
    heads = {side: _head(path) for side, path in sides.items()}
    digests = {
        side: hashlib.sha256((path / _RELATIVE).read_bytes()).hexdigest()
        for side, path in sides.items()
    }
    if len(set(digests.values())) != 1:
        raise SystemExit(f"the two checkouts run different copies of {_RELATIVE}: {digests}")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    samples = out / "samples.jsonl"
    samples.unlink(missing_ok=True)
    run: Json = {
        "schema": SCHEMA,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "pairs": args.pairs,
        "warmup_pairs": 1,
        "order": "pair k runs control then candidate when k is even, candidate then control when odd",
        "sides": {
            side: {"checkout": str(path), "head": heads[side], "expect": expects[side]}
            for side, path in sides.items()
        },
        "script_sha256": digests["candidate"],
        "repo": args.repo,
        "commit": args.commit,
        "launches_per_sample": {
            "git_version": GIT_VERSION_LAUNCHES,
            "gh_version": GH_VERSION_LAUNCHES,
        },
        "host": _host(),
    }
    (out / "run.json").write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is not on PATH")
    # Each side runs in its own checkout's environment, never in the one this driver
    # was started from.
    env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    for pair in range(args.pairs + 1):
        order = ("control", "candidate") if pair % 2 == 0 else ("candidate", "control")
        for position, side in enumerate(order):
            command = [
                uv,
                "--config-file",
                "uv.toml",
                "run",
                "--no-sync",
                "python",
                str(_RELATIVE),
                "measure",
                "--side",
                side,
                "--checkout",
                str(sides[side]),
                "--head",
                heads[side],
                "--pair",
                str(pair),
                "--position",
                str(position),
                "--expect",
                expects[side],
                "--repo",
                args.repo,
                "--commit",
                args.commit,
                "--out",
                str(samples),
            ]
            completed = subprocess.run(command, cwd=sides[side], env=env, check=False)
            if completed.returncode != 0:
                print(f"pair {pair} {side} failed with exit {completed.returncode}", flush=True)
                return completed.returncode
    run["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    run["load_after"] = [round(value, 2) for value in os.getloadavg()]
    (out / "run.json").write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")
    return 0


# ── Summary ───────────────────────────────────────────────────────────────────────

_DESCRIPTIONS: Final = {
    "git_version_ms": f"`git --version`, acquisition runner (median of {GIT_VERSION_LAUNCHES})",
    "git_version_spawn_ms": "  its spawn phase",
    "git_version_cleanup_ms": "  its cleanup phase",
    "gh_version_ms": f"`gh --version`, gh runner (median of {GH_VERSION_LAUNCHES})",
    "gh_version_spawn_ms": "  its spawn phase",
    "gh_version_cleanup_ms": "  its cleanup phase",
    "git_fetch_ms": "first fetch from a local bare remote into an empty store",
    "git_fetch_spawn_ms": "  its spawn phase",
    "git_refetch_ms": "refresh fetch, store already current",
    "gh_repo_ms": "GitHub read 1: the repository",
    "gh_pulls_ms": "GitHub read 2: ten closed pull requests",
    "gh_commit_ms": "GitHub read 3: one commit",
    "gh_reads_ms": "the three GitHub reads in sequence",
    "gh_reads_spawn_ms": "  their three spawn phases",
    "gh_reads_cleanup_ms": "  their three cleanup phases",
    "first_git_launch_ms": "the process's first Git launch (untimed warm-up)",
    "first_gh_launch_ms": "the process's first gh launch (untimed warm-up)",
}


def _load(path: Path) -> list[Json]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _stats(values: Sequence[float]) -> Json:
    return {
        "median": _median(values),
        "min": round(min(values), 3),
        "max": round(max(values), 3),
    }


def _summary(samples: Sequence[Json]) -> Json:
    by_pair: dict[int, dict[str, Json]] = {}
    for sample in samples:
        by_pair.setdefault(int(sample["pair"]), {})[str(sample["side"])] = sample
    complete = {pair: sides for pair, sides in sorted(by_pair.items()) if len(sides) == 2}
    measured = [pair for pair in complete if pair != 0]
    metrics: Json = {}
    if not complete:
        return {"measured_pairs": measured, "metrics": metrics}
    names = [
        name for name in _DESCRIPTIONS if name in complete[min(complete)]["control"]["metrics"]
    ]
    for name in names:
        rows: list[Json] = []
        for pair, sides in complete.items():
            control = float(sides["control"]["metrics"][name])
            candidate = float(sides["candidate"]["metrics"][name])
            rows.append(
                {
                    "pair": pair,
                    "warmup": pair == 0,
                    "first": "control" if sides["control"]["position"] == 0 else "candidate",
                    "control": control,
                    "candidate": candidate,
                    "diff": round(candidate - control, 3),
                    "ratio": round(candidate / control, 4) if control else None,
                }
            )
        kept = [row for row in rows if not row["warmup"]]
        if not kept:
            continue
        ratios = [float(row["ratio"]) for row in kept if row["ratio"] is not None]
        metrics[name] = {
            "description": _DESCRIPTIONS[name].strip(),
            "control": _stats([row["control"] for row in kept]),
            "candidate": _stats([row["candidate"] for row in kept]),
            "diff": _stats([row["diff"] for row in kept]),
            "median_ratio": round(statistics.median(ratios), 4) if ratios else None,
            "candidate_slower": sum(1 for row in kept if row["diff"] > 0),
            "pairs": rows,
        }
    return {"measured_pairs": measured, "metrics": metrics}


def _markdown(run: Json, summary: Json) -> str:
    sides = cast(dict[str, Json], run["sides"])
    host = cast(Json, run["host"])
    count = len(summary["measured_pairs"])
    lines = [
        "# Shutdown guardian launch cost, alternating pairs",
        "",
        f"- Host: {host.get('platform')}, {host.get('cpu', host.get('machine'))}, "
        f"{host.get('cpus')} CPUs, load {host.get('load')} before and "
        f"{run.get('load_after', '?')} after",
        f"- Git: {host.get('git')}; gh: {host.get('gh')}",
        f"- Control: `{sides['control']['head']}` (expect {sides['control']['expect']})",
        f"- Candidate: `{sides['candidate']['head']}` (expect {sides['candidate']['expect']})",
        f"- {count} measured pairs after 1 warm-up pair; {run['order']}",
        f"- Script SHA-256 `{run['script_sha256']}`, the same file in both checkouts",
        "",
        "Times are ms. diff is candidate minus control within a pair; ratio is candidate "
        "over control within a pair. `slower` counts pairs where the candidate took longer.",
        "",
        "| metric | control median | candidate median | median diff | median ratio "
        "| control min / max | candidate min / max | diff min / max | slower |",
        "|---|--:|--:|--:|--:|--:|--:|--:|--:|",
    ]
    metrics = cast(dict[str, Json], summary["metrics"])
    for name, metric in metrics.items():
        control, candidate, diff = metric["control"], metric["candidate"], metric["diff"]
        ratio = metric["median_ratio"]
        lines.append(
            f"| {name} | {control['median']:.2f} | {candidate['median']:.2f} "
            f"| {diff['median']:+.2f} | {'' if ratio is None else f'{ratio:.3f}'} "
            f"| {control['min']:.2f} / {control['max']:.2f} "
            f"| {candidate['min']:.2f} / {candidate['max']:.2f} "
            f"| {diff['min']:+.2f} / {diff['max']:+.2f} "
            f"| {metric['candidate_slower']}/{count} |"
        )
    lines += ["", "## Every pair", ""]
    for name, metric in metrics.items():
        lines += [
            f"<details><summary>{name}: {metric['description']}</summary>",
            "",
            "| pair | first | control | candidate | diff | ratio |",
            "|--:|---|--:|--:|--:|--:|",
        ]
        for row in metric["pairs"]:
            label = f"{row['pair']} (warm-up, discarded)" if row["warmup"] else str(row["pair"])
            ratio = "" if row["ratio"] is None else f"{row['ratio']:.3f}"
            lines.append(
                f"| {label} | {row['first']} | {row['control']:.2f} "
                f"| {row['candidate']:.2f} | {row['diff']:+.2f} | {ratio} |"
            )
        lines += ["", "</details>", ""]
    return "\n".join(lines)


def summarize(args: argparse.Namespace) -> int:
    out = Path(args.results).resolve()
    run = cast(Json, json.loads((out / "run.json").read_text()))
    samples = _load(out / "samples.jsonl")
    for sample in samples:
        if sample["head"] != run["sides"][sample["side"]]["head"]:
            raise SystemExit(f"pair {sample['pair']} {sample['side']} measured another commit")
    summary = _summary(samples)
    summary["run"] = run
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    text = _markdown(run, summary)
    (out / "summary.md").write_text(text + "\n")
    print(text)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0] if __doc__ else "")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("pairs", help="Alternate the two checkouts and record samples.")
    run.add_argument("--control", required=True, help="The checkout before the change.")
    run.add_argument("--candidate", required=True, help="The checkout with the change.")
    run.add_argument("--pairs", type=int, default=20, help="Measured pairs, after one warm-up.")
    run.add_argument("--expect", choices=["guardian", "unused"], required=True)
    run.add_argument("--repo", required=True, help="OWNER/NAME of a public repository.")
    run.add_argument("--commit", required=True, help="A commit of --repo to read.")
    run.add_argument("--out", required=True, help="Directory for run.json and samples.jsonl.")

    one = commands.add_parser("measure", help="One sample in this environment.")
    one.add_argument("--side", choices=["control", "candidate"], required=True)
    one.add_argument("--checkout", required=True)
    one.add_argument("--head", required=True)
    one.add_argument("--pair", type=int, required=True)
    one.add_argument("--position", type=int, required=True)
    one.add_argument("--expect", choices=["guardian", "absent", "unused"], required=True)
    one.add_argument("--repo", required=True)
    one.add_argument("--commit", required=True)
    one.add_argument("--out", required=True)

    report = commands.add_parser("summarize", help="Summarize a pairs directory.")
    report.add_argument("results")

    args = parser.parse_args(argv)
    if args.command == "pairs":
        return pairs(args)
    if args.command == "measure":
        return measure(args)
    return summarize(args)


if __name__ == "__main__":
    sys.exit(main())
