"""Fail the build when a CI workflow could drop a check and still go green.

A workflow is easy to change in a way every remaining job passes: drop an interpreter
from a matrix, a shard from a list, a tier from a job, or a whole job from the verdict.
The fast CI plan
(``docs/project/specs/done/plan-2026-12-23-fast-ci-and-release-engineering.md``)
defines the four-tier cadence and where each check runs. This holds
``.github/workflows/ci.yml`` to it:

- **Triggers.** It runs on a push to ``main`` and on every pull request, with no other
  ``branches``, ``paths``, or ``types`` filter.
- **Jobs.** ``plan``, ``lint`` (``lint-check`` and ``audit``), ``distribution``
  (``build`` and ``test-yaml-accelerator``), ``demo`` (``demo-check`` and ``demo-audit``), ``unit`` (``test-parallel``), ``goldens``
  (``test-goldens``), ``serial`` (``test-serial``), ``chrome`` (``test-chrome``),
  ``admitted-git`` (``test-admitted-git``), and ``ci-ok`` exist.
- **Interpreters.** ``unit``, ``goldens``, and ``serial`` read ``python-version`` from
  ``needs.plan.outputs.pythons``, and ``chrome`` reads from
  ``needs.plan.outputs.chrome-pythons``. The ``plan`` job's ``PYTHONS`` is every
  interpreter ``pyproject.toml``'s classifiers name plus the free-threaded build of the
  newest, and ``PR_CHROME_PYTHON`` is one of them.
- **Shards.** Every sharded tier step takes ``SHARD=${{ matrix.shard }}``, with the
  job's ``shard`` matrix the ``plan`` output ``SHARD_OUTPUTS`` names for it; no matrix
  has ``include`` or ``exclude``.
- **The Chrome tier.** The ``chrome`` job's one ``make`` step is ``CHROME_RUN``, the
  whole tier, and its only condition is ``JOB_IFS["chrome"]``.
- **Nothing silenced.** A ``make`` step is that one plain command with no shell around
  it, no job or step sets ``continue-on-error``, every job ``if:`` is in ``JOB_IFS``,
  and every step ``if:`` is ``CACHE_MISS_IF`` on ``admitted-git``'s non-``make`` steps.
  ``ci-ok`` needs every other job, runs ``if: ${{ !cancelled() }}``, and runs only
  ``VERDICT_RUN`` with ``RESULTS: ${{ toJSON(needs) }}`` plus ``CONFLICT`` and every
  ``RUN_*`` plan output.
- **Limits and concurrency.** Every matrix job has ``fail-fast: false``, every job sets
  ``timeout-minutes``, concurrency uses a fixed ``ci-yml-`` namespace, and only a pull
  request's run cancels in progress. ``plan`` checks out with ``fetch-depth: 0``.

It also checks ``.github/actions/*/action.y*ml`` and every workflow file for:

- shard matrices numbered ``1`` through ``N``;
- no ``pull_request_target`` or ``workflow_run`` trigger;
- declared least-privilege permissions (``ci.yml`` grants ``contents: read`` everywhere);
- ``persist-credentials: false`` on every checkout;
- no untrusted ``github.event`` / ``head_ref`` or ``env`` interpolation in ``run:`` or
  non-allowlisted ``with:`` fields;
- ``INSTALL_UV`` immediately before ``setup-uv`` and ``INSTALL_NODE`` immediately before
  ``setup-node`` (both in workflows and in local composite actions).

    python -m devtools.check_ci
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Final, cast

import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
WORKFLOWS: Final = Path(".github") / "workflows"
ACTIONS: Final = Path(".github") / "actions"
CI: Final = WORKFLOWS / "ci.yml"
NIGHTLY: Final = WORKFLOWS / "nightly.yml"
PUBLISH: Final = WORKFLOWS / "publish.yml"
RELEASE_GATE: Final = WORKFLOWS / "_release-gate.yml"

TIER_TARGETS: Final = ("test-parallel", "test-serial", "test-chrome", "test-goldens")
CHROME_TARGET: Final = "test-chrome"
SHARDED_TARGETS: Final = frozenset(
    {"test-parallel", "test-chrome", "test-goldens", "test-admitted-git"}
)
PLAN_PYTHONS: Final = "${{ fromJSON(needs.plan.outputs.pythons) }}"
PLAN_CHROME_PYTHONS: Final = "${{ fromJSON(needs.plan.outputs.chrome-pythons) }}"
SHARD_OUTPUTS: Final = {
    "unit": "unit-shards",
    "goldens": "goldens-shards",
    "chrome": "chrome-shards",
    "admitted-git": "admitted-git-shards",
}
PLAN_LIST: Final = "${{{{ fromJSON(needs.plan.outputs.{output}) }}}}"
PLAN_GITS: Final = PLAN_LIST.format(output="admitted-gits")
CONDITIONAL_JOBS: Final = (
    "distribution",
    "demo",
    "unit",
    "goldens",
    "serial",
    "chrome",
    "admitted-git",
)
RUN_OUTPUTS: Final = tuple(f"run-{job}" for job in CONDITIONAL_JOBS)
PLAN_OUTPUTS: Final = (
    "pythons",
    "chrome-pythons",
    "admitted-gits",
    *SHARD_OUTPUTS.values(),
    *RUN_OUTPUTS,
    "conflict",
)
STEP_OUTPUT: Final = "${{{{ steps.decide.outputs.{output} }}}}"
CHROME_RUN: Final = "make test-chrome SHARD=${{ matrix.shard }}"
MATRIX_PYTHON: Final = "${{ matrix.python-version }}"
PLAN_JOB: Final = "plan"
PLAN_RUN: Final = "python3 -m devtools.ci_gate plan"
VERDICT_JOB: Final = "ci-ok"
VERDICT_RUN: Final = "python3 -m devtools.ci_gate verdict"
VERDICT_RESULTS: Final = "${{ toJSON(needs) }}"
VERDICT_ENV: Final = {
    "RESULTS": VERDICT_RESULTS,
    "CONFLICT": "${{ needs.plan.outputs.conflict }}",
    **{
        f"RUN_{job.upper().replace('-', '_')}": f"${{{{ needs.plan.outputs.run-{job} }}}}"
        for job in CONDITIONAL_JOBS
    },
}
CHROME_JOB: Final = "chrome"
REQUIRED_JOBS: Final = {
    "lint": frozenset({"lint-check", "audit"}),
    "distribution": frozenset({"build", "test-yaml-accelerator"}),
    "demo": frozenset({"demo-check", "demo-audit"}),
    "admitted-git": frozenset({"test-admitted-git"}),
}
VERDICT_IF: Final = frozenset({"${{ !cancelled() }}"})
JOB_IFS: Final = {
    **{job: frozenset({f"needs.plan.outputs.run-{job} == 'true'"}) for job in CONDITIONAL_JOBS},
    VERDICT_JOB: VERDICT_IF,
}
CACHE_MISS_IF: Final = "steps.restore-git.outputs.cache-hit != 'true'"
CACHE_JOB: Final = "admitted-git"
CI_TRIGGERS: Final = {"push": {"branches": ["main"]}, "pull_request": None}
FORBIDDEN_TRIGGERS: Final = ("pull_request_target", "workflow_run")

WORKFLOW_PERMISSIONS: Final = {"contents": "read"}
READ_RUNS: Final = {"contents": "read", "actions": "read"}
WRITE_ISSUES: Final = {"contents": "read", "issues": "write"}
JOB_PERMISSIONS: Final = {
    "ci.yml": {},
    "nightly.yml": {"time-limits": READ_RUNS, "alert": WRITE_ISSUES},
}
WRITE_GRANTS: Final = {
    ("nightly.yml", "alert"): frozenset({"issues"}),
    ("publish.yml", "publish-pypi"): frozenset({"id-token"}),
    ("macos-release.yml", "draft"): frozenset({"contents", "id-token", "attestations"}),
}
CANCEL_IN_PROGRESS: Final = "${{ github.event_name == 'pull_request' }}"
CI_CONCURRENCY_PREFIX: Final = "ci-yml-"

CLASSIFIER: Final = re.compile(r"Programming Language :: Python :: (3\.\d+)")
OPEN_EXPRESSION: Final = "${{"
MATRIX_SHARD: Final = re.compile(r"SHARD=\$\{\{\s*matrix\.shard\s*\}\}/(\d+)")
PLAN_SHARD: Final = re.compile(r"SHARD=\$\{\{\s*matrix\.shard\s*\}\}(?![/\w])")
LITERAL_SHARD: Final = re.compile(r"(?P<part>.*?)\s*SHARD=(?P<index>\d+)/(?P<count>\d+)")
TARGET: Final = re.compile(r"[a-z][a-z0-9-]*")
UNTRUSTED: Final = re.compile(r"github(?:\.event(?:[.\[),]|$)|\.head_ref|\[|\)|,|$)", re.IGNORECASE)
TRUSTED_WITH: Final = frozenset(
    {"github.event.pull_request.head.sha", "github.event.release.tag_name"}
)
ENVIRONMENT: Final = re.compile(r"(?<![\w.])env(?:[.\[),]|$)", re.IGNORECASE)
SHELL: Final = re.compile(r"[;&|<>`$()\n]")
MAKE_WORD: Final = re.compile(r"\bmake\b")
SETUP_UV: Final = "astral-sh/setup-uv@"
INSTALL_UV: Final = "bash devtools/install_uv.sh {version} {checksum}"
SETUP_NODE: Final = "actions/setup-node@"
INSTALL_NODE: Final = "bash devtools/install_node.sh {version}"
SETUP_ENV_ACTION: Final = "./.github/actions/setup-env"

Json = dict[str, object]


def _mapping(value: object) -> Json:
    return cast("Json", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def load(path: Path) -> Json:
    try:
        document: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise RuntimeError(f"cannot read {path}: {error}") from error
    if not isinstance(document, dict):
        raise RuntimeError(f"{path} is not a workflow")
    return cast("Json", document)


def interpreters(root: Path) -> list[str]:
    """The classifiers' Python releases, oldest first, then the newest's free-threaded build."""

    project = _mapping(tomllib.loads((root / "pyproject.toml").read_text("utf-8")).get("project"))
    versions = sorted(
        {
            match[1]
            for line in _list(project.get("classifiers"))
            if (match := CLASSIFIER.fullmatch(str(line)))
        },
        key=lambda version: tuple(int(part) for part in version.split(".")),
    )
    return [*versions, f"{versions[-1]}t"] if versions else []


def jobs(workflow: Json) -> dict[str, Json]:
    return {str(name): _mapping(job) for name, job in _mapping(workflow.get("jobs")).items()}


def steps(job: Json) -> list[Json]:
    return [_mapping(step) for step in _list(job.get("steps"))]


def runs(job: Json) -> Iterator[str]:
    for step in steps(job):
        if isinstance(run := step.get("run"), str):
            yield run


def matrix(job: Json) -> Json:
    return _mapping(_mapping(job.get("strategy")).get("matrix"))


def _expression_spans(text: str) -> Iterator[tuple[int, int, str]]:
    """Each ``${{ … }}`` in *text*: its start, its end, and its body."""

    start = text.find(OPEN_EXPRESSION)
    while start != -1:
        body_start = start + len(OPEN_EXPRESSION)
        end, body_end = len(text), len(text)
        in_string = False
        for index in range(body_start, len(text)):
            if text[index] == "'":
                in_string = not in_string
            elif not in_string and text[index] == "}" and text[index - 1] == "}":
                end, body_end = index + 1, index - 1
                break
        yield start, end, text[body_start:body_end]
        start = text.find(OPEN_EXPRESSION, end)


def expressions(text: str) -> list[str]:
    """The body of each expression in *text*, ended as the runner ends it."""

    return [body for _, _, body in _expression_spans(text)]


def _blanked(text: str, placeholder: str) -> str:
    kept: list[str] = []
    position = 0
    for start, end, _ in _expression_spans(text):
        kept += [text[position:start], placeholder]
        position = end
    return "".join([*kept, text[position:]])


def make_targets(command: str) -> set[str]:
    """The targets each ``make`` line of a ``run:`` names; an expression names none."""

    found: set[str] = set()
    for line in command.splitlines():
        words = _blanked(line, "$").split()
        if words[:1] == ["make"]:
            found |= {
                word
                for word in words[1:]
                if not word.startswith("-") and not {"=", "$"} & set(word)
            }
    return found


def _targets_of(commands: Iterable[str]) -> set[str]:
    found: set[str] = set()
    for command in commands:
        found |= make_targets(command)
    return found


def _needs(job: Json) -> set[str]:
    needs = job.get("needs")
    return {needs} if isinstance(needs, str) else {str(name) for name in _list(needs)}


def _triggers(workflow: Json) -> object:
    return workflow.get("on", cast("dict[object, object]", workflow).get(True))


def _events(workflow: Json) -> set[str]:
    triggers = _triggers(workflow)
    if isinstance(triggers, str):
        return {triggers}
    if isinstance(triggers, list):
        return {str(event) for event in cast("list[object]", triggers)}
    return {str(event) for event in _mapping(triggers)}


def _uv_python(job: Json) -> object:
    for step in steps(job):
        uses = str(step.get("uses", ""))
        if uses.startswith("astral-sh/setup-uv@") or uses == SETUP_ENV_ACTION:
            given = _mapping(step.get("with"))
            if uses == SETUP_ENV_ACTION and str(given.get("include-uv", "true")) == "false":
                continue
            return given.get("python-version")
    return None


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in cast("dict[object, object]", value).values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in cast("list[object]", value):
            yield from _strings(item)


def untrusted(text: str, trusted: frozenset[str] = frozenset()) -> bool:
    """Whether an expression in *text*, other than one of *trusted*, reads the event."""

    for body in expressions(text):
        squeezed = re.sub(r"\s+", "", body)
        if squeezed.lower() not in trusted and UNTRUSTED.search(squeezed):
            return True
    return False


def reads_environment(text: str) -> bool:
    """Whether an expression in *text* reads the ``env`` context."""

    return any(ENVIRONMENT.search(re.sub(r"\s+", "", body)) for body in expressions(text))


def pr_chrome_python(ci: Json) -> object:
    """The ``plan`` job's ``PR_CHROME_PYTHON`` in ``ci.yml``, or ``None``."""

    for step in steps(jobs(ci).get(PLAN_JOB, {})):
        if "PR_CHROME_PYTHON" in (variables := _mapping(step.get("env"))):
            return variables["PR_CHROME_PYTHON"]
    return None


