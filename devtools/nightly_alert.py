"""Open or update the tracked ``[Nightly] CI failure`` GitHub issue when Nightly fails.

Pure Python standard library so the ``alert`` job of ``.github/workflows/nightly.yml``
runs in seconds with only ``contents: read`` and ``issues: write`` and without installing
project dependencies.

    python3 -m devtools.nightly_alert
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from typing import Final, cast

ISSUE_TITLE: Final = "[Nightly] CI failure"
GH_TIMEOUT_S: Final = 60
PASSING_RESULTS: Final = frozenset({"success", "skipped"})


def failed_jobs(results_json: str) -> list[tuple[str, str]]:
    """Return sorted ``(job_name, result)`` pairs for non-passing Nightly jobs."""
    parsed: object = json.loads(results_json)
    if not isinstance(parsed, dict):
        raise ValueError("RESULTS must be a JSON object")
    needs = cast("dict[str, object]", parsed)
    failures: list[tuple[str, str]] = []
    for name, raw_entry in sorted(needs.items()):
        entry = cast("dict[str, object]", raw_entry) if isinstance(raw_entry, dict) else {}
        result = str(entry.get("result") or "unknown")
        if result not in PASSING_RESULTS:
            failures.append((str(name), result))
    return failures


def format_alert_body(
    *,
    run_id: str,
    run_url: str,
    commit_sha: str,
    failures: list[tuple[str, str]],
) -> str:
    """Format the issue or comment body summarizing a Nightly failure."""
    short_sha = commit_sha[:7] if commit_sha else "unknown"
    lines = [
        f"Nightly run [{run_id}]({run_url}) failed on commit `{short_sha}`.",
        "",
        "| Job | Result |",
        "| --- | --- |",
        *(f"| `{name}` | `{result}` |" for name, result in failures),
        "",
        "Investigate the failing job logs, file or update the tracking bead, and close this issue once Nightly is green again.",
    ]
    return "\n".join(lines) + "\n"


def _run_gh(*args: str) -> str:
    completed = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=GH_TIMEOUT_S,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: {completed.stderr.strip()}")
    return completed.stdout


def notify_failure(
    env: Mapping[str, str],
    *,
    ask: Callable[..., str] = _run_gh,
) -> int:
    """Open or comment on ``ISSUE_TITLE`` when *env* reports failed Nightly jobs."""
    try:
        repo = env["GH_REPO"]
        run_id = env["RUN_ID"]
        run_url = env["RUN_URL"]
        results_json = env["RESULTS"]
    except KeyError as exc:
        print(f"nightly-alert: missing environment variable {exc}", file=sys.stderr)
        return 1

    try:
        failures = failed_jobs(results_json)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"nightly-alert: invalid RESULTS JSON: {exc}", file=sys.stderr)
        return 1

    if not failures:
        print("nightly-alert: no failing jobs reported; skipping issue update.")
        return 0

    body = format_alert_body(
        run_id=run_id,
        run_url=run_url,
        commit_sha=env.get("COMMIT_SHA", ""),
        failures=failures,
    )

    try:
        raw_existing = ask(
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--search",
            f'"{ISSUE_TITLE}" in:title',
            "--json",
            "number,title",
            "--limit",
            "20",
        )
        parsed_issues: object = json.loads(raw_existing)
        existing_number: int | None = None
        if isinstance(parsed_issues, list):
            for raw_item in cast("list[object]", parsed_issues):
                if isinstance(raw_item, dict):
                    item = cast("dict[str, object]", raw_item)
                    if item.get("title") == ISSUE_TITLE and isinstance(item.get("number"), int):
                        existing_number = cast("int", item["number"])
                        break

        if existing_number is not None:
            ask("issue", "comment", str(existing_number), "--repo", repo, "--body", body)
            print(f"nightly-alert: commented on existing issue #{existing_number}.")
        else:
            ask("issue", "create", "--repo", repo, "--title", ISSUE_TITLE, "--body", body)
            print(f"nightly-alert: created issue {ISSUE_TITLE!r}.")
    except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"nightly-alert: failed to record issue: {exc}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    return notify_failure(os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
