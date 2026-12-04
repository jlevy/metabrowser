"""Admit one backend phase only when file-age membership cannot expire during it.

The guards are additional admission checks. They never change product performance
budgets, timestamps, payloads, equivalence checks, pair order, or retry decisions.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# Five exp-149 backend pairs completed in minutes. This fixed fifteen-minute
# admission ceiling leaves substantial headroom while keeping the next one-hour
# expiry outside an admitted phase. Expiration inside it causes refusal, not a
# wait or a smaller interval. A registered one-pair retry uses the same ceiling.
BACKEND_PHASE_SECONDS = 900
# Only newly created files' live expiry may be waited out; larger windows never are.
LIVE_WAIT_SECONDS = 120
# Keep cutoff equality and modest wall-clock adjustment away from both endpoints.
CLOCK_MARGIN_NS = 1_000_000_000
NANOSECONDS = 1_000_000_000
# The leader stays unreaped through the grace, reserving its PID/PGID until the
# final group signal. Reaping it early can leave a TERM-ignoring descendant live.
TERMINATION_GRACE_SECONDS = 5
TERMINATION_REAP_SECONDS = 5


def finite_windows(raw: dict[str, Any]) -> dict[str, int]:
    windows: dict[str, int] = {}
    for name, seconds in raw.items():
        if seconds is None:
            continue
        if (
            isinstance(seconds, bool)
            or not isinstance(seconds, (int, float))
            or not math.isfinite(seconds)
            or seconds <= 0
        ):
            raise ValueError(f"invalid finite recency window: {name}={seconds!r}")
        windows[name] = int(seconds * NANOSECONDS)
    if windows.get("live") != 90 * NANOSECONDS:
        raise ValueError("this protocol requires the installed 90-second live window")
    return windows


def installed_windows(support: Path) -> tuple[dict[str, int], dict[str, Any]]:
    code = (
        "import hashlib,inspect,json,sys; from pathlib import Path; "
        "import metabrowser.settings as settings; "
        "print(json.dumps({'windows':settings.RECENT_WINDOW_SECONDS,"
        "'python':sys.version,'settings_sha256':hashlib.sha256("
        "Path(inspect.getfile(settings)).read_bytes()).hexdigest()}))"
    )
    sources = {}
    for side in ("control", "candidate"):
        # -I excludes the candidate harness checkout and PYTHONPATH from imports.
        executable = support / f"{side}-env/bin/python"
        completed = subprocess.run(
            [str(executable), "-I", "-c", code],
            text=True, capture_output=True, check=True, timeout=30,
        )
        sources[side] = json.loads(completed.stdout)
    left = finite_windows(sources["control"]["windows"])
    right = finite_windows(sources["candidate"]["windows"])
    if left != right:
        raise ValueError("installed control and candidate age windows differ")
    return right, sources


def expiry_ns(mtime_ns: int, window_ns: int) -> int:
    # Production uses bisect_left at now-window: equality is still included.
    return mtime_ns + window_ns + 1


def scan(root: Path, windows: dict[str, int], manifest: Path) -> dict[str, Any]:
    started_ns = time.time_ns()
    started_mono_ns = time.monotonic_ns()
    threshold_ns = started_ns - CLOCK_MARGIN_NS
    digest = hashlib.sha256()
    counts = {"regular_files": 0, "directories": 0, "symlinks_excluded": 0, "special_excluded": 0}
    newest: dict[str, Any] | None = None
    minimum: dict[str, dict[str, Any] | None] = dict.fromkeys(windows)
    frontier = [root]
    with gzip.open(manifest, "wb", compresslevel=1) as output:
        while frontier:
            directory = frontier.pop()
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name)
            for entry in entries:
                metadata = entry.stat(follow_symlinks=False)
                relative = Path(entry.path).relative_to(root).as_posix()
                row = [
                    relative, metadata.st_mode, metadata.st_size, metadata.st_mtime_ns,
                    metadata.st_ctime_ns, metadata.st_ino, metadata.st_dev,
                ]
                encoded = (json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n").encode()
                digest.update(encoded)
                output.write(encoded)
                if stat.S_ISLNK(metadata.st_mode):
                    counts["symlinks_excluded"] += 1
                elif stat.S_ISDIR(metadata.st_mode):
                    counts["directories"] += 1
                    frontier.append(Path(entry.path))
                elif stat.S_ISREG(metadata.st_mode):
                    counts["regular_files"] += 1
                    mtime = metadata.st_mtime_ns
                    if newest is None or mtime > newest["mtime_ns"]:
                        newest = {"path": relative, "mtime_ns": mtime}
                    for key, duration in windows.items():
                        expires = expiry_ns(mtime, duration)
                        prior = minimum[key]
                        if expires > threshold_ns and (prior is None or expires < prior["expiry_ns"]):
                            minimum[key] = {"path": relative, "mtime_ns": mtime, "expiry_ns": expires}
                else:
                    counts["special_excluded"] += 1
    return {
        "started_wall_ns": started_ns,
        "finished_wall_ns": time.time_ns(),
        "elapsed_monotonic_ns": time.monotonic_ns() - started_mono_ns,
        "expiry_search_after_ns": threshold_ns,
        "counts": counts,
        "newest_regular_file": newest,
        "minimum_subsequent_expiry_by_window": minimum,
        "metadata_sha256": digest.hexdigest(),
        "metadata_manifest": manifest.name,
    }


def stability_errors(image: dict[str, Any], start_ns: int, deadline_ns: int) -> list[str]:
    failures = []
    if image["expiry_search_after_ns"] > start_ns - CLOCK_MARGIN_NS:
        failures.append("certificate does not cover the beginning of the guarded interval")
    for key, witness in image["minimum_subsequent_expiry_by_window"].items():
        if witness is not None and witness["expiry_ns"] <= deadline_ns + CLOCK_MARGIN_NS:
            failures.append(f"{key} expires at {witness['expiry_ns']} within the guarded interval: {witness['path']}")
    return failures


def terminate_group(process: subprocess.Popen[bytes]) -> None:
    """Stop one owned session without releasing its PGID before the final signal."""
    if process.returncode is not None:
        raise ValueError("cannot signal a process group after reaping its owned leader")
    try:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        # No poll/wait here: the leader may exit promptly while a child ignores
        # TERM. Its unreaped PID keeps this group identity reserved for SIGKILL.
        time.sleep(TERMINATION_GRACE_SECONDS)
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=TERMINATION_REAP_SECONDS)


def retained_tally_bounds(evidence: Path, phase: str, start: int, finish: int, pairs: int) -> dict[str, Any]:
    paths = sorted(evidence.glob(f"{phase}-pair-*-stock.raw"))
    if len(paths) != pairs:
        raise ValueError(f"expected {pairs} raw backend reports, found {len(paths)}")
    observed = []
    for path in paths:
        raw = json.loads(path.read_text())
        for slot in ("baseline", "candidate"):
            (run,) = raw["runs"][slot]
            bounds = run.get("final_tally_wall_ns")
            if (
                not isinstance(bounds, list) or len(bounds) != 2
                or any(not isinstance(value, int) or isinstance(value, bool) for value in bounds)
                or not start <= bounds[0] <= bounds[1] <= finish
                or not isinstance(run.get("final_tallies"), dict)
            ):
                raise ValueError(f"{path.name} {slot}: missing or out-of-interval raw tally evidence")
            observed.append({"raw": path.name, "slot": slot, "final_tally_wall_ns": bounds})
    return {"samples": observed, "minimum_ns": min(row["final_tally_wall_ns"][0] for row in observed),
            "maximum_ns": max(row["final_tally_wall_ns"][1] for row in observed)}


def run(args: argparse.Namespace, report: dict[str, Any]) -> int:
    support = args.support.resolve(strict=True)
    tree = support / f"project-{args.projects}"
    if tree.is_symlink() or not tree.is_dir():
        raise ValueError("corpus root must be a real directory, not a symlink")
    evidence = support / "evidence"
    prefix = f"age-stability-{args.phase}"
    windows, sources = installed_windows(support)
    report.update({"installed_window_sources": sources, "window_nanoseconds": windows})
    initial = scan(tree, windows, evidence / f"{prefix}-initial.jsonl.gz")
    report["initial"] = initial
    newest = initial["newest_regular_file"]
    if newest is None:
        raise ValueError("corpus has no regular files")
    wait_until = expiry_ns(newest["mtime_ns"], windows["live"]) + CLOCK_MARGIN_NS
    wait_started = time.monotonic_ns()
    report["live_wait_target_wall_ns"] = wait_until
    while (remaining := wait_until - time.time_ns()) > 0:
        available = LIVE_WAIT_SECONDS * NANOSECONDS - (time.monotonic_ns() - wait_started)
        if remaining > available:
            raise ValueError("freshest regular file cannot leave live within the fixed 120-second wait")
        time.sleep(min(remaining / NANOSECONDS, 5.0))
    report["live_wait_elapsed_ns"] = time.monotonic_ns() - wait_started
    before = scan(tree, windows, evidence / f"{prefix}-before.jsonl.gz")
    report["before"] = before
    if before["metadata_sha256"] != initial["metadata_sha256"]:
        raise ValueError("corpus metadata changed during the live wait/preflight")
    start_wall = time.time_ns()
    start_mono = time.monotonic_ns()
    deadline_wall = start_wall + BACKEND_PHASE_SECONDS * NANOSECONDS
    report.update({"capture_started_wall_ns": start_wall, "capture_started_monotonic_ns": start_mono,
                   "capture_deadline_wall_ns": deadline_wall})
    failures = stability_errors(before, start_wall, deadline_wall)
    if failures:
        raise ValueError("; ".join(failures))
    process = subprocess.Popen(args.command, start_new_session=True)
    report["launched"] = True
    try:
        remaining_seconds = BACKEND_PHASE_SECONDS - (time.monotonic_ns() - start_mono) / NANOSECONDS
        status = process.wait(timeout=max(0, remaining_seconds))
    except subprocess.TimeoutExpired:
        report["phase_timeout"] = True
        terminate_group(process)
        status = 124
    finish_mono = time.monotonic_ns()
    finish_wall = time.time_ns()
    report.update({"child_status": status, "capture_finished_wall_ns": finish_wall,
                   "capture_finished_monotonic_ns": finish_mono})
    duration = finish_mono - start_mono
    if duration > BACKEND_PHASE_SECONDS * NANOSECONDS or not start_wall <= finish_wall <= deadline_wall:
        failures.append("actual backend phase exceeded its certified interval")
    if abs((finish_wall - start_wall) - duration) > CLOCK_MARGIN_NS:
        failures.append("wall and monotonic clocks diverged beyond the one-second margin")
    after = scan(tree, windows, evidence / f"{prefix}-after.jsonl.gz")
    report["after"] = after
    if after["metadata_sha256"] != before["metadata_sha256"]:
        failures.append("corpus metadata changed across backend capture")
    try:
        report["retained_tally_bounds"] = retained_tally_bounds(
            evidence, args.phase, start_wall, finish_wall, args.pairs
        )
    except (KeyError, TypeError, ValueError) as error:
        failures.append(str(error))
    report["age_stability_valid"] = not failures
    report["admission_errors"] = failures
    if failures:
        return 2
    return status if status >= 0 else 128 - status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("support", type=Path)
    parser.add_argument("projects", type=int)
    parser.add_argument("--phase", required=True)
    parser.add_argument("--pairs", type=int, required=True)
    argv = sys.argv[1:]
    if "--" not in argv:
        parser.error("a backend command is required after --")
    separator = argv.index("--")
    args = parser.parse_args(argv[:separator])
    args.command = argv[separator + 1:]
    if not re.fullmatch(r"backend(?:-retry-[1-5])?", args.phase) or args.pairs not in (1, 5):
        parser.error("phase must be the original backend series or a registered single-pair retry")
    if not args.command:
        parser.error("a backend command is required after --")
    destination = args.support / "evidence" / f"age-stability-{args.phase}.json"
    if destination.exists():
        parser.error("refusing to overwrite a prior age-admission report")
    report: dict[str, Any] = {
        "protocol": "exp-152", "phase": args.phase, "pairs": args.pairs,
        "backend_phase_seconds": BACKEND_PHASE_SECONDS,
        "maximum_live_wait_seconds": LIVE_WAIT_SECONDS,
        "clock_margin_ns": CLOCK_MARGIN_NS,
        "symlink_policy": "lstat; do not follow any symlink; tally only regular files",
        "hidden_policy": "include all hidden regular files conservatively",
        "command": args.command, "launched": False, "age_stability_valid": False,
    }
    try:
        status = run(args, report)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["admission_errors"] = [f"{type(error).__name__}: {error}"]
        status = 2
    report["exit_status"] = status
    destination.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"report": destination.name, "exit_status": status,
                      "age_stability_valid": report["age_stability_valid"]}))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
