"""The README demo's GitHub steps in ``explorations/gui-demo/demo.mjs``.

vidtk reaches no host, so ``demo.mjs --release``, ``--check-release``, and ``--prune``
run ``gh`` themselves (docs/dev-workflow.md, "Publishing a Demo From a Release"). These
tests run the real ``demo.mjs`` in a scratch repository, with ``GH_CLI`` and
``VIDTK_CLI`` pointing at stand-ins that log each call, and pin what the steps promise:
the README changes only after the host serves the whole set, no file on the release is
ever replaced, a release that cannot serve a set is refused before anything is sent,
and prune deletes nothing without ``--confirm``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.required_tools import require_git, require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
GUI_DEMO = REPO_ROOT / "explorations" / "gui-demo"
SET = "0123456789ab"
NAME = "metabrowser-demo"
MEMBERS = {"webp": 5, "gif": 7, "png": 3, "mp4": 11, "json": 2}
FILES = {f"{NAME}-{SET}.{ext}": size for ext, size in MEMBERS.items()}
# One `demo.mjs` run against the stand-ins took at most 0.8 s locally (2026-12-03), and
# the bound stays under tests/test_suite_gates.py's MAX_INNER_BOUND_S.
RUN_TIMEOUT_S = 30

# A stand-in vidtk: `prepare` writes the set and answers as vidtk does; `check` exits
# with FAKE_CHECK_STATUS; `embed --write` marks the README; `referenced` answers with
# FAKE_REFERENCED. Every call is logged.
FAKE_VIDTK = r"""
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
fs.appendFileSync(process.env.FAKE_LOG, JSON.stringify(["vidtk", ...args]) + "\n");
const command = args.find((a) => !a.startsWith("--"));
if (command === "prepare") {
  const out = args[args.indexOf("--out") + 1];
  const dir = path.join(out, "sets");
  fs.mkdirSync(dir, { recursive: true });
  const files = JSON.parse(process.env.FAKE_FILES);
  for (const [name, size] of Object.entries(files)) {
    fs.writeFileSync(path.join(dir, name), "x".repeat(size));
  }
  const tag = args[args.indexOf("--tag") + 1];
  const repo = args[args.indexOf("--repo") + 1];
  const base = `https://github.com/${repo}/releases/download/${tag}/`;
  const manifest = Object.keys(files).find((f) => f.endsWith(".json"));
  process.stdout.write(JSON.stringify({
    name: process.env.FAKE_NAME, set: process.env.FAKE_SET, dir,
    manifest: path.join(dir, manifest),
    members: Object.entries(files).map(([name, size]) => ({ name, size })),
    fallback: { role: "gif", reason: "under budget" },
    location: { baseUrl: base, release: tag, github: { repo, tag } },
    declaration: "docs/demos/metabrowser-demo.json", next: [], warnings: [],
  }));
} else if (command === "verify") {
  process.exit(Number(process.env.FAKE_VERIFY_STATUS ?? "0"));
} else if (command === "check") {
  process.exit(Number(process.env.FAKE_CHECK_STATUS ?? "0"));
} else if (command === "embed") {
  fs.appendFileSync("README.md", "embedded\n");
} else if (command === "referenced") {
  process.stdout.write(process.env.FAKE_REFERENCED ?? '{"unreferenced": [], "warnings": []}');
}
"""

# A stand-in gh over a JSON release in FAKE_GH_STATE, or no release when it is absent.
FAKE_GH = r"""#!/usr/bin/env node
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
fs.appendFileSync(process.env.FAKE_LOG, JSON.stringify(["gh", ...args]) + "\n");
const file = process.env.FAKE_GH_STATE;
if (!fs.existsSync(file)) {
  process.stderr.write("release not found\n");
  process.exit(1);
}
const state = JSON.parse(fs.readFileSync(file, "utf8"));
const [, verb, , ...rest] = args;
if (verb === "view") {
  process.stdout.write(JSON.stringify(state));
} else if (verb === "upload") {
  for (const f of rest.slice(0, rest.indexOf("--repo"))) {
    state.assets.push({ name: path.basename(f), size: fs.statSync(f).size });
  }
} else if (verb === "delete-asset") {
  state.assets = state.assets.filter((a) => a.name !== rest[0]);
}
fs.writeFileSync(file, JSON.stringify(state));
"""


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def demo(tmp_path: Path) -> Callable[..., tuple[subprocess.CompletedProcess[str], list[list[str]]]]:
    """A scratch repository holding demo.mjs, and a runner for its release modes."""

    require_node()
    require_git()
    repo = tmp_path / "repo"
    here = repo / "explorations" / "gui-demo"
    (here / "scenarios").mkdir(parents=True)
    for module in GUI_DEMO.glob("*.mjs"):
        shutil.copy(module, here / module.name)
    for scenario in (GUI_DEMO / "scenarios").glob("*.md"):
        (here / "scenarios" / scenario.name).write_text("")
    (repo / "README.md").write_text("# Demo\n")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(origin))
    _git(repo, "init", "--quiet", "--initial-branch=main")
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "start",
    )
    _git(repo, "add", "README.md")
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "-m",
        "readme",
    )
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "push", "--quiet", "origin", "main")
    vidtk = tmp_path / "vidtk.cjs"
    vidtk.write_text(FAKE_VIDTK)
    gh = tmp_path / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    state = tmp_path / "release.json"

    def run(
        *args: str,
        release: dict[str, object] | None = None,
        env: dict[str, str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        if release is not None:
            state.write_text(json.dumps(release))
        log.write_text("")
        result = subprocess.run(
            ["node", str(here / "demo.mjs"), *args],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=RUN_TIMEOUT_S,
            check=False,
            env={
                **os.environ,
                "GH_CLI": str(gh),
                "VIDTK_CLI": str(vidtk),
                "FAKE_LOG": str(log),
                "FAKE_GH_STATE": str(state),
                "FAKE_FILES": json.dumps(FILES),
                "FAKE_NAME": NAME,
                "FAKE_SET": SET,
                **(env or {}),
            },
        )
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return result, calls

    run.repo = repo  # type: ignore[attr-defined]
    run.state = state  # type: ignore[attr-defined]
    return run


def _release(assets: dict[str, int] | None = None, **facts: bool) -> dict[str, object]:
    return {
        "isDraft": facts.get("draft", False),
        "isImmutable": facts.get("immutable", False),
        "assets": [{"name": n, "size": s} for n, s in (assets or {}).items()],
    }


def _verbs(calls: list[list[str]]) -> list[str]:
    """Each call as its tool and command: `gh view`, `vidtk check`."""

    return [
        f"{c[0]} {next(a for a in c[1:] if not a.startswith('--') and a != 'release')}"
        for c in calls
    ]


def test_release_uploads_what_is_missing_and_embeds_only_after_the_check(demo) -> None:
    held = dict(list(FILES.items())[:2])
    sets = demo.repo / "attic/gui-demo/quick-macos-frame/sets"
    sets.mkdir(parents=True)
    (sets / f"{NAME}-{SET}.local.txt").write_text("local notes")
    result, calls = demo("--release", release=_release(held))

    assert result.returncode == 0, result.stderr
    assert _verbs(calls) == [
        "vidtk prepare",
        "vidtk verify",
        "gh view",
        "gh upload",
        "vidtk check",
        "vidtk embed",
    ]
    upload = next(c for c in calls if "upload" in c)
    sent = upload[upload.index("demos") + 1 : upload.index("--repo")]
    assert sorted(Path(a).name for a in sent) == sorted(set(FILES) - set(held))
    assert "--clobber" not in upload
    state = json.loads(demo.state.read_text())
    assert {a["name"]: a["size"] for a in state["assets"]} == FILES
    assert "embedded" in (demo.repo / "README.md").read_text()


def test_release_stops_before_contacting_github_when_the_recording_fails_verification(demo) -> None:
    result, calls = demo("--release", release=_release(), env={"FAKE_VERIFY_STATUS": "1"})

    assert result.returncode != 0
    assert "README demo verification failed before upload" in result.stderr
    assert _verbs(calls) == ["vidtk prepare", "vidtk verify"]


def test_release_of_a_set_already_there_uploads_nothing(demo) -> None:
    result, calls = demo("--release", release=_release(FILES))

    assert result.returncode == 0, result.stderr
    assert "gh upload" not in _verbs(calls)
    assert _verbs(calls)[-1] == "vidtk embed"


def test_release_leaves_the_readme_while_the_host_does_not_serve_the_set(demo) -> None:
    result, calls = demo("--release", release=_release(), env={"FAKE_CHECK_STATUS": "1"})

    assert result.returncode != 0
    assert "README is unchanged" in result.stderr
    assert "vidtk embed" not in _verbs(calls)
    assert (demo.repo / "README.md").read_text() == "# Demo\n"


@pytest.mark.parametrize(
    ("release", "said"),
    [
        pytest.param(None, "gh release create demos", id="missing"),
        pytest.param(_release(draft=True), "is a draft", id="draft"),
        pytest.param(_release(immutable=True), "is immutable", id="immutable"),
        pytest.param(_release({f"{NAME}-{SET}.gif": 1}), "delete-asset demos", id="other-bytes"),
    ],
)
def test_release_refuses_a_release_that_cannot_take_the_set(
    demo, release: dict[str, object] | None, said: str
) -> None:
    if release is None:
        demo.state.unlink(missing_ok=True)
    result, calls = demo("--release", release=release)

    assert result.returncode != 0
    assert said in result.stderr
    assert not {"gh upload", "vidtk check", "vidtk embed"} & set(_verbs(calls))


STALE = {"key": "metabrowser-demo-ffffffffffff", "files": ["old.webp", "old.json"]}


def test_prune_lists_without_deleting_unless_confirmed(demo) -> None:
    referenced = json.dumps({"unreferenced": [STALE], "warnings": []})
    release = _release({"old.webp": 1, "old.json": 1, **FILES})

    listed, calls = demo("--prune", release=release, env={"FAKE_REFERENCED": referenced})
    assert listed.returncode == 0, listed.stderr
    assert "gh delete-asset" not in _verbs(calls)
    assert "CONFIRM=1" in listed.stdout
    referenced_call = next(c for c in calls if "referenced" in c)
    assert "README.md" in referenced_call
    assert any(a.endswith("README.main.md") for a in referenced_call)

    pruned, calls = demo("--prune", "--confirm", env={"FAKE_REFERENCED": referenced})
    assert pruned.returncode == 0, pruned.stderr
    deleted = [c[c.index("delete-asset") + 2] for c in calls if "delete-asset" in c]
    assert deleted == STALE["files"]
    state = json.loads(demo.state.read_text())
    assert {a["name"] for a in state["assets"]} == set(FILES)
