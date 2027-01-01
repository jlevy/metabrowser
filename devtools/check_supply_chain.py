"""Check cross-file supply-chain invariants not covered by standard tools."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import cast

import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_NPMRC_SETTINGS = {
    "engine-strict=true",
    "ignore-scripts=true",
    "min-release-age=14",
    "package-lock=true",
    "save-exact=true",
}
NPM_ENGINE_RANGE = ">=11.10.0 <12"
DIRECT_DEPENDENCY_FIELDS = ("dependencies", "devDependencies", "optionalDependencies")
EXACT_NPM_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
FULL_SHA = re.compile(r"^[0-9a-fA-F]{40}$")
DOCKER_DIGEST = re.compile(r"^docker://[^@\s]+@sha256:[0-9a-fA-F]{64}$")
NPM_REGISTRY_PREFIX = "https://registry.npmjs.org/"
SHA512_PREFIX = "sha512-"
UV_COOL_OFF = "14 days"
ADMITTED_GIT_SCRIPT = "devtools/build_admitted_git.sh"
ADMITTED_GIT_PIN = re.compile(
    r"^\s*([0-9]+\.[0-9]+\.[0-9]+)\) sha256=([0-9a-f]{64}) ;;$", re.MULTILINE
)
ADMITTED_GIT_ROW = re.compile(
    r"^\| ([0-9]+\.[0-9]+\.[0-9]+) \|[^|\n]*\| `([0-9a-f]{64})` \|$", re.MULTILINE
)
# The plan job's Gits in ci.yml: every release main builds, and a pull request's one.
ADMITTED_GIT_MATRIX = re.compile(r"^\s*ADMITTED_GITS: '\[([^\]]*)\]'", re.MULTILINE)
PR_ADMITTED_GIT = re.compile(r'^\s*PR_ADMITTED_GIT: "([0-9.]+)"', re.MULTILINE)


def _read_json(path: Path) -> dict[str, object]:
    value: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"{path.name} must contain a JSON object")
    return cast(dict[str, object], value)


def _string_map(data: dict[str, object], field: str) -> dict[str, str]:
    return cast(dict[str, str], data.get(field, {}))


def _check_npm(root: Path, errors: list[str]) -> None:
    npmrc = set((root / ".npmrc").read_text(encoding="utf-8").splitlines())
    missing = sorted(REQUIRED_NPMRC_SETTINGS - npmrc)
    if missing:
        errors.append(f".npmrc is missing required settings: {missing}")

    package = _read_json(root / "package.json")
    if package.get("private") is not True:
        errors.append("package.json must set private to true")
    engines = _string_map(package, "engines")
    if not engines.get("node"):
        errors.append("package.json must declare a nonempty node engine")
    if engines.get("npm") != NPM_ENGINE_RANGE:
        errors.append(f"package.json must require npm {NPM_ENGINE_RANGE}")
    pins: list[str] = []
    for name in (".nvmrc", ".node-version"):
        path = root / name
        if not path.is_file():
            errors.append(f"{name} must exist")
            continue
        pins.append(path.read_text(encoding="utf-8").strip())
    if len(pins) == 2 and (not all(pins) or len(set(pins)) != 1):
        errors.append(".nvmrc and .node-version must match and be nonempty")

    for field in DIRECT_DEPENDENCY_FIELDS:
        dependencies = _string_map(package, field)
        for name, spec in dependencies.items():
            if EXACT_NPM_VERSION.fullmatch(spec) is None:
                errors.append(f"package.json {field}.{name} must use an exact version")

    lock = _read_json(root / "package-lock.json")
    packages_value = lock.get("packages")
    if not isinstance(packages_value, dict):
        errors.append("package-lock.json must contain a packages object")
        return
    packages = cast(dict[object, object], packages_value)
    for package_path, entry_value in packages.items():
        if package_path == "":
            continue
        if not isinstance(package_path, str) or not isinstance(entry_value, dict):
            errors.append("package-lock.json package entries must be objects")
            continue
        entry = cast(dict[str, object], entry_value)
        if not str(entry.get("resolved", "")).startswith(NPM_REGISTRY_PREFIX):
            errors.append(
                f"package-lock.json {package_path} must resolve from {NPM_REGISTRY_PREFIX}"
            )
        if not str(entry.get("integrity", "")).startswith(SHA512_PREFIX):
            errors.append(f"package-lock.json {package_path} must have sha512 integrity")


def _check_uv(root: Path, errors: list[str]) -> None:
    config = tomllib.loads((root / "uv.toml").read_text(encoding="utf-8"))
    if config.get("exclude-newer") != UV_COOL_OFF:
        errors.append(f"uv.toml must set exclude-newer to {UV_COOL_OFF}")


# The Plan for Publishing the macOS App (mb-yqrs): the release workflow's allowed shape.
MACOS_RELEASE_WORKFLOWS = frozenset({"macos-release.yml", "macos-release.yaml"})
MACOS_RELEASE_ENV = "macos-release"
MACOS_RELEASE_SIGN_ACTIONS = frozenset({"actions/checkout", "actions/upload-artifact"})
# Only plain scripts under apps/macos/scripts/ (no path traversal, no shell operators,
# no CR/VT whitespace) or plain `make macos-*` target invocations (no make flags or
# variable overrides like SHELL=python3).
MACOS_RELEASE_SIGN_RUN = re.compile(
    r"^(?:apps/macos/scripts/[A-Za-z0-9][A-Za-z0-9_-]*\.sh(?:[ \t]+[A-Za-z0-9._-]+)*|make[ \t]+macos-[a-z0-9-]+)$"
)
ALLOWED_SIGN_SHELLS = frozenset({"bash"})


def _obj_dict(value: object) -> dict[object, object] | None:
    return cast("dict[object, object]", value) if isinstance(value, dict) else None


def _obj_list(value: object) -> list[object] | None:
    return cast("list[object]", value) if isinstance(value, list) else None


def _workflow_events(data: dict[object, object]) -> object:
    # PyYAML 1.1 reads unquoted `on:` as boolean True.
    if "on" in data:
        return data["on"]
    return data.get(True)


def _job_environment_raw(job: dict[object, object]) -> str | None:
    env = job.get("environment")
    if isinstance(env, str):
        return env
    env_dict = _obj_dict(env)
    if env_dict is not None:
        name = env_dict.get("name")
        return str(name) if name is not None else None
    return None


def _is_macos_release_env(raw: str | None) -> bool:
    return raw is not None and raw.strip().lower() == MACOS_RELEASE_ENV


def _check_run_defaults(
    where: str, defaults: dict[object, object] | None, errors: list[str]
) -> None:
    if defaults is None:
        return
    run_defaults = _obj_dict(defaults.get("run"))
    if run_defaults is None:
        return
    shell = run_defaults.get("shell")
    if shell is not None and str(shell).strip() not in ALLOWED_SIGN_SHELLS:
        errors.append(f"{where} must not set defaults.run.shell to {shell!r}")
    if "working-directory" in run_defaults:
        errors.append(f"{where} must not set defaults.run.working-directory")


def _check_macos_release_workflow(
    path: Path, data: dict[object, object], errors: list[str]
) -> None:
    """Enforce the strict allowlist shape on macos-release.yml (mb-yqrs)."""
    triggers = _workflow_events(data)
    if triggers != {"push": {"tags": ["macos-v*"]}}:
        errors.append(
            f"{path.name}: macOS release workflow trigger must be push with tags ['macos-v*'] only"
        )

    workflow_env = _obj_dict(data.get("env")) or {}
    if workflow_env.get("MACOS_RELEASE_SIGNING_MODE") != "notarized":
        errors.append(f"{path.name}: tagged macOS releases require notarized signing")
    workflow_perms = data.get("permissions")
    if workflow_perms != {"contents": "read"}:
        errors.append(f"{path.name}: macOS release workflow permissions must be contents: read")

    _check_run_defaults(path.name, _obj_dict(data.get("defaults")), errors)

    jobs = _obj_dict(data.get("jobs"))
    if not jobs:
        errors.append(f"{path.name}: macOS release workflow must define jobs")
        return

    sign_jobs: list[tuple[str, dict[object, object]]] = []
    for name, raw_job in jobs.items():
        job = _obj_dict(raw_job)
        if job is None:
            continue
        steps_in_job = [
            step for raw in (_obj_list(job.get("steps")) or []) if (step := _obj_dict(raw))
        ]
        for scope in [job, *steps_in_job]:
            env = _obj_dict(scope.get("env")) or {}
            if "MACOS_RELEASE_SIGNING_MODE" in env:
                errors.append(f"{path.name}: job {name} must not override the signing mode")
        env_raw = _job_environment_raw(job)
        if env_raw is not None and "${{" in env_raw:
            errors.append(f"{path.name}: job {name} must not use a dynamic environment expression")
            continue
        if _is_macos_release_env(env_raw):
            sign_jobs.append((str(name), job))
    if len(sign_jobs) != 1:
        errors.append(
            f"{path.name}: macOS release workflow must have exactly one job using environment {MACOS_RELEASE_ENV}"
        )
        return

    sign_name, sign_job = sign_jobs[0]
    where = f"{path.name}: job {sign_name}"
    if sign_job.get("permissions") != {"contents": "read"}:
        errors.append(
            f"{where} using {MACOS_RELEASE_ENV} must declare permissions contents: read only"
        )
    test_job = _obj_dict(jobs.get("test"))
    if test_job is None:
        errors.append(f"{path.name}: missing read-only test job before signing")
    else:
        raw_needs = sign_job.get("needs")
        sign_needs = (
            {raw_needs}
            if isinstance(raw_needs, str)
            else {str(n) for n in (_obj_list(raw_needs) or [])}
        )
        if "test" not in sign_needs:
            errors.append(f"{where} must depend on the read-only test job before signing")
        test_runs = [
            str(step.get("run", ""))
            for raw_step in (_obj_list(test_job.get("steps")) or [])
            if (step := _obj_dict(raw_step)) is not None
        ]
        if not any(
            "devtools.check_app_contract qualify" in cmd and "--require-published" in cmd
            for cmd in test_runs
        ):
            errors.append(f"{path.name}: test must probe the published minimum before signing")
        if not any("make macos-test" in cmd for cmd in test_runs):
            errors.append(f"{path.name}: job test must run `make macos-test` before signing")
    if "container" in sign_job:
        errors.append(f"{where} must not run in a custom container")
    if "services" in sign_job:
        errors.append(f"{where} must not declare services")
    _check_run_defaults(where, _obj_dict(sign_job.get("defaults")), errors)

    steps = _obj_list(sign_job.get("steps"))
    if not steps:
        errors.append(f"{where} must define steps")
        return

    for raw_step in steps:
        step = _obj_dict(raw_step)
        if step is None:
            continue
        if "working-directory" in step:
            errors.append(f"{where} step must not override working-directory")
        shell = step.get("shell")
        if shell is not None and str(shell).strip() not in ALLOWED_SIGN_SHELLS:
            errors.append(f"{where} step must not override shell to {shell!r}")
        uses = step.get("uses")
        if isinstance(uses, str):
            action = uses.split("@", 1)[0]
            if action == "actions/checkout":
                inputs = _obj_dict(step.get("with")) or {}
                if inputs.get("ref") != "${{ github.sha }}" or inputs.get("fetch-depth") != 0:
                    errors.append(f"{where} must check out the push SHA and fetch release tags")
            if action not in MACOS_RELEASE_SIGN_ACTIONS:
                errors.append(f"{where} uses non-allowlisted action {uses}")
        run = step.get("run")
        if isinstance(run, str):
            command = run.strip()
            if (
                "\n" in command
                or "\r" in command
                or ".." in command
                or MACOS_RELEASE_SIGN_RUN.fullmatch(command) is None
            ):
                errors.append(
                    f"{where} must run only make macos-* or apps/macos/scripts/* commands: {command!r}"
                )


def _check_action_shas(label: str, text: str, errors: list[str]) -> None:
    uses = re.findall(r"^\s*-?\s*uses:\s+([^\s#]+)", text, re.MULTILINE)
    mutable: list[str] = []
    for use in uses:
        if use.startswith("./"):
            continue
        if use.startswith("docker://"):
            if DOCKER_DIGEST.fullmatch(use) is None:
                mutable.append(use)
            continue
        if "@" not in use or FULL_SHA.fullmatch(use.rsplit("@", 1)[1]) is None:
            mutable.append(use)
    if mutable:
        errors.append(f"{label}: GitHub Actions must use full commit SHAs: {mutable}")


def _check_workflows(root: Path, errors: list[str]) -> None:
    actions_dir = root / ".github" / "actions"
    if actions_dir.is_dir():
        for action_path in sorted(actions_dir.glob("*/action.y*ml")):
            label = action_path.relative_to(root).as_posix()
            _check_action_shas(label, action_path.read_text(encoding="utf-8"), errors)

    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        _check_action_shas(path.name, text, errors)

        workflow_data = _obj_dict(yaml.safe_load(text))
        if workflow_data is not None:
            if path.name in MACOS_RELEASE_WORKFLOWS:
                _check_macos_release_workflow(path, workflow_data, errors)
            else:
                jobs = _obj_dict(workflow_data.get("jobs"))
                if jobs is not None:
                    for job_name, raw_job in jobs.items():
                        job = _obj_dict(raw_job)
                        if job is None:
                            continue
                        env_raw = _job_environment_raw(job)
                        if env_raw is not None and "${{" in env_raw:
                            errors.append(
                                f"{path.name}: job {job_name} must not use a dynamic environment expression"
                            )
                        elif _is_macos_release_env(env_raw):
                            errors.append(
                                f"{path.name}: job {job_name} must not use environment {MACOS_RELEASE_ENV}"
                            )

        if path.name in {"release-rehearsal.yml", "macos-release-rehearsal.yml"} and workflow_data:
            if workflow_data.get("permissions") != {"contents": "read"}:
                errors.append(f"{path.name}: rehearsal workflow permissions must be contents: read")
            r_jobs = _obj_dict(workflow_data.get("jobs")) or {}
            for r_name, r_raw in r_jobs.items():
                r_job = _obj_dict(r_raw)
                if r_job is not None and _job_environment_raw(r_job) is not None:
                    errors.append(
                        f"{path.name}: rehearsal job {r_name} must not target a release environment"
                    )

        if path.name not in {"publish.yml", "publish.yaml"}:
            continue
        if "publish --trusted-publishing" not in text:
            errors.append(f"{path.name}: publish workflow requires uv trusted publishing")
        if re.search(r"^\s*workflow_dispatch\s*:", text, re.MULTILINE) is not None:
            errors.append(f"{path.name}: publish workflow must not allow workflow_dispatch")
        if workflow_data is not None:
            triggers = _workflow_events(workflow_data)
            if triggers != {"push": {"tags": ["v*"]}}:
                errors.append(
                    f"{path.name}: trusted publishing trigger must be push with tags ['v*'] only"
                )
            if workflow_data.get("permissions") != {"contents": "read"}:
                errors.append(f"{path.name}: publish workflow permissions must be contents: read")
            p_jobs = _obj_dict(workflow_data.get("jobs")) or {}
            pypi_jobs: list[tuple[str, dict[object, object]]] = []
            for p_name, p_raw in p_jobs.items():
                p_job = _obj_dict(p_raw)
                if p_job is None:
                    continue
                p_perms = _obj_dict(p_job.get("permissions"))
                if p_perms is not None and p_perms.get("contents") == "write":
                    errors.append(f"{path.name}: job {p_name} must not request contents: write")
                if (_job_environment_raw(p_job) or "").strip().lower() == "pypi":
                    pypi_jobs.append((str(p_name), p_job))
            if len(pypi_jobs) != 1:
                errors.append(
                    f"{path.name}: publish workflow must isolate environment pypi to exactly one job"
                )
            else:
                p_name, p_job = pypi_jobs[0]
                if p_job.get("permissions") != {"id-token": "write", "contents": "read"}:
                    errors.append(
                        f"{path.name}: job {p_name} must declare permissions id-token: write and contents: read only"
                    )
        if re.search(r"^\s*id-token:\s*write\s*(?:#.*)?$", text, re.MULTILINE) is None:
            errors.append(f"{path.name}: trusted publishing requires id-token: write")
        if re.search(r"^\s*environment:\s*\S+", text, re.MULTILINE) is None:
            errors.append(f"{path.name}: trusted publishing requires an environment")
        if "Smoke-test" in text and "from PyPI" in text and "--refresh-package" not in text:
            errors.append(f"{path.name}: post-publish smoke must refresh the package index")


def _check_admitted_git(root: Path, errors: list[str]) -> None:
    """The source-built CI Git: script pins, reviewed table, job matrix, and floors agree.

    Checked only where the build script exists, because the job is its only consumer.
    """
    script = root / ADMITTED_GIT_SCRIPT
    if not script.is_file():
        return
    pins = dict(ADMITTED_GIT_PIN.findall(script.read_text(encoding="utf-8")))
    if not pins:
        errors.append(f"{ADMITTED_GIT_SCRIPT} pins no Git release")
    reviewed = dict(
        ADMITTED_GIT_ROW.findall((root / "SUPPLY-CHAIN-SECURITY.md").read_text(encoding="utf-8"))
    )
    if reviewed != pins:
        errors.append(
            f"SUPPLY-CHAIN-SECURITY.md admitted Git table {reviewed} must match "
            f"{ADMITTED_GIT_SCRIPT} pins {pins}"
        )
    workflow = (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    matrix = ADMITTED_GIT_MATRIX.search(workflow)
    tested: set[str] = set(re.findall(r'"([0-9.]+)"', matrix.group(1))) if matrix else set()
    if not tested or not tested <= pins.keys():
        errors.append(f"ci.yml ADMITTED_GITS {sorted(tested)} must name pinned releases")
    gates = _read_json(root / "tests" / "fixtures" / "repository-cache" / "git-version-gates.json")
    for gate in cast(list[dict[str, object]], gates.get("gates", [])):
        if gate.get("name") != "acquisition":
            continue
        for field in ("minimum", "newest_patched"):
            floor = ".".join(str(part) for part in cast(list[int], gate.get(field, [])))
            if floor not in tested:
                errors.append(f"ci.yml ADMITTED_GITS must test the acquisition {field} {floor}")
        # A pull request builds one release while main is green: the floor itself.
        minimum = ".".join(str(part) for part in cast(list[int], gate.get("minimum", [])))
        on_pull_request = PR_ADMITTED_GIT.search(workflow)
        if on_pull_request is None or on_pull_request.group(1) != minimum:
            errors.append(f"ci.yml PR_ADMITTED_GIT must be the acquisition minimum {minimum}")


def verify_supply_chain(root: Path = ROOT) -> None:
    """Raise with all repository supply-chain policy violations."""
    errors: list[str] = []
    _check_npm(root, errors)
    _check_uv(root, errors)
    _check_workflows(root, errors)
    _check_admitted_git(root, errors)
    if errors:
        raise RuntimeError("Supply-chain policy violations:\n- " + "\n- ".join(errors))


def main() -> int:
    verify_supply_chain()
    print("Supply-chain checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