def _check_owned(name: str, workflow: Json) -> list[str]:
    """The rules ci.yml and nightly.yml both keep: limits, fail-fast, nothing silenced."""

    errors: list[str] = []
    for job_name, job in sorted(jobs(workflow).items()):
        where = f"{name} job {job_name}"
        if matrix(job) and _mapping(job.get("strategy")).get("fail-fast") is not False:
            errors.append(f"{where} must set fail-fast: false")
        if {"include", "exclude"} & set(matrix(job)):
            errors.append(f"{where}'s matrix must have no include or exclude")
        limit = job.get("timeout-minutes")
        if not isinstance(limit, int) or isinstance(limit, bool):
            errors.append(f"{where} must set timeout-minutes to a number of minutes")
        if "continue-on-error" in job:
            errors.append(f"{where} must not set continue-on-error")
        if any("continue-on-error" in step for step in steps(job)):
            errors.append(f"{where} has a step with continue-on-error")
    return errors


def _may_carry(job_name: str, condition: str, command: str) -> bool:
    """Whether a ci.yml step of *job_name* that runs *command* may run under *condition*."""

    if condition == CACHE_MISS_IF:
        return job_name == CACHE_JOB and not MAKE_WORD.search(command)
    return False


def _plain_make(command: str) -> bool:
    """Whether *command* is ``make``, target names, and ``SHARD=${{ matrix.shard }}``."""

    shard = "\0"
    words = PLAN_SHARD.sub(shard, command).split()
    return words[:1] == ["make"] and all(
        word == shard or TARGET.fullmatch(word) for word in words[1:]
    )


