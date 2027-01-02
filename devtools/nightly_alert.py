"""Open, update, or close ``[Nightly] CI failure`` from Nightly job results.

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


def parse_job_results(results_json: str) -> dict[str, str]:
    """Parse ``toJSON(needs)`` into sorted ``{job_name: result}`` pairs."""
    parsed: object = json.loads(results_json)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("RESULTS must be a non-empty JSON object")
    needs = cast("dict[str, object]", parsed)
    results: dict[str, str] = {}
    for name, raw_entry in sorted(needs.items()):
        entry = cast("dict[str, object]", raw_entry) if isinstance(raw_entry, dict) else {}
        results[str(name)] = str(entry.get("result") or "unknown")
    return results


def failed_jobs(results_json: str) -> list[tuple[str, str]]:
    """Return sorted ``(job_name, result)`` pairs for non-passing Nightly jobs."""
    return [
        (name, result)
        for name, result in parse_job_results(results_json).items()
        if result not in PASSING_RESULTS
    ]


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
        "Investigate the failing job logs and file or update the tracking bead. "
        "This issue closes automatically once Nightly is green again.",
    ]
    return "\n".join(lines) + "\n"


def format_recovery_body(
    *,
    run_id: str,
    run_url: str,
    commit_sha: str,
) -> str:
    """Format the closing comment summarizing a green Nightly recovery run."""
    short_sha = commit_sha[:7] if commit_sha else "unknown"
    return (
        f"Nightly run [{run_id}]({run_url}) passed on commit `{short_sha}`. "
        "All upstream Nightly jobs passed; closing this issue.\n"
    )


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


def _find_open_issues(repo: str, *, ask: Callable[..., str]) -> list[int]:
    """Return open issue numbers matching ``ISSUE_TITLE`` exactly."""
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
    if not isinstance(parsed_issues, list):
        raise ValueError("gh issue list must return a JSON array")
    matches: list[int] = []
    for raw_item in cast("list[object]", parsed_issues):
        if isinstance(raw_item, dict):
            item = cast("dict[str, object]", raw_item)
            number = item.get("number")
            if (
                item.get("title") == ISSUE_TITLE
                and isinstance(number, int)
                and not isinstance(number, bool)
            ):
                matches.append(number)
    return matches


def reconcile_alert(
    env: Mapping[str, str],
    *,
    ask: Callable[..., str] = _run_gh,
) -> int:
    """Open/comment on ``ISSUE_TITLE`` on failure, or comment and close on recovery."""
    try:
        repo = env["GH_REPO"]
        run_id = env["RUN_ID"]
        run_url = env["RUN_URL"]
        results_json = env["RESULTS"]
    except KeyError as exc:
        print(f"nightly-alert: missing environment variable {exc}", file=sys.stderr)
        return 1

    try:
        job_results = parse_job_results(results_json)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"nightly-alert: invalid RESULTS JSON: {exc}", file=sys.stderr)
        return 1

    failures = [
        (name, result) for name, result in job_results.items() if result not in PASSING_RESULTS
    ]
    commit_sha = env.get("COMMIT_SHA", "")

    if not failures and "success" not in job_results.values():
        print("nightly-alert: all upstream jobs were skipped; leaving issues unchanged.")
        return 0

    try:
        open_issues = _find_open_issues(repo, ask=ask)
        if failures:
            body = format_alert_body(
                run_id=run_id,
                run_url=run_url,
                commit_sha=commit_sha,
                failures=failures,
            )
            if open_issues:
                existing_number = open_issues[0]
                ask("issue", "comment", str(existing_number), "--repo", repo, "--body", body)
                print(f"nightly-alert: commented on existing issue #{existing_number}.")
            else:
                ask("issue", "create", "--repo", repo, "--title", ISSUE_TITLE, "--body", body)
                print(f"nightly-alert: created issue {ISSUE_TITLE!r}.")
        elif not open_issues:
            print("nightly-alert: all jobs passed and no open issue exists; skipping.")
        else:
            body = format_recovery_body(
                run_id=run_id,
                run_url=run_url,
                commit_sha=commit_sha,
            )
            for issue_number in open_issues:
                ask("issue", "comment", str(issue_number), "--repo", repo, "--body", body)
                ask(
                    "issue",
                    "close",
                    str(issue_number),
                    "--repo",
                    repo,
                    "--reason",
                    "completed",
                )
                print(f"nightly-alert: closed recovered issue #{issue_number}.")
    except (
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        ValueError,
    ) as exc:
        print(f"nightly-alert: failed to reconcile issue: {exc}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    return reconcile_alert(os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
