"""Pre-release readiness check CLI (``make release-check``).

Verifies automated prerequisites for releasing either the Python package (``python``)
or the native macOS app (``macos``) from an immutable commit SHA, and prints the exact
remaining manual / operator steps documented in ``docs/dev-publishing.md``.

    python -m devtools.release_check --product python --commit <SHA>
    python -m devtools.release_check --product macos --commit <SHA>
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, cast

from devtools.app_contract import ContractError
from devtools.check_app_contract import APP, REQUIREMENT_FILE, runtime_floor
from devtools.rehearsal import REPOSITORY, WORKFLOWS, Product, matching_evidence
from devtools.release_plan import DEFAULT_MAIN_REF, ReleaseError

ROOT: Final = Path(__file__).resolve().parents[1]
GIT_TIMEOUT_S: Final = 30
GH_TIMEOUT_S: Final = 60

CheckStatus = Literal["PASS", "WARN", "FAIL"]
Json = dict[str, object]


@dataclass(frozen=True, slots=True)
class ReadinessItem:
    name: str
    status: CheckStatus
    detail: str


def _run_cmd(
    args: Sequence[str], *, cwd: Path = ROOT, timeout: int = GIT_TIMEOUT_S
) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            list(args),
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        return completed.returncode, completed.stdout.strip(), completed.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def _gh_api(endpoint: str) -> Json:
    rc, out, err = _run_cmd(["gh", "api", endpoint], timeout=GH_TIMEOUT_S)
    if rc != 0:
        raise RuntimeError(f"gh api {endpoint} failed: {err or out}")
    parsed: object = json.loads(out)
    if not isinstance(parsed, dict):
        raise RuntimeError(f"gh api {endpoint} returned non-object JSON")
    return cast("Json", parsed)


def _download(artifact_id: int) -> bytes:
    try:
        return subprocess.run(
            ["gh", "api", f"{REPOSITORY}/artifacts/{artifact_id}/zip"],
            cwd=ROOT,
            capture_output=True,
            check=True,
            timeout=GH_TIMEOUT_S,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"could not download evidence artifact {artifact_id}: {exc}") from exc


def _latest_workflow_status(
    workflow: str,
    *,
    ask: Callable[[str], Json],
    branch: str | None = None,
    head_sha: str | None = None,
) -> tuple[str, str]:
    query = "per_page=10"
    if branch:
        query += f"&branch={branch}"
    if head_sha:
        query += f"&event=push&head_sha={head_sha}"
    data = ask(f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs?{query}")
    runs = cast("list[object]", data.get("workflow_runs") or [])
    for raw in runs:
        if not isinstance(raw, dict):
            continue
        run = cast("Json", raw)
        if head_sha and (
            run.get("event") != "push"
            or run.get("head_sha") != head_sha
            or run.get("head_branch") != "main"
        ):
            continue
        status = str(run.get("status") or "")
        conclusion = str(run.get("conclusion") or "none")
        run_id = str(run.get("id") or "")
        if status == "completed" and conclusion == "success" and workflow == "ci.yml":
            attempt = run.get("run_attempt")
            if not run_id.isdecimal() or type(attempt) is not int or attempt < 1:
                return "failure", "CI run identity is missing"
            jobs = ask(f"{REPOSITORY}/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")
            verdicts = [
                cast("Json", job).get("conclusion")
                for job in cast("list[object]", jobs.get("jobs") or [])
                if isinstance(job, dict) and cast("Json", job).get("name") == "ci-ok"
            ]
            if verdicts != ["success"]:
                return "failure", f"run {run_id} attempt {attempt} lacks a green ci-ok verdict"
        if status == "completed":
            return conclusion, f"run {run_id} ({conclusion})"
        return status, f"run {run_id} ({status})"
    return "missing", "no matching workflow runs found"


def evaluate_readiness(
    *,
    root: Path = ROOT,
    product: Product = "python",
    commit: str = "HEAD",
    main_ref: str = DEFAULT_MAIN_REF,
    require_rehearsal: bool = False,
    ask: Callable[[str], Json] = _gh_api,
    download: Callable[[int], bytes] = _download,
) -> tuple[str, list[ReadinessItem]]:
    """Run all automated readiness checks for *product* at *commit*."""
    items: list[ReadinessItem] = []

    rc, sha, err = _run_cmd(
        ["git", "-C", str(root), "rev-parse", "--verify", f"{commit}^{{commit}}"]
    )
    if rc != 0:
        items.append(ReadinessItem("Commit SHA", "FAIL", f"cannot resolve {commit!r}: {err}"))
        return commit, items

    # 1. Working tree cleanliness.
    rc_st, st_out, _ = _run_cmd(["git", "-C", str(root), "status", "--porcelain"])
    if rc_st == 0 and not st_out:
        items.append(ReadinessItem("Working tree", "PASS", "clean"))
    else:
        items.append(ReadinessItem("Working tree", "WARN", "uncommitted changes present locally"))

    # 2. Commit on origin/main.
    rc_anc, _, _ = _run_cmd(["git", "-C", str(root), "merge-base", "--is-ancestor", sha, main_ref])
    if rc_anc == 0:
        items.append(ReadinessItem("Main ancestry", "PASS", f"{sha[:7]} is on {main_ref}"))
    else:
        items.append(ReadinessItem("Main ancestry", "FAIL", f"{sha[:7]} is not on {main_ref}"))

    # 3. Changelog queue empty for the target product.
    queue_rel = "changelog.d" if product == "python" else "apps/macos/changelog.d"
    rc_tree, tree_out, _ = _run_cmd(
        ["git", "-C", str(root), "ls-tree", "--name-only", sha, f"{queue_rel}/"]
    )
    if rc_tree == 0:
        entries = [Path(line).name for line in tree_out.splitlines() if line]
        leftover = [name for name in entries if name != "README.md"]
        if not leftover:
            items.append(
                ReadinessItem("Changelog queue", "PASS", f"{queue_rel}/ has no pending fragments")
            )
        else:
            items.append(
                ReadinessItem(
                    "Changelog queue",
                    "FAIL",
                    f"{queue_rel}/ has unreleased fragments: {', '.join(leftover)}",
                )
            )
    else:
        items.append(
            ReadinessItem("Changelog queue", "WARN", f"could not inspect {queue_rel}/ at {sha[:7]}")
        )

    # 4. Python [tool.uv.sources] empty.
    if product == "python":
        rc_py, py_text, _ = _run_cmd(["git", "-C", str(root), "show", f"{sha}:pyproject.toml"])
        if rc_py == 0:
            data = tomllib.loads(py_text)
            sources = cast(
                "Json",
                cast("Json", cast("Json", data.get("tool") or {}).get("uv") or {}).get("sources")
                or {},
            )
            if not sources:
                items.append(ReadinessItem("uv sources", "PASS", "[tool.uv.sources] is empty"))
            else:
                items.append(
                    ReadinessItem(
                        "uv sources", "FAIL", f"[tool.uv.sources] is set: {sorted(sources)}"
                    )
                )
        else:
            items.append(
                ReadinessItem("uv sources", "FAIL", f"could not read pyproject.toml at {sha[:7]}")
            )

    else:
        rc_floor, source, _ = _run_cmd(
            ["git", "-C", str(root), "show", f"{sha}:{APP}/{REQUIREMENT_FILE}"]
        )
        try:
            if rc_floor:
                raise ContractError(f"could not read the app's CLI minimum at {sha[:7]}")
            floor = runtime_floor(source)
            items.append(
                ReadinessItem(
                    "App CLI minimum",
                    "PASS" if floor.released else "FAIL",
                    f"metab {floor.minimum} marked {'released' if floor.released else 'pending'}",
                )
            )
        except ContractError as exc:
            items.append(ReadinessItem("App CLI minimum", "FAIL", str(exc)))

    # 5. GitHub Actions checks: ci.yml on commit, nightly.yml on main, rehearsal workflow.
    rehearsal_workflow = WORKFLOWS[product]
    for ci_workflow in ("ci.yml",) if product == "python" else ("ci.yml", "macos-app.yml"):
        try:
            ci_state, ci_note = _latest_workflow_status(
                ci_workflow, ask=ask, branch="main", head_sha=sha
            )
            if ci_state == "missing" and ci_workflow == "macos-app.yml":
                ci_note = matching_evidence("macos", sha, ask, download, mode="native-ci")
                ci_state = "success"
            items.append(
                ReadinessItem(
                    f"CI ({ci_workflow})",
                    "PASS" if ci_state == "success" else "FAIL",
                    ci_note,
                )
            )
        except (ReleaseError, RuntimeError, ValueError) as exc:
            items.append(ReadinessItem(f"CI ({ci_workflow})", "FAIL", str(exc)))

    try:
        nightly_state, nightly_note = _latest_workflow_status("nightly.yml", ask=ask, branch="main")
        items.append(
            ReadinessItem(
                "Nightly (nightly.yml)",
                "PASS" if nightly_state == "success" else "WARN",
                nightly_note,
            )
        )
    except RuntimeError as exc:
        items.append(ReadinessItem("Nightly (nightly.yml)", "WARN", str(exc)))

    try:
        reh_note = matching_evidence(product, sha, ask, download)
        items.append(ReadinessItem(f"Rehearsal ({rehearsal_workflow})", "PASS", reh_note))
    except (ReleaseError, RuntimeError, ValueError) as exc:
        items.append(
            ReadinessItem(
                f"Rehearsal ({rehearsal_workflow})",
                "FAIL" if require_rehearsal else "WARN",
                str(exc),
            )
        )

    return sha, items


def render_report(product: Product, sha: str, items: Sequence[ReadinessItem]) -> str:
    lines = [
        f"Release readiness check ({product}) for {sha}",
        "",
        "| Check | Status | Detail |",
        "| --- | --- | --- |",
        *(f"| {item.name} | {item.status} | {item.detail} |" for item in items),
        "",
        "Remaining operator steps (see docs/dev-publishing.md):",
    ]
    if product == "python":
        lines.extend(
            [
                f"1. Rehearse safely: gh workflow run release-rehearsal.yml --ref main -f commit_sha={sha}",
                "2. Require Python rehearsal evidence, review Nightly and run make test-live-github signed in.",
                "   Check performance, browser and Mac visuals, and offline upgrades with the rehearsed wheel.",
                f"3. Tag approved commit: gh api repos/jlevy/metabrowser/git/refs -f ref=refs/tags/vX.Y.Z -f sha={sha}",
                "4. Watch publish.yml succeed on PyPI, then create public GitHub Release with --verify-tag.",
                "5. Run post-release PyPI smoke test and fresh Agent Skill install verification.",
            ]
        )
    else:
        lines.extend(
            [
                f"1. If native CI skipped this commit, run gh workflow run macos-app.yml --ref main -f commit_sha={sha}",
                f"   Rehearse safely: gh workflow run macos-release-rehearsal.yml --ref main -f commit_sha={sha}",
                "2. Require app rehearsal evidence, review Nightly and run make test-live-github signed in.",
                "   Verify setup and upgrades with the qualified PyPI CLI minimum and review app notes.",
                f"3. Tag approved commit: gh api repos/jlevy/metabrowser/git/refs -f ref=refs/tags/macos-vX.Y.Z -f sha={sha}",
                "4. Watch macos-release.yml (check -> test -> sign -> draft), verify draft DMG + SHA-256, and publish with --latest=false.",
            ]
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check automated release readiness before tagging."
    )
    parser.add_argument("--product", choices=("python", "macos"), default="python")
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--main-ref", default=DEFAULT_MAIN_REF)
    parser.add_argument("--require-rehearsal", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    sha, items = evaluate_readiness(
        root=args.root,
        product=cast("Product", args.product),
        commit=args.commit,
        main_ref=args.main_ref,
        require_rehearsal=args.require_rehearsal,
    )
    print(render_report(cast("Product", args.product), sha, items))
    return 1 if any(item.status == "FAIL" for item in items) else 0


if __name__ == "__main__":
    raise SystemExit(main())