def _check_steps(found: dict[str, Json]) -> list[str]:
    """Each make step is that one plain command, and each condition is one this allows."""

    errors: list[str] = []
    for name, job in sorted(found.items()):
        condition = job.get("if")
        if condition is not None and str(condition) not in JOB_IFS.get(name, frozenset()):
            errors.append(f"ci.yml job {name} must not run under if: {condition}")
        for step in steps(job):
            run = step.get("run")
            command = run if isinstance(run, str) else ""
            condition = step.get("if")
            if condition is not None and not _may_carry(name, str(condition), command):
                errors.append(f"ci.yml job {name} has a step under if: {condition}")
            if not make_targets(command):
                if MAKE_WORD.search(command):
                    errors.append(
                        f"ci.yml job {name} runs `{command.strip()}`, a make with no target named"
                    )
                continue
            plain = _blanked(command.strip(), "EXPR")
            if not plain.startswith("make ") or SHELL.search(plain):
                errors.append(f"ci.yml job {name} must run `{command.strip()}` alone")
            elif not _plain_make(command):
                errors.append(
                    f"ci.yml job {name} runs `{command.strip()}`; a make step's words are "
                    "make, targets, and SHARD=${{ matrix.shard }}"
                )
            sharded = bool(make_targets(command) & SHARDED_TARGETS)
            if sharded and name in SHARD_OUTPUTS and not PLAN_SHARD.search(command):
                errors.append(
                    f"ci.yml job {name} runs `{command.strip()}` without its part; it takes "
                    "SHARD=${{ matrix.shard }}"
                )
    return errors


