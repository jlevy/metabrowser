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

from devtools import app_contract
from devtools.app_contract import ContractError
from devtools.check_app_contract import APP, REQUIREMENT_FILE, runtime_floor
from devtools.rehearsal import REPOSITORY, WORKFLOWS, Product, matching_evidence
from devtools.release_plan import (
    DEFAULT_MAIN_REF,
    ReleaseError,
    changelog_section_problem,
    latest_changelog_version,
)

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
    version: str | None = None,
    allow_contract_fix: bool = False,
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

    # 3. Release notes and app-contract delta for the target product.
    if product == "python":
        try:
            prev_tag = app_contract.previous_release_tag(root, version)
            prev_tag_err: str | None = None
        except app_contract.ContractError as exc:
            prev_tag = None
            prev_tag_err = str(exc)

        rc_cl, cl_text, _ = _run_cmd(["git", "-C", str(root), "show", f"{sha}:CHANGELOG.md"])
        candidate_version: str | None = version
        if rc_cl != 0 or not cl_text.strip():
            items.append(ReadinessItem("Changelog", "FAIL", f"CHANGELOG.md missing at {sha[:7]}"))
        else:
            if candidate_version is None:
                topmost = latest_changelog_version(cl_text)
                if topmost is not None and (
                    prev_tag is None
                    or app_contract.parse_semver(topmost) > app_contract.parse_semver(prev_tag)
                ):
                    candidate_version = topmost
            if candidate_version is not None:
                problem = changelog_section_problem(cl_text, candidate_version)
                if problem is None:
                    items.append(
                        ReadinessItem(
                            "Changelog",
                            "PASS",
                            f"CHANGELOG.md has `## {candidate_version}` section",
                        )
                    )
                else:
                    items.append(ReadinessItem("Changelog", "FAIL", problem))
            else:
                latest_label = latest_changelog_version(cl_text) or "none"
                items.append(
                    ReadinessItem(
                        "Changelog",
                        "WARN",
                        f"latest CHANGELOG.md section is {latest_label} (prev tag {prev_tag or 'none'}); "
                        "draft `## X.Y.Z` or pass `--version` before tagging",
                    )
                )

        if prev_tag_err is not None:
            items.append(ReadinessItem("App contract", "FAIL", prev_tag_err))
        elif candidate_version is not None:
            try:
                delta, problems = app_contract.evaluate_release(
                    root,
                    candidate_version,
                    since=prev_tag,
                    head=sha,
                    allow_contract_fix=allow_contract_fix,
                )
            except app_contract.ContractError as exc:
                items.append(ReadinessItem("App contract", "FAIL", str(exc)))
            else:
                if problems:
                    items.append(ReadinessItem("App contract", "FAIL", "; ".join(problems)))
                elif delta is None:
                    items.append(
                        ReadinessItem(
                            "App contract", "PASS", f"no prior v* tag below {candidate_version}"
                        )
                    )
                elif delta.surface_changed:
                    items.append(
                        ReadinessItem(
                            "App contract",
                            "PASS",
                            f"declared surface changed since {delta.since_tag} (allowed for {candidate_version})",
                        )
                    )
                elif delta.golden_changed:
                    items.append(
                        ReadinessItem(
                            "App contract",
                            "PASS",
                            f"app-contract.txt changed since {delta.since_tag} (accepted for {candidate_version})",
                        )
                    )
                else:
                    items.append(
                        ReadinessItem("App contract", "PASS", f"unchanged since {delta.since_tag}")
                    )
        else:
            try:
                if prev_tag is None:
                    items.append(ReadinessItem("App contract", "PASS", "no prior v* tag"))
                else:
                    delta = app_contract.contract_delta(root, since=prev_tag, head=sha)
                    if delta.surface_changed:
                        items.append(
                            ReadinessItem(
                                "App contract",
                                "WARN",
                                f"declared surface changed since {prev_tag}; minor/major --version required",
                            )
                        )
                    elif delta.golden_changed:
                        items.append(
                            ReadinessItem(
                                "App contract",
                                "WARN",
                                f"app-contract.txt changed since {prev_tag}; pass --version "
                                "(and --allow-contract-fix for a patch bug fix)",
                            )
                        )
                    else:
                        items.append(
                            ReadinessItem("App contract", "PASS", f"unchanged since {prev_tag}")
                        )
            except app_contract.ContractError as exc:
                items.append(ReadinessItem("App contract", "FAIL", str(exc)))
    else:
        rc_ver, ver_text, _ = _run_cmd(
            ["git", "-C", str(root), "show", f"{sha}:apps/macos/VERSION"]
        )
        app_version = ver_text.strip()
        if rc_ver == 0 and app_version:
            notes_rel = f"apps/macos/release-notes/{app_version}.md"
            rc_notes, notes_text, _ = _run_cmd(
                ["git", "-C", str(root), "show", f"{sha}:{notes_rel}"]
            )
            if rc_notes == 0 and notes_text.strip():
                items.append(ReadinessItem("Release notes", "PASS", f"{notes_rel} present"))
            else:
                items.append(
                    ReadinessItem("Release notes", "FAIL", f"{notes_rel} missing or empty")
                )
        else:
            items.append(
                ReadinessItem("Release notes", "FAIL", f"apps/macos/VERSION missing at {sha[:7]}")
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
        detail = str(exc)
        if not require_rehearsal:
            detail = (
                f"{detail} (optional for routine releases; "
                "pass --require-rehearsal for pipeline changes)"
            )
        items.append(
            ReadinessItem(
                f"Rehearsal ({rehearsal_workflow})",
                "FAIL" if require_rehearsal else "WARN",
                detail,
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
                f"1. Tag approved commit directly: gh api repos/jlevy/metabrowser/git/refs -f ref=refs/tags/vX.Y.Z -f sha={sha}",
                "2. Watch publish.yml (cache-free _release-gate.yml -> publish-pypi -> verify-pypi); if it fails, fix forward under the next patch version (or rerun transient outages at the same tag).",
                "3. Create public GitHub Release with --verify-tag: gh release create vX.Y.Z --verify-tag --title 'CLI vX.Y.Z' --notes-file <notes>",
                "4. Run post-release PyPI smoke test and fresh Agent Skill install verification.",
                f"Optional (release-pipeline or packaging changes only): gh workflow run release-rehearsal.yml --ref main -f commit_sha={sha} and re-run with --require-rehearsal.",
            ]
        )
    else:
        lines.extend(
            [
                f"1. Tag approved commit directly: gh api repos/jlevy/metabrowser/git/refs -f ref=refs/tags/macos-vX.Y.Z -f sha={sha}",
                "2. Watch macos-release.yml (check -> cache-free test + PyPI CLI qualification -> sign -> draft); if it fails, fix forward under the next patch version (or rerun transient outages at the same tag).",
                "3. Mandatory physical-Mac XProtect check (~30 s): make macos-check-release TAG=macos-vX.Y.Z BUILT=ci EXPECTED_TEAM_ID=$EXPECTED_TEAM_ID",
                "4. Publish with gh release edit macos-vX.Y.Z --draft=false --latest=false, re-run make macos-check-release, and update apps/macos/PUBLISHED_RELEASE.json on main.",
                f"Optional (release-pipeline, packaging, or signing changes only): gh workflow run macos-release-rehearsal.yml --ref main -f commit_sha={sha} and re-run with --require-rehearsal (if native CI skipped a docs-only commit, dispatch macos-app.yml with -f commit_sha={sha}).",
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
    parser.add_argument(
        "--version",
        help="candidate semantic version X.Y.Z (defaults to topmost newer CHANGELOG.md heading)",
    )
    parser.add_argument(
        "--allow-contract-fix",
        action="store_true",
        help="confirm a golden-only app-contract.txt change on a patch release is a bug fix",
    )
    parser.add_argument("--require-rehearsal", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    sha, items = evaluate_readiness(
        root=args.root,
        product=cast("Product", args.product),
        commit=args.commit,
        main_ref=args.main_ref,
        version=args.version,
        allow_contract_fix=args.allow_contract_fix,
        require_rehearsal=args.require_rehearsal,
    )
    print(render_report(cast("Product", args.product), sha, items))
    return 1 if any(item.status == "FAIL" for item in items) else 0


if __name__ == "__main__":
    raise SystemExit(main())
