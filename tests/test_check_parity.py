"""The parity checker is not trusted on its word.

A check that cannot fail is not a check, so each rule gets a table that breaks
it and must be reported with the surface named.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from devtools import check_parity
from tests.golden_harness import block
from tests.required_tools import needs_node

_HEADER = "| Surface | Status | CLI | Golden or reason |\n| --- | --- | --- | --- |\n"
_FUNCTIONAL_HEADER = (
    "| Aspect | Tier | Owner | Data inputs | CLI command | Golden or reason |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
)


def _write_registry(tmp_path: Path, rows: str) -> Path:
    doc = tmp_path / "registry.md"
    doc.write_text(
        f"# Registry\n\n{_HEADER}{rows}\n\n"
        f"## Functional UI parity\n\n{_FUNCTIONAL_HEADER}"
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |\n\n"
        "## Adding something\n",
        encoding="utf-8",
    )
    return doc


# The modes whose models the real registry must cover. A fixture registry declares no
# mode's model, so each test starts with none, and one about a mode's model names it.
_REAL_MODEL_MODES = dict(check_parity._MODEL_MODES)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(autouse=True)
def no_model_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_parity, "_MODEL_MODES", {})


@pytest.fixture
def no_registered_kinds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_parity, "registered_kinds", lambda: set())


@pytest.fixture
def only_tree(monkeypatch: pytest.MonkeyPatch, no_registered_kinds: None) -> None:
    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/tree"})


def test_a_registered_route_with_no_row_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    no_registered_kinds: None,
) -> None:
    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/tree", "/api/rollup"})
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |"),
    )

    problems = check_parity.check()

    assert any("/api/rollup" in problem and "no parity row" in problem for problem in problems)


def test_a_row_for_an_unregistered_route_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path,
            "| `/api/tree` | exempt | — | streaming |\n| `/api/gone` | exempt | — | streaming |",
        ),
    )

    problems = check_parity.check()

    assert any("/api/gone" in problem and "not registered" in problem for problem in problems)


def test_a_covered_row_naming_a_missing_golden_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `no-such.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "does not exist" in problem for problem in problems)


def test_a_covered_row_whose_golden_never_exercises_it_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """The library-versus-wire trap: a transcript that never names the route."""

    golden_dir = tmp_path / "golden"
    golden_dir.mkdir()
    (golden_dir / "unrelated.tryscript.md").write_text("$ metab . --walk\n", encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `unrelated.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_a_gap_row_is_rejected_outright(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """Gap rows were an allowance while the debt was paid down. It is gone."""

    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | gap | `--api` | `mb-1234` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "is not one of" in problem for problem in problems)


def test_an_exempt_row_without_a_reason_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    monkeypatch.setattr(
        check_parity, "REGISTRY_DOC", _write_registry(tmp_path, "| `/api/tree` | exempt | — | — |")
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "give a reason" in problem for problem in problems)


def test_a_blank_line_that_cuts_a_table_in_two_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    # Review A of #527, A19: a merge left a blank line in the functional table, and the
    # check passed while reading 115 of its 165 aspects.
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    paint = (
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |"
    )
    later = paint.replace("test.paint", "test.later")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(paint, f"{paint}\n\n{later}"), encoding="utf-8"
    )
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.later" in problem and "outside it" in problem for problem in problems)
    assert check_parity.stray_table_rows(doc.read_text(encoding="utf-8")) != []


def test_a_route_row_outside_its_table_or_listed_twice_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    row = "| `/api/tree` | exempt | — | streaming |"
    doc = _write_registry(tmp_path, f"{row}\n{row}")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "## Functional UI parity",
            "| `/api/stray` | exempt | — | streaming |\n\n## Functional UI parity",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("/api/tree" in problem and "more than once" in problem for problem in problems)
    assert any("/api/stray" in problem and "outside it" in problem for problem in problems)


def test_a_repeated_aspect_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    paint = (
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |"
    )
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(paint, f"{paint}\n{paint}"), encoding="utf-8"
    )
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.paint" in problem and "more than once" in problem for problem in problems)


def test_an_unknown_status_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | soon | `--api` | `mb-1234` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "is not one of" in problem for problem in problems)


def test_lint_check_runs_real_parity_check() -> None:
    """The real parity table runs in ``make lint-check`` (``devtools.lint``), not per-Python unit shards.

    Re-running ``check_parity.check()`` inside pytest added ~22.5 s to every Python unit
    leg on top of the ``lint`` job that already executes it. Pin that ``devtools.lint``
    invokes ``devtools.check_parity`` in ``--repo-checks`` mode so it cannot be dropped.
    """

    from devtools import lint as devtools_lint

    commands = devtools_lint._check_commands(repo_checks=True, changelog_base="HEAD")
    assert any(cmd[-2:] == ["-m", "devtools.check_parity"] for cmd in commands)


def test_a_functional_row_whose_cli_session_is_missing_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "session.tryscript.md",
        "```console\n$ node tests/dom/a-different-session.js\nOK\n```\n",
    )
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        "| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
        "`local-only` | `node tests/dom/filter-session.js` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("navigation.filter" in problem and "never runs" in problem for problem in problems)


@pytest.mark.parametrize(
    ("data_input", "expected"),
    [
        ("—", "must declare its data inputs"),
        ("`/api/not-registered`", "is not registered"),
        ("`/api/tree`", "is not route-parity covered"),
        ("`covered:/api/tree`", "malformed data input"),
        ("`transport-exempt:/api/tree`", "transport exemption is limited"),
        ("`transport-exempt:/api/stream`", "transport exemption is limited"),
        ("`local-only`, `/api/tree`", "cannot launder or accompany"),
    ],
)
def test_interaction_data_input_provenance_is_enforced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
    data_input: str,
    expected: str,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        "| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
        f"{data_input} | `node tests/dom/filter-session.js` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("navigation.filter" in problem and expected in problem for problem in problems)


def test_a_functional_command_named_only_in_prose_is_not_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "session.tryscript.md",
        "A manual example follows:\n$ node tests/dom/filter-session.js\n\n"
        "```console\n$ node tests/dom/a-different-session.js\nOK\n```\n",
    )
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        "| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
        "`local-only` | `node tests/dom/filter-session.js` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("navigation.filter" in problem and "never runs" in problem for problem in problems)


def test_a_functional_row_must_name_an_existing_source_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "`static/styles.css`",
        "`static/not-a-real-owner.js`",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.paint" in problem and "does not exist" in problem for problem in problems)


def test_a_functional_row_must_name_existing_golden_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        "| `navigation.filter` | data | `/api/tree` | `owned-route` | "
        "`metab root --api /api/tree` | "
        "`missing.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "does not exist" in problem for problem in problems
    )


def test_a_paint_exemption_without_a_specific_reason_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "fixture reason; `tests/test_check_parity.py`", "—"
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.paint" in problem and "specific reason" in problem for problem in problems)


def test_a_paint_exemption_must_name_existing_focused_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "tests/test_check_parity.py", "tests/not-a-real-test.py"
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.paint" in problem and "paint evidence" in problem for problem in problems)


def test_a_data_aspect_must_run_through_metab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "session.tryscript.md",
        "```console\n$ node tests/dom/filter-session.js\nOK\n```\n",
    )
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        "| `navigation.filter` | data | `/api/tree` | `owned-route` | "
        "`node tests/dom/filter-session.js` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "must run through metab" in problem
        for problem in problems
    )


def test_a_data_command_must_name_its_route_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    command = "metab root --api /api/recent"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `navigation.filter` | data | `/api/tree` | `owned-route` | `{command}` | "
        "`session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("navigation.filter" in problem and "route owner" in problem for problem in problems)


def test_data_semantics_cannot_launder_a_source_owner_through_any_metab_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    command = "metab root --api /api/tree"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | covered | — | `session.tryscript.md` |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `navigation.filter` | data | `static/tree-filter-model.js#apply` | "
        f"`owned-route` | `{command}` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "exactly one registered route owner" in problem
        for problem in problems
    )


def test_an_interaction_session_must_load_its_declared_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    command = "node tests/dom/recent-filter-session.js"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `navigation.filter` | interaction | `static/perf.js#measure` | `local-only` | "
        f"`{command}` | "
        "`session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "did not execute owner" in problem
        for problem in problems
    )


def test_an_owner_filename_in_session_source_is_not_execution_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    source_root = tmp_path / "src/metabrowser"
    owner = source_root / "static/tree-filter-model.js"
    owner.parent.mkdir(parents=True)
    owner.write_text(
        "function transition() { return 'done'; }\nwindow.Model = {transition};\n",
        encoding="utf-8",
    )
    session = tmp_path / "tests/dom/filter-session.js"
    session.parent.mkdir(parents=True)
    session.write_text(
        "// static/tree-filter-model.js is only a comment, not executed.\n"
        "console.log(JSON.stringify({functionalParity: {protocol: 1, executedOwners: "
        "['static/tree-filter-model.js']}}));\n",
        encoding="utf-8",
    )
    golden_dir = tmp_path / "tests/golden"
    command = "node tests/dom/filter-session.js"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n? 0\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
        f"`local-only` | `{command}` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)
    monkeypatch.setattr(check_parity, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check_parity, "SOURCE_ROOT", source_root)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "did not execute owner" in problem
        for problem in problems
    )


@needs_node
def test_importing_an_owner_does_not_prove_its_behavior_function_ran(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    source_root = tmp_path / "src/metabrowser"
    owner = source_root / "static/tree-filter-model.js"
    owner.parent.mkdir(parents=True)
    owner.write_text(
        "function transition() { return 'done'; }\nwindow.Model = {transition};\n",
        encoding="utf-8",
    )
    session = tmp_path / "tests/dom/filter-session.js"
    session.parent.mkdir(parents=True)
    session.write_text(
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const vm = require('node:vm');\n"
        "const root = path.resolve(__dirname, '../..');\n"
        "const filename = path.join(root, 'src/metabrowser/static/tree-filter-model.js');\n"
        "const sandbox = {window: {}}; sandbox.window = sandbox;\n"
        "vm.createContext(sandbox);\n"
        "vm.runInContext(fs.readFileSync(filename, 'utf8'), sandbox, {filename});\n"
        "console.log('{}');\n",
        encoding="utf-8",
    )
    golden_dir = tmp_path / "tests/golden"
    command = "node tests/dom/filter-session.js"
    # Tryscript omits a status marker for the normal zero-exit case.
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n{{}}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
        f"`local-only` | `{command}` | `session.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)
    monkeypatch.setattr(check_parity, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check_parity, "SOURCE_ROOT", source_root)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem
        and "did not execute owner function" in problem
        and "tree-filter-model.js#transition" in problem
        for problem in problems
    )


@needs_node
def test_checker_controlled_coverage_proves_a_declared_function_ran(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    problems = _interaction_problems(
        tmp_path,
        monkeypatch,
        source=(
            "function transition() { return 'done'; }\n"
            "function unrelated() { return 'other'; }\n"
            "window.Model = {transition, unrelated};\n"
        ),
        session_body="sandbox.Model.transition();",
        owner="static/tree-filter-model.js#transition",
    )

    assert problems == []


@needs_node
def test_executing_an_unrelated_function_does_not_credit_the_declared_symbol(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    problems = _interaction_problems(
        tmp_path,
        monkeypatch,
        source=(
            "function transition() { return 'done'; }\n"
            "function unrelated() { return 'other'; }\n"
            "window.Model = {transition, unrelated};\n"
        ),
        session_body="sandbox.Model.unrelated();",
        owner="static/tree-filter-model.js#transition",
    )

    assert any("did not execute owner function" in problem for problem in problems)


@needs_node
def test_a_missing_interaction_owner_function_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    problems = _interaction_problems(
        tmp_path,
        monkeypatch,
        source="function transition() { return 'done'; }\nwindow.Model = {transition};\n",
        session_body="sandbox.Model.transition();",
        owner="static/tree-filter-model.js#renamedTransition",
    )

    assert any(
        "tree-filter-model.js#renamedTransition" in problem
        and "does not appear in V8 coverage" in problem
        for problem in problems
    )


@needs_node
def test_a_duplicate_interaction_owner_function_is_ambiguous(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    problems = _interaction_problems(
        tmp_path,
        monkeypatch,
        source=(
            "function left() { function transition() { return 'left'; } return transition(); }\n"
            "function right() { function transition() { return 'right'; } return transition(); }\n"
            "window.Model = {left, right};\n"
        ),
        session_body="sandbox.Model.left(); sandbox.Model.right();",
        owner="static/tree-filter-model.js#transition",
    )

    assert any(
        "tree-filter-model.js#transition" in problem
        and "ambiguous across 2 source ranges" in problem
        for problem in problems
    )


def test_an_interaction_source_owner_must_name_a_function(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    problems = _interaction_problems(
        tmp_path,
        monkeypatch,
        source="function transition() { return 'done'; }\nwindow.Model = {transition};\n",
        session_body="sandbox.Model.transition();",
        owner="static/tree-filter-model.js",
    )

    assert any("must name an executed function as 'path.js#functionName'" in p for p in problems)


def test_coverage_filename_cannot_credit_different_vm_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    source_root = tmp_path / "src/metabrowser"
    owner = source_root / "static/tree-filter-model.js"
    owner.parent.mkdir(parents=True)
    owner.write_text(
        "function transition() { return 'production'; }\nwindow.Model = {transition};\n",
        encoding="utf-8",
    )
    session = tmp_path / "tests/dom/filter-session.js"
    session.parent.mkdir(parents=True)
    session.write_text(
        "const path = require('node:path');\n"
        "const vm = require('node:vm');\n"
        "const root = path.resolve(__dirname, '../..');\n"
        "const filename = path.join(root, 'src/metabrowser/static/tree-filter-model.js');\n"
        "vm.runInNewContext('window.Forged = true;', {window: {}}, {filename});\n",
        encoding="utf-8",
    )
    golden_dir = tmp_path / "tests/golden"
    command = "node tests/dom/filter-session.js"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
            "fixture reason; `tests/test_check_parity.py` |",
            "| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
            f"`local-only` | `{command}` | `session.tryscript.md` |",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)
    monkeypatch.setattr(check_parity, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check_parity, "SOURCE_ROOT", source_root)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "did not execute owner" in problem
        for problem in problems
    )


def _write_golden(golden_dir: Path, name: str, body: str) -> None:
    golden_dir.mkdir(exist_ok=True)
    (golden_dir / name).write_text(body, encoding="utf-8")


def _interaction_problems(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    source: str,
    session_body: str,
    owner: str,
) -> list[str]:
    source_root = tmp_path / "src/metabrowser"
    source_path = source_root / "static/tree-filter-model.js"
    source_path.parent.mkdir(parents=True)
    source_path.write_text(source, encoding="utf-8")
    session = tmp_path / "tests/dom/filter-session.js"
    session.parent.mkdir(parents=True)
    session.write_text(
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const vm = require('node:vm');\n"
        "const root = path.resolve(__dirname, '../..');\n"
        "const filename = path.join(root, 'src/metabrowser/static/tree-filter-model.js');\n"
        "const sandbox = {window: {}}; sandbox.window = sandbox;\n"
        "vm.createContext(sandbox);\n"
        "vm.runInContext(fs.readFileSync(filename, 'utf8'), sandbox, {filename});\n"
        f"{session_body}\n"
        "console.log('{}');\n",
        encoding="utf-8",
    )
    golden_dir = tmp_path / "tests/golden"
    command = "node tests/dom/filter-session.js"
    _write_golden(golden_dir, "session.tryscript.md", f"```console\n$ {command}\n{{}}\n```\n")
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
            "fixture reason; `tests/test_check_parity.py` |",
            f"| `navigation.filter` | interaction | `{owner}` | `local-only` | `{command}` | "
            "`session.tryscript.md` |",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)
    monkeypatch.setattr(check_parity, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check_parity, "SOURCE_ROOT", source_root)
    return check_parity.check()


def test_a_route_named_only_in_prose_is_not_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """A comment mentioning a route must not count as covering it."""

    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "prose.tryscript.md",
        "This is the transcript for `/api/tree`, which drives the nav panel.\n"
        "```console\n$ metab root --api /api/rollup\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `prose.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_a_route_named_in_a_command_is_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "direct.tryscript.md",
        "```console\n$ metab root --api '/api/tree?depth=1'\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `direct.tryscript.md` |"),
    )

    assert check_parity.check() == []


def test_a_route_command_may_set_its_environment_before_metab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """A transcript points one command at its own home without leaving metab behind."""

    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "environment.tryscript.md",
        "```console\n$ METABROWSER_CACHE_DIR=$PWD/home metab root --api /api/tree\n{}\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path, "| `/api/tree` | covered | `--api` | `environment.tryscript.md` |"
        ),
    )

    assert check_parity.check() == []


@pytest.mark.parametrize(
    "command",
    [
        "METABROWSER_CACHE_DIR=$PWD/home printf /api/tree",
        "METABROWSER_CACHE_DIR=$PWD/home",
        "--api=/api/tree metab root --api /api/rollup",
    ],
)
def test_an_environment_prefix_cannot_launder_another_command(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "environment.tryscript.md",
        f"```console\n$ {command}\n/api/tree\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path, "| `/api/tree` | covered | `--api` | `environment.tryscript.md` |"
        ),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_a_mode_that_resolves_a_route_internally_is_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    no_registered_kinds: None,
) -> None:
    """`--show` issues /api/file without naming it, so the mode is the evidence."""

    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/file"})
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "indirect.tryscript.md",
        "```console\n$ metab root --show README.md\n? 0\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path, "| `/api/file` | covered | `--show PATH` | `indirect.tryscript.md` |"
        ),
    )

    assert check_parity.check() == []


def test_a_mode_is_not_evidence_for_a_route_it_cannot_issue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """`--show` never issues /api/tree, so claiming it is false evidence."""

    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir, "indirect.tryscript.md", "```console\n$ metab root --show README.md\n```\n"
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path, "| `/api/tree` | covered | `--show PATH` | `indirect.tryscript.md` |"
        ),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_only_the_api_option_value_is_route_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "wrong-value.tryscript.md",
        "```console\n$ metab /api/tree --api /api/rollup\n{}\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path,
            "| `/api/tree` | covered | `--api` | `wrong-value.tryscript.md` |",
        ),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_a_registered_kind_without_console_output_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir()
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/tree"})
    monkeypatch.setattr(check_parity, "registered_kinds", lambda: {"markdown"})
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |"),
    )

    problems = check_parity.check()

    assert any("markdown" in problem and "golden console output" in problem for problem in problems)


def test_a_kind_named_only_in_prose_is_not_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "prose.tryscript.md",
        "A future selection should report kind: markdown.\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/tree"})
    monkeypatch.setattr(check_parity, "registered_kinds", lambda: {"markdown"})
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |"),
    )

    problems = check_parity.check()

    assert any("markdown" in problem and "golden console output" in problem for problem in problems)


@pytest.mark.parametrize(
    "command",
    [
        "printf /api/tree-spoof",
        "metab root --api /api/tree-spoof",
    ],
)
def test_a_route_suffix_or_non_metab_command_is_not_evidence(
    command: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "spoof.tryscript.md",
        f"```console\n$ {command}\n/api/tree-spoof\n? 0\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `spoof.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "never exercises it" in problem for problem in problems)


def test_a_nonzero_route_command_is_not_successful_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "failed.tryscript.md",
        "```console\n$ metab root --api /api/tree\nerror\n? 1\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `failed.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("/api/tree" in problem and "no successful exact" in problem for problem in problems)


def _in_process_block(command: str, exit_status: str = "0", stdout: str = "") -> str:
    return f"# {command}\nexit: {exit_status}\n--- stdout ---\n{stdout}--- stderr ---\n"


@pytest.mark.parametrize(
    ("transcript", "problem"),
    [
        (_in_process_block("metab root --api /api/tree --data body.json"), None),
        # One passing command among others is enough, as it is in a tryscript.
        (
            _in_process_block("metab root --walk")
            + _in_process_block("metab 'root' --api /api/tree"),
            None,
        ),
        (_in_process_block("metab root --api /api/tree", "1"), "no successful exact"),
        # A transcript writes a process that was killed with a word for its exit.
        (_in_process_block("metab root --api /api/tree", "killed"), "no successful exact"),
        (_in_process_block("metab root --api /api/treetop"), "never exercises it"),
        (_in_process_block("printf /api/tree"), "never exercises it"),
        # What a command printed is not a command that ran, whatever it looks like.
        (
            _in_process_block("metab root --walk", stdout="metab root --api /api/tree\n"),
            "never exercises it",
        ),
        # Nothing runs a console block in a `.txt`, so it is not evidence here.
        ("```console\n$ metab root --api /api/tree\n{}\n```\n", "never exercises it"),
    ],
    ids=[
        "exits-0",
        "second-of-two",
        "exits-1",
        "killed",
        "route-suffix",
        "another-program",
        "only-in-output",
        "console-block",
    ],
)
def test_a_named_in_process_golden_is_held_to_the_same_route_rules(
    transcript: str,
    problem: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(golden_dir, "session.txt", transcript)
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `session.txt` |"),
    )

    problems = check_parity.check()

    if problem is None:
        assert problems == []
    else:
        assert any("/api/tree" in found and problem in found for found in problems)


# One whole command as the gate reads it, printed by a command rather than run by one.
_PRINTED_COMMAND = "# metab root --api /api/tree\nexit: 0\n--- stdout ---\n"


def test_a_printed_command_header_reads_as_a_command_so_it_cannot_be_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """The gate cannot tell these apart, which is why ``block`` refuses to write one.

    Written by hand, the transcript below passes the gate on a route nothing ran. It
    cannot reach the gate that way: a test has to compare a ``.txt`` to what ``block``
    wrote, and ``check_goldens.py`` fails one no test compares.
    """

    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "session.txt",
        _in_process_block("metab root --walk", stdout=_PRINTED_COMMAND),
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `session.txt` |"),
    )

    assert check_parity.check() == []
    with pytest.raises(ValueError, match="2 command headers"):
        block("metab root --walk", 0, _PRINTED_COMMAND, "")


@pytest.mark.parametrize(
    ("stdout", "stderr", "sections"),
    [
        (_PRINTED_COMMAND, "", {}),
        (f"before\n{_PRINTED_COMMAND}after\n", "", {}),
        ("", _PRINTED_COMMAND, {}),
        ("", "", {"gh": _PRINTED_COMMAND.splitlines()}),
    ],
    ids=["stdout", "inside-stdout", "stderr", "section"],
)
def test_block_refuses_a_command_header_anywhere_after_its_own(
    stdout: str, stderr: str, sections: dict[str, list[str]]
) -> None:
    with pytest.raises(ValueError, match="2 command headers"):
        block("metab root --walk", 0, stdout, stderr, **sections)


@pytest.mark.parametrize(
    "stdout",
    [
        "metab root --api /api/tree\n",
        "# metab root --api /api/tree\n",
        "# metab root --api /api/tree\nexit: 0\n",
        "exit: 0\n--- stdout ---\n",
        "# metab root --api /api/tree\n--- stdout ---\n",
    ],
    ids=["command-alone", "line-alone", "no-stream-line", "no-command-line", "no-exit-line"],
)
def test_block_records_output_that_is_not_a_whole_command_header(stdout: str) -> None:
    recorded = block("metab root --walk", 0, stdout, "")

    assert recorded == f"# metab root --walk\nexit: 0\n--- stdout ---\n{stdout}--- stderr ---\n"


def test_block_refuses_a_command_line_that_does_not_read_as_one_command() -> None:
    """A line break in the command is the same ambiguity, from the other side."""

    with pytest.raises(ValueError, match="0 command headers"):
        block("metab root\n--walk", 0, "", "")
    with pytest.raises(ValueError, match="2 command headers"):
        block("metab root\nexit: 0\n--- stdout ---\n# metab root --api /api/tree", 0, "", "")


def test_a_failing_tryscript_is_supplemented_by_a_named_in_process_golden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    """The route that needs this: a subprocess shows it failing, in process it completes."""

    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "failed.tryscript.md",
        "```console\n$ metab root --api /api/tree\nstatus: 202\n? 1\n```\n",
    )
    _write_golden(golden_dir, "session.txt", _in_process_block("metab root --api /api/tree"))
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path, "| `/api/tree` | covered | `--api` | `failed.tryscript.md`, `session.txt` |"
        ),
    )

    assert check_parity.check() == []


@pytest.mark.parametrize(
    ("golden", "evidence"),
    [
        ("```console\n$ metab root --api /api/tree\n{}\n? 0\n```\n", True),
        # tryscript runs a `bash` fence as it runs a `console` one.
        ("```bash\n$ metab root --api /api/tree\n{}\n```\n", True),
        # An indented fence opens nothing, so tryscript never runs this command.
        ("  ```console\n  $ metab root --api /api/tree\n  {}\n  ```\n", False),
        ("```shell\n$ metab root --api /api/tree\n{}\n```\n", False),
        ("```console\n$ metab root --api /api/tree\n{}\n", False),
    ],
    ids=["console", "bash", "indented-fence", "other-info-string", "unclosed-fence"],
)
def test_only_a_block_tryscript_runs_is_evidence(
    golden: str,
    evidence: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(golden_dir, "block.tryscript.md", golden)
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | covered | `--api` | `block.tryscript.md` |"),
    )

    problems = check_parity.check()

    assert any("never exercises it" in problem for problem in problems) is not evidence


def test_an_error_golden_can_supplement_successful_route_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "success.tryscript.md",
        "```console\n$ metab root --api /api/tree\n{}\n? 0\n```\n",
    )
    _write_golden(
        golden_dir,
        "error.tryscript.md",
        "```console\n$ metab root --api /api/tree\nerror\n? 1\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(
            tmp_path,
            "| `/api/tree` | covered | `--api` | `success.tryscript.md`, `error.tryscript.md` |",
        ),
    )

    assert check_parity.check() == []


def test_an_unattached_kind_output_is_not_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "spoof.tryscript.md",
        "```console\n$ printf 'kind: markdown\\n'\nkind: markdown\n? 0\n```\n",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "registered_surfaces", lambda: {"/api/tree"})
    monkeypatch.setattr(check_parity, "registered_kinds", lambda: {"markdown"})
    monkeypatch.setattr(
        check_parity,
        "REGISTRY_DOC",
        _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |"),
    )

    problems = check_parity.check()

    assert any("markdown" in problem and "golden console output" in problem for problem in problems)


def test_a_source_owner_cannot_escape_the_production_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "`static/styles.css`",
            "`../../tests/test_check_parity.py`",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any("test.paint" in problem and "escapes" in problem for problem in problems)


def test_interaction_commands_cannot_smuggle_eval_before_a_session_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
) -> None:
    command = "node -e \"console.log('{}')\" tests/dom/recent-filter-session.js"
    golden_dir = tmp_path / "golden"
    _write_golden(
        golden_dir,
        "session.tryscript.md",
        f"```console\n$ {command}\n{{}}\n? 0\n```\n",
    )
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
            "fixture reason; `tests/test_check_parity.py` |",
            "| `navigation.filter` | interaction | `static/tree-filter-model.js#transition` | "
            f"`local-only` | `{command}` | `session.tryscript.md` |",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "navigation.filter" in problem and "must be exactly" in problem for problem in problems
    )


def _model_row_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: str, command: str, golden: str
) -> list[str]:
    monkeypatch.setattr(check_parity, "_MODEL_MODES", {"--present": "cli/present.py"})
    golden_dir = tmp_path / "golden"
    _write_golden(golden_dir, "present.tryscript.md", golden)
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    text = doc.read_text(encoding="utf-8").replace(
        "| `test.paint` | paint-exempt | `static/styles.css` | `local-only` | — | "
        "fixture reason; `tests/test_check_parity.py` |",
        f"| `app.present` | data | `{owner}` | `owned-model` | `{command}` | "
        "`present.tryscript.md` |",
    )
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_parity, "GOLDEN_DIR", golden_dir)
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)
    return [problem for problem in check_parity.check() if "app.present" in problem]


_PRESENT_COMMAND = "metab notes --present --dry-run --format json"


def test_a_model_a_mode_owns_is_covered_by_a_golden_that_runs_the_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    ran = f"```console\n$ {_PRESENT_COMMAND}\n{{}}\n? 0\n```\n"
    failed = f"```console\n$ {_PRESENT_COMMAND}\n{{}}\n? 3\n```\n"

    assert _model_row_problems(tmp_path, monkeypatch, "cli/present.py", _PRESENT_COMMAND, ran) == []
    assert any(
        "never runs successful CLI command" in problem
        for problem in _model_row_problems(
            tmp_path, monkeypatch, "cli/present.py", _PRESENT_COMMAND, failed
        )
    )


@pytest.mark.parametrize(
    ("owner", "command", "expected"),
    [
        # Only a module a mode owns, and only through that mode.
        ("cli/serve.py", _PRESENT_COMMAND, "an owned model must name exactly one module"),
        ("cli/present.py", "metab notes --walk --format json", "does not run the mode"),
        ("cli/present.py", "metab notes --present --api /api/tree", "cannot be shown by --api"),
    ],
)
def test_an_owned_model_cannot_be_credited_to_another_module_or_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    only_tree: None,
    owner: str,
    command: str,
    expected: str,
) -> None:
    golden = f"```console\n$ {command}\n{{}}\n? 0\n```\n"

    problems = _model_row_problems(tmp_path, monkeypatch, owner, command, golden)

    assert any(expected in problem for problem in problems), problems


def test_a_mode_that_owns_a_model_needs_a_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only_tree: None
) -> None:
    # The fixture registry has no `owned-model` row, as the real one would with both
    # `app.present-*` data rows deleted.
    monkeypatch.setattr(check_parity, "_MODEL_MODES", {"--present": "cli/present.py"})
    doc = _write_registry(tmp_path, "| `/api/tree` | exempt | — | streaming |")
    monkeypatch.setattr(check_parity, "REGISTRY_DOC", doc)

    problems = check_parity.check()

    assert any(
        "--present owns the model in 'cli/present.py'" in problem and "no 'owned-model'" in problem
        for problem in problems
    ), problems