def _check_plan(plan: Json, expected: list[str]) -> list[str]:
    errors: list[str] = []
    environment: Json = {}
    ran_plan = False
    for step in steps(plan):
        if "PYTHONS" in (variables := _mapping(step.get("env"))):
            environment = variables
        if isinstance(step.get("run"), str) and str(step["run"]).strip() == PLAN_RUN:
            ran_plan = True
    if not ran_plan:
        errors.append(f"ci.yml {PLAN_JOB} job must run `{PLAN_RUN}`")
    try:
        pythons: object = json.loads(str(environment.get("PYTHONS", "")))
    except json.JSONDecodeError:
        pythons = None
    if pythons != expected:
        errors.append(f"ci.yml {PLAN_JOB} job's PYTHONS {pythons} must be {expected}")
    chrome_python = environment.get("PR_CHROME_PYTHON")
    if not isinstance(pythons, list) or chrome_python not in cast("list[object]", pythons):
        errors.append(f"ci.yml PR_CHROME_PYTHON {chrome_python!r} must be one of PYTHONS")
    outputs = _mapping(plan.get("outputs"))
    for output in PLAN_OUTPUTS:
        if outputs.get(output) != STEP_OUTPUT.format(output=output):
            errors.append(
                f"ci.yml {PLAN_JOB} job's output {output} must be "
                f"{STEP_OUTPUT.format(output=output)}"
            )
    checkouts = [
        step for step in steps(plan) if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    if not checkouts or any(
        _mapping(step.get("with")).get("fetch-depth") != 0 for step in checkouts
    ):
        errors.append(f"ci.yml {PLAN_JOB} job must check out with fetch-depth: 0")
    return errors


def check_ci(workflow: Json, expected: list[str]) -> list[str]:
    """What ``ci.yml`` gets wrong, given the interpreters the classifiers name."""

    errors = _check_owned("ci.yml", workflow)
    found = jobs(workflow)
    if not expected:
        errors.append("pyproject.toml names no Python release in its classifiers")
    if _triggers(workflow) != CI_TRIGGERS:
        errors.append(
            "ci.yml must run on a push to main and on every pull request, with no other "
            f"filter: {CI_TRIGGERS}"
        )
    for name, targets in sorted(REQUIRED_JOBS.items()):
        job = found.get(name)
        if job is None:
            errors.append(f"ci.yml has no {name} job")
        elif missing := sorted(targets - _targets_of(runs(job))):
            errors.append(f"ci.yml job {name} runs no `make {' '.join(missing)}`")
    errors += _check_steps(found)

    # The tiers, and the interpreters each runs on.
    tiered = {name: _targets_of(runs(job)) for name, job in found.items()}
    for target in TIER_TARGETS:
        if not any(target in targets for targets in tiered.values()):
            errors.append(f"ci.yml runs no `make {target}`")
    for name, targets in sorted(tiered.items()):
        job = found[name]
        for target in sorted(targets & set(TIER_TARGETS)):
            expected_pythons = PLAN_CHROME_PYTHONS if name == CHROME_JOB else PLAN_PYTHONS
            pythons = matrix(job).get("python-version")
            if pythons != expected_pythons:
                errors.append(
                    f"ci.yml job {name} runs {target} on {pythons}, not on the plan job's "
                    f"interpreters {expected_pythons}"
                )
            elif PLAN_JOB not in _needs(job) or _uv_python(job) != MATRIX_PYTHON:
                errors.append(
                    f"ci.yml job {name} must need {PLAN_JOB} and install {MATRIX_PYTHON} "
                    f"for {target}"
                )
    for name, output in sorted(SHARD_OUTPUTS.items()):
        job = found.get(name, {})
        wanted = PLAN_LIST.format(output=output)
        if matrix(job).get("shard") != wanted or PLAN_JOB not in _needs(job):
            errors.append(
                f"ci.yml job {name}'s shard matrix must be {wanted}, and it needs {PLAN_JOB}"
            )
    chrome = found.get(CHROME_JOB, {})
    if [command.strip() for command in runs(chrome) if MAKE_WORD.search(command)] != [CHROME_RUN]:
        errors.append(f"ci.yml job {CHROME_JOB} must run `{CHROME_RUN}` and no other make")
    if matrix(found.get(CACHE_JOB, {})).get("git") != PLAN_GITS:
        errors.append(f"ci.yml job {CACHE_JOB}'s git matrix must be {PLAN_GITS}")

    plan = found.get(PLAN_JOB)
    errors += [f"ci.yml has no {PLAN_JOB} job"] if plan is None else _check_plan(plan, expected)

    verdict = found.get(VERDICT_JOB)
    if verdict is None:
        errors.append(f"ci.yml has no {VERDICT_JOB} job")
    else:
        if missing := sorted(set(found) - {VERDICT_JOB} - _needs(verdict)):
            errors.append(
                f"ci.yml {VERDICT_JOB} must need every other job; it leaves out {missing}"
            )
        if verdict.get("if") not in VERDICT_IF:
            errors.append(f"ci.yml {VERDICT_JOB} must run if: ${{{{ !cancelled() }}}}")
        commands = [
            (str(step["run"]).strip(), _mapping(step.get("env")))
            for step in steps(verdict)
            if "run" in step
        ]
        if commands != [(VERDICT_RUN, VERDICT_ENV)]:
            errors.append(
                f"ci.yml {VERDICT_JOB} must run `{VERDICT_RUN}` and no other command, with "
                "RESULTS, CONFLICT, and every RUN_* plan output"
            )
    concurrency = _mapping(workflow.get("concurrency"))
    group = str(concurrency.get("group") or "")
    if not group.startswith(CI_CONCURRENCY_PREFIX):
        errors.append(
            f"ci.yml concurrency.group {group!r} must start with fixed namespace {CI_CONCURRENCY_PREFIX!r}"
        )
    if concurrency.get("cancel-in-progress") != CANCEL_IN_PROGRESS:
        errors.append(f"ci.yml concurrency must cancel in progress only {CANCEL_IN_PROGRESS}")
    return errors


def check_nightly(nightly: Json, ci: Json, expected: list[str] | None = None) -> list[str]:
    """What ``nightly.yml`` gets wrong: its rules, deep matrix coverage, and shared limits."""

    errors = _check_owned("nightly.yml", nightly)
    chrome_python = pr_chrome_python(ci)
    found = jobs(nightly)
    for name in ("serial", CHROME_JOB):
        job = found.get(name)
        if job is None:
            errors.append(f"nightly.yml has no {name} job")
            continue
        uses = _uv_python(job)
        if uses != chrome_python:
            errors.append(
                f"nightly.yml job {name} must install PR_CHROME_PYTHON, {chrome_python!r}, "
                f"not {uses!r}"
            )
    limit = found.get(CHROME_JOB, {}).get("timeout-minutes")
    wanted = jobs(ci).get(CHROME_JOB, {}).get("timeout-minutes")
    if limit != wanted:
        errors.append(f"nightly.yml job chrome's timeout-minutes {limit} must be ci.yml's {wanted}")

    # Deep compatibility coverage moved from main push to Nightly (D1).
    chrome_matrix = found.get("chrome-matrix")
    if chrome_matrix is None:
        errors.append("nightly.yml has no chrome-matrix job")
    else:
        covered = {str(v) for v in _list(matrix(chrome_matrix).get("python-version"))}
        if isinstance(chrome_python, str):
            covered.add(chrome_python)
        if expected is not None and (missing := sorted(set(expected) - covered)):
            errors.append(
                f"nightly.yml chrome + chrome-matrix must cover all interpreters {expected}; "
                f"missing {missing}"
            )
        if CHROME_TARGET not in _targets_of(runs(chrome_matrix)):
            errors.append("nightly.yml job chrome-matrix runs no `make test-chrome`")

    for job_name, target in (
        ("admitted-git", "test-admitted-git"),
        ("macos-tier", "test-macos"),
        ("live-github", "test-live-github-installation"),
    ):
        job = found.get(job_name)
        if job is None:
            errors.append(f"nightly.yml has no {job_name} job")
        elif target not in _targets_of(runs(job)):
            errors.append(f"nightly.yml job {job_name} runs no `make {target}`")

    alert = found.get("alert")
    if alert is None:
        errors.append("nightly.yml has no alert job")
    else:
        if missing := sorted(set(found) - {"alert"} - _needs(alert)):
            errors.append(f"nightly.yml alert must need every other job; it leaves out {missing}")
        if alert.get("if") not in VERDICT_IF:
            errors.append("nightly.yml alert must run if: ${{ !cancelled() }}")
    return errors


def _writes(permissions: object) -> set[str]:
    if permissions == "write-all":
        return {"all"}
    return {str(scope) for scope, level in _mapping(permissions).items() if str(level) == "write"}


def _check_step_list(where: str, job_steps: list[Json]) -> list[str]:
    """Validate step-level supply-chain and expression-injection invariants."""

    errors: list[str] = []
    for index, step in enumerate(job_steps):
        inputs = step.get("with")
        given = _mapping(inputs)
        before = job_steps[index - 1].get("run") if index else None
        ran = before.strip() if isinstance(before, str) else None
        uses = str(step.get("uses", "")).lower()
        if uses.startswith(SETUP_UV):
            wanted = INSTALL_UV.format(version=given.get("version"), checksum=given.get("checksum"))
            if ran != wanted:
                errors.append(f"{where} must run `{wanted}` just before setup-uv")
        if uses.startswith(SETUP_NODE):
            wanted = INSTALL_NODE.format(version=given.get("node-version"))
            if ran != wanted:
                errors.append(f"{where} must run `{wanted}` just before setup-node")
        checkout = str(step.get("uses", "")).startswith("actions/checkout@")
        if checkout and _mapping(inputs).get("persist-credentials") is not False:
            errors.append(f"{where} must check out with persist-credentials: false")
        if any(untrusted(text, TRUSTED_WITH) for text in _strings(inputs)):
            errors.append(
                f"{where} interpolates the event into a step's with:; pass it through env:"
            )
        if isinstance(command := step.get("run"), str):
            if untrusted(command):
                errors.append(
                    f"{where} interpolates the event into a run: line; pass it through env:"
                )
            if reads_environment(command):
                errors.append(f'{where} interpolates env into a run: line; read it as "$NAME"')
    return errors


def check_composite_action(name: str, action: Json) -> list[str]:
    """Validate local composite action steps (``.github/actions/*/action.yml``)."""

    runs_block = _mapping(action.get("runs"))
    if runs_block.get("using") != "composite":
        return []
    action_steps = [_mapping(step) for step in _list(runs_block.get("steps"))]
    return _check_step_list(f"action {name}", action_steps)


def check_workflow(name: str, workflow: Json) -> list[str]:
    """What any workflow gets wrong: shards, triggers, permissions, and untrusted input."""

    errors: list[str] = []
    events = _events(workflow)
    errors += [f"{name} must not run on {event}" for event in FORBIDDEN_TRIGGERS if event in events]
    allowed = JOB_PERMISSIONS.get(name)
    declared = workflow.get("permissions")
    if allowed is not None and declared != WORKFLOW_PERMISSIONS:
        errors.append(f"{name} permissions must be {WORKFLOW_PERMISSIONS}")
    for job_name, job in sorted(jobs(workflow).items()):
        where = f"{name} job {job_name}"
        granted = job.get("permissions")
        effective = granted if granted is not None else declared
        if effective is None:
            errors.append(f"{where} must declare its permissions, or the workflow its own")
        elif extra := sorted(
            _writes(effective) - WRITE_GRANTS.get((name, job_name), frozenset[str]())
        ):
            errors.append(f"{where} must not have write permission for {', '.join(extra)}")
        if allowed is not None:
            wanted = allowed.get(job_name)
            if wanted is not None and granted != wanted:
                errors.append(f"{where}'s permissions {granted} must be {wanted}")
            elif wanted is None and granted not in (None, WORKFLOW_PERMISSIONS):
                errors.append(f"{where}'s permissions {granted} must be the workflow's")
        values = matrix(job)
        for command in runs(job):
            for count in MATRIX_SHARD.findall(command):
                shards = list(range(1, int(count) + 1))
                if values.get("shard") != shards:
                    errors.append(
                        f"{where} runs SHARD=…/{count}, so its shard matrix must be {shards}"
                    )
        dealt: dict[str, list[tuple[int, int]]] = {}
        for value in values.values():
            for item in _list(value):
                if isinstance(item, str) and (shard := LITERAL_SHARD.fullmatch(item)):
                    dealt.setdefault(shard["part"], []).append(
                        (int(shard["index"]), int(shard["count"]))
                    )
        for part, parts in sorted(dealt.items()):
            counts = {count for _, count in parts}
            indices = sorted(index for index, _ in parts)
            if len(counts) != 1 or indices != list(range(1, counts.pop() + 1)):
                errors.append(
                    f"{where} deals {part} into shards {sorted(parts)}, not 1 through N of one N"
                )
        errors += _check_step_list(where, steps(job))
    return errors


def check_release_gate(release_gate: Json) -> list[str]:
    """Validate ``_release-gate.yml``: limits, fail-fast, and cache-free execution."""

    errors = _check_owned("_release-gate.yml", release_gate)
    if release_gate.get("permissions") != WORKFLOW_PERMISSIONS:
        errors.append(f"_release-gate.yml permissions must be {WORKFLOW_PERMISSIONS}")
    for job_name, job in sorted(jobs(release_gate).items()):
        where = f"_release-gate.yml job {job_name}"
        for step in steps(job):
            uses = str(step.get("uses", ""))
            given = _mapping(step.get("with"))
            if uses == SETUP_ENV_ACTION and given.get("cache-mode") != "none":
                errors.append(f"{where} must call {SETUP_ENV_ACTION} with cache-mode: none")
            if uses.lower().startswith(SETUP_UV) and given.get("enable-cache") is not False:
                errors.append(f"{where} must call setup-uv with enable-cache: false")
            if uses.lower().startswith(SETUP_NODE) and given.get("cache"):
                errors.append(f"{where} must not enable npm cache in release gate")
    return errors


MACOS_APP = WORKFLOWS / "macos-app.yml"
HEADER_LAYOUT_WEBKIT_TEST = Path("apps/macos/Tests/ShellCoreTests/HeaderLayoutWebKitTests.swift")
_WEBKIT_CSS_RE = re.compile(r'"(src/metabrowser/[^"\n]+\.css)"')


def check_macos_webkit_stylesheet_triggers(root: Path) -> list[str]:
    """Every stylesheet loaded by ``HeaderLayoutWebKitTests.swift`` must trigger ``macos-app.yml``."""

    test_path = root / HEADER_LAYOUT_WEBKIT_TEST
    workflow_path = root / MACOS_APP
    if not test_path.is_file() or not workflow_path.is_file():
        return []
    css_paths = sorted(set(_WEBKIT_CSS_RE.findall(test_path.read_text(encoding="utf-8"))))
    if not css_paths:
        return [f"{HEADER_LAYOUT_WEBKIT_TEST} lists no production stylesheet paths"]
    workflow = load(workflow_path)
    on_block = _mapping(_triggers(workflow))
    errors: list[str] = []
    for event in ("push", "pull_request"):
        paths = set(_list(_mapping(on_block.get(event)).get("paths")))
        for css in css_paths:
            if css not in paths:
                errors.append(
                    f"{MACOS_APP} on.{event}.paths is missing {css!r} loaded by {HEADER_LAYOUT_WEBKIT_TEST}"
                )
    return errors


def check_macos_app(workflow: Json) -> list[str]:
    """Validate ``macos-app.yml``: plan job depth, mode routing, limits, and cache-free dispatches."""

    errors: list[str] = []
    found = jobs(workflow)
    for job_name, job in sorted(found.items()):
        where = f"macos-app.yml job {job_name}"
        if matrix(job) and _mapping(job.get("strategy")).get("fail-fast") is not False:
            errors.append(f"{where} must set fail-fast: false")
        limit = job.get("timeout-minutes")
        if not isinstance(limit, int) or isinstance(limit, bool):
            errors.append(f"{where} must set timeout-minutes to a number of minutes")
        if "continue-on-error" in job or any("continue-on-error" in step for step in steps(job)):
            errors.append(f"{where} must not set continue-on-error")
    plan = found.get(PLAN_JOB)
    if plan is None:
        errors.append("macos-app.yml has no plan job")
    else:
        checkouts = [
            step
            for step in steps(plan)
            if str(step.get("uses", "")).startswith("actions/checkout@")
        ]
        if not checkouts or any(
            _mapping(step.get("with")).get("fetch-depth") != 0 for step in checkouts
        ):
            errors.append("macos-app.yml plan job must check out with fetch-depth: 0")
        if not any(
            isinstance(step.get("run"), str)
            and str(step["run"]).strip() == "python3 -m devtools.ci_gate macos-plan"
            for step in steps(plan)
        ):
            errors.append(
                "macos-app.yml plan job must run `python3 -m devtools.ci_gate macos-plan`"
            )
        if _mapping(plan.get("outputs")).get("mode") != "${{ steps.decide.outputs.mode }}":
            errors.append("macos-app.yml plan job must export mode from steps.decide.outputs.mode")

    for name, expected_if in (
        ("scripts", "needs.plan.outputs.mode == 'scripts-only'"),
        ("app", "needs.plan.outputs.mode == 'full'"),
    ):
        job = found.get(name)
        if job is None:
            errors.append(f"macos-app.yml has no {name} job")
            continue
        if PLAN_JOB not in _needs(job) or job.get("if") != expected_if:
            errors.append(f"macos-app.yml job {name} must need plan under if: {expected_if}")

    app_job = found.get("app")
    if app_job is not None:
        for step in steps(app_job):
            uses = str(step.get("uses", ""))
            if uses.startswith("actions/cache/"):
                condition = str(step.get("if") or "")
                if "github.event_name != 'workflow_dispatch'" not in condition:
                    errors.append(
                        f"macos-app.yml cache step {step.get('name')!r} must be skipped on workflow_dispatch"
                    )
    return errors


def check_publish(publish: Json) -> list[str]:
    """Validate ``publish.yml``: ``plan`` checks out full history for tag validation."""

    errors: list[str] = []
    plan = jobs(publish).get(PLAN_JOB)
    if plan is None:
        return [f"publish.yml has no {PLAN_JOB} job"]
    checkouts = [
        step for step in steps(plan) if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    if not checkouts or any(
        _mapping(step.get("with")).get("fetch-depth") != 0 for step in checkouts
    ):
        errors.append(f"publish.yml {PLAN_JOB} job must check out with fetch-depth: 0")
    return errors


def verify(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    actions_dir = root / ACTIONS
    if actions_dir.is_dir():
        for action_path in sorted(actions_dir.glob("*/action.y*ml")):
            errors += check_composite_action(action_path.parent.name, load(action_path))
    for path in sorted((root / WORKFLOWS).glob("*.y*ml")):
        errors += check_workflow(path.name, load(path))
    expected = interpreters(root)
    ci = load(root / CI)
    errors += check_ci(ci, expected)
    if (root / NIGHTLY).is_file():
        errors += check_nightly(load(root / NIGHTLY), ci, expected)
    if (root / PUBLISH).is_file():
        errors += check_publish(load(root / PUBLISH))
    if (root / RELEASE_GATE).is_file():
        errors += check_release_gate(load(root / RELEASE_GATE))
    if (root / MACOS_APP).is_file():
        errors += check_macos_app(load(root / MACOS_APP))
    errors += check_macos_webkit_stylesheet_triggers(root)
    return errors


def main() -> int:
    errors = verify()
    if errors:
        print("CI workflow checks failed:\n- " + "\n- ".join(errors), file=sys.stderr)
        return 1
    print("CI workflow checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
