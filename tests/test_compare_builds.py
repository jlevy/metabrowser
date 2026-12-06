"""Validity and equivalence guards for the installed-build comparator."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from devtools import compare_builds
from devtools.compare_builds import (
    comparison_failures,
    comparison_payload,
    differences,
    missing_required_fields,
    normalise,
    resolve_executable,
    resolve_tree,
    write_report,
)


def _equivalence(*, differences_found: int = 0) -> dict[str, Any]:
    return {
        channel: {
            "difference_count": differences_found,
            "differences": [],
            "missing_fields": {},
        }
        for channel in ("rows", "tallies")
    }


def _runs(*, progress_max_ms: float = 12.0, progress_samples: int = 3) -> dict[str, Any]:
    return {
        "baseline": [{}],
        "candidate": [
            {
                "tally_overlap_progress_max_ms": progress_max_ms,
                "tally_overlap_progress_samples": progress_samples,
            }
        ],
    }


def test_relative_tree_is_resolved_before_the_server_changes_directory(
    tmp_path: Path, monkeypatch: Any
) -> None:
    tree = tmp_path / "corpus"
    tree.mkdir()
    monkeypatch.chdir(tmp_path)

    assert resolve_tree("corpus") == tree.resolve()


def test_relative_executable_is_resolved_before_the_server_changes_directory(
    tmp_path: Path, monkeypatch: Any
) -> None:
    executable = tmp_path / "installed" / "bin" / "metab"
    executable.parent.mkdir(parents=True)
    executable.touch(mode=0o755)
    monkeypatch.chdir(tmp_path)

    assert resolve_executable("installed/bin/metab") == str(executable.resolve())


def test_normalise_preserves_list_order_and_nested_contract_fields() -> None:
    payload = {
        "tree": [{"path": "z"}, {"path": "a"}],
        "file_type_registry": {"schema_version": 4},
        "nested": {"duration_ms": 17, "version": "wire-v2"},
    }

    assert normalise(payload) == payload


def test_row_projection_ignores_only_the_separate_tally_channel() -> None:
    baseline = {
        "root": "/tree",
        "tree": [{"path": "a"}, {"path": "b"}],
        "summary": {"files": 2},
    }
    candidate = {
        "root": "/tree",
        "tree": [{"path": "a"}, {"path": "b"}],
        "summary": None,
    }

    assert comparison_payload("rows", baseline) == comparison_payload("rows", candidate)
    assert comparison_payload("tallies", baseline) != comparison_payload("tallies", candidate)


def test_tree_row_order_is_semantic() -> None:
    baseline = comparison_payload("rows", {"root": "/tree", "tree": [{"path": "a"}, {"path": "b"}]})
    candidate = comparison_payload(
        "rows", {"root": "/tree", "tree": [{"path": "b"}, {"path": "a"}]}
    )
    found: list[str] = []

    differences(normalise(baseline), normalise(candidate), "rows", found)

    assert found
    assert any("rows.tree[0].path" in item for item in found)


def test_required_fields_reject_two_equally_malformed_responses() -> None:
    assert missing_required_fields("rows", {}) == ["root", "tree"]
    assert missing_required_fields("tallies", []) == ["<object>"]


def test_comparison_is_valid_only_when_runs_corpus_and_answers_are_valid() -> None:
    report = {
        "corpus_unchanged": True,
        "equivalence": _equivalence(),
        "errors": [],
        "runs": _runs(),
    }

    assert comparison_failures(report) == []


def test_comparison_reports_every_invalidating_condition() -> None:
    equivalence = _equivalence(differences_found=2)
    equivalence["rows"]["missing_fields"] = {"candidate": ["tree"]}
    report = {
        "corpus_unchanged": False,
        "equivalence": equivalence,
        "errors": ["never settled"],
        "runs": _runs(),
    }

    failures = comparison_failures(report)

    assert "run failed: never settled" in failures
    assert "corpus changed during comparison" in failures
    assert any("rows response is missing required fields" in failure for failure in failures)
    assert "rows responses differ (2 found)" in failures
    assert "tallies responses differ (2 found)" in failures


def test_missing_equivalence_results_invalidate_the_comparison() -> None:
    failures = comparison_failures(
        {
            "corpus_unchanged": True,
            "equivalence": {"rows": _equivalence()["rows"]},
            "errors": [],
            "runs": _runs(),
        }
    )

    assert failures == ["tallies equivalence result is missing"]


def test_candidate_event_loop_stall_invalidates_the_comparison() -> None:
    failures = comparison_failures(
        {
            "corpus_unchanged": True,
            "equivalence": _equivalence(),
            "errors": [],
            "runs": _runs(progress_max_ms=350.0),
        }
    )

    assert failures == ["candidate tally-overlap progress latency 350.0 ms exceeds 200 ms"]


def test_missing_candidate_event_loop_samples_invalidate_the_comparison() -> None:
    failures = comparison_failures(
        {
            "corpus_unchanged": True,
            "equivalence": _equivalence(),
            "errors": [],
            "runs": _runs(progress_samples=0),
        }
    )

    assert failures == ["candidate tally-overlap progress measurement has no samples"]


def test_candidate_tally_overlap_error_invalidates_the_comparison() -> None:
    runs = _runs()
    runs["candidate"][0]["tally_overlap_error"] = "TimeoutError: timed out"
    failures = comparison_failures(
        {
            "corpus_unchanged": True,
            "equivalence": _equivalence(),
            "errors": [],
            "runs": runs,
        }
    )

    assert failures == ["candidate tally-overlap measurement failed: TimeoutError: timed out"]


def test_report_is_written_as_machine_readable_json(tmp_path: Path) -> None:
    output = tmp_path / "nested" / "comparison.json"
    report = {"valid": True, "timings": {"first_row": {"candidate": {"median": 1.2}}}}

    write_report(report, output)

    assert json.loads(output.read_text(encoding="utf-8")) == report


def test_later_live_tally_mismatch_invalidates_a_comparison(
    tmp_path: Path, monkeypatch: Any
) -> None:
    def run_once(command: list[str], tree: str, _poll: float, _deadline: float) -> dict[str, Any]:
        index = next(observations)
        return {
            **_runs()["candidate"][0],
            "final_tally_wall_ns": [index, index + 1],
            "final": {
                "rows": {"root": tree, "tree": []},
                "tallies": {
                    "root": tree,
                    "summary": {},
                    "tally_cache_status": "done",
                    "tree": [],
                    "recency_tallies": [["live", 0, int(index == 3 and command == ["candidate"])]],
                },
            },
        }

    observations = iter(range(4))
    output = tmp_path / "comparison.json"
    monkeypatch.setattr(compare_builds, "resolve_executable", lambda name: name)
    monkeypatch.setattr(compare_builds, "run_once", run_once)
    monkeypatch.setattr(
        compare_builds.subprocess, "run", lambda command, **_: SimpleNamespace(stdout=command[0])
    )

    result = compare_builds.main(
        [
            str(tmp_path),
            "--baseline",
            "baseline",
            "--candidate",
            "candidate",
            "--runs",
            "2",
            "--output",
            str(output),
        ]
    )

    report = json.loads(output.read_text())
    assert result == 1
    assert report["equivalence"]["tallies"]["difference_count"] == 0
    assert report["validation_errors"] == ["pair 2: tallies responses differ (1 found)"]
    baseline, candidate = (report["runs"][side][1] for side in ("baseline", "candidate"))
    assert baseline["final_tallies"]["recency_tallies"] == [["live", 0, 0]]
    assert candidate["final_tallies"]["recency_tallies"] == [["live", 0, 1]]
    assert baseline["final_tally_wall_ns"][1] == candidate["final_tally_wall_ns"][0]


def test_compare_builds_warmup_runs_before_pair_one_and_is_excluded_from_measurements(
    tmp_path: Path, monkeypatch: Any
) -> None:
    calls: list[str] = []

    def run_once(command: list[str], tree: str, _poll: float, _deadline: float) -> dict[str, Any]:
        side = command[0]
        calls.append(side)
        is_warmup = len(calls) <= 2
        return {
            **_runs()["candidate"][0],
            # Put an extreme first_row on warmup to prove it never enters timings or runs.
            "first_row": 99.0 if is_warmup else 0.12,
            "spawn_to_serving": 4.8 if is_warmup else 0.25,
            "index_done": 1.0,
            "final_tally_wall_ns": [1, 2],
            "final": {
                "rows": {"root": tree, "tree": []},
                "tallies": {
                    "root": tree,
                    "summary": {},
                    "tally_cache_status": "done",
                    "tree": [],
                    "recency_tallies": [],
                },
            },
        }

    output = tmp_path / "comparison.json"
    monkeypatch.setattr(compare_builds, "resolve_executable", lambda name: name)
    monkeypatch.setattr(compare_builds, "run_once", run_once)
    monkeypatch.setattr(
        compare_builds.subprocess, "run", lambda command, **_: SimpleNamespace(stdout=command[0])
    )

    result = compare_builds.main(
        [
            str(tmp_path),
            "--baseline",
            "baseline",
            "--candidate",
            "candidate",
            "--runs",
            "2",
            "--warmup",
            "--output",
            str(output),
        ]
    )

    report = json.loads(output.read_text(encoding="utf-8"))
    assert result == 0
    assert calls == ["baseline", "candidate", "baseline", "candidate", "baseline", "candidate"]
    assert report["warmup"]["enabled"] is True
    assert report["warmup"]["runs_per_build"] == 1
    assert report["warmup"]["excluded_from_measurements"] is True
    assert report["warmup"]["completed"]["baseline"]["ok"] is True
    assert report["warmup"]["completed"]["candidate"]["ok"] is True
    assert len(report["runs"]["baseline"]) == 2
    assert len(report["runs"]["candidate"]) == 2
    assert report["timings"]["first_row"]["candidate"]["max"] == 0.12
    assert report["timings"]["first_row"]["candidate"]["n"] == 2
