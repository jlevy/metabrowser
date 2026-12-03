"""Judge matched whole-release pairs. Keep the standard environment refusal intact."""

import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

BROWSER = ("ttfb_ms", "fcp_ms", "first_row_ms", "interaction_p95_ms", "walk_elapsed_ms")
BACKEND = ("spawn_to_serving", "first_row", "index_done")
BACKEND_DIAGNOSTICS = (
    "peak_rss_mb",
    "tally_overlap_tally_ms",
    "tally_overlap_progress_max_ms",
    "tally_overlap_competing_tally_max_ms",
)
TOLERANCE = 1.3
type Record = dict[str, Any]
type Pair = tuple[int | str, Record, Record]


def read_json(path: Path) -> Record:
    return json.loads(path.read_text())


def read_tsv(path: Path) -> list[dict[str, str]]:
    with path.open() as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def stats(values: list[float]) -> dict[str, float]:
    return {"minimum": min(values), "median": statistics.median(values), "maximum": max(values)}


def quantify(pairs: list[Pair], metrics: tuple[str, ...]) -> dict[str, Record]:
    summary = {}
    for metric in metrics:
        values = {pair: (control[metric], candidate[metric]) for pair, control, candidate in pairs}
        for left, right in values.values():
            if not all(
                isinstance(x, (int, float)) and math.isfinite(x) and x >= 0 for x in (left, right)
            ):
                raise ValueError(f"{metric}: invalid paired observations {left}, {right}")
        summary[metric] = {
            "control": stats([x[0] for x in values.values()]),
            "candidate": stats([x[1] for x in values.values()]),
            "pair_values": values,
            "candidate_over_control": {
                index: right / left if left else (1.0 if not right else "infinite")
                for index, (left, right) in values.items()
            },
            "slower_pairs": [
                index for index, (left, right) in values.items() if right > left * TOLERANCE
            ],
            "faster_pairs": [
                index for index, (left, right) in values.items() if left > right * TOLERANCE
            ],
        }
    return summary


def main() -> None:
    directory = Path(sys.argv[1])
    count = int(sys.argv[2])
    ledger = {
        row["measurement_run_id"]: row
        for row in map(json.loads, (directory / "browser-ledger.jsonl").read_text().splitlines())
    }
    grouped = {}
    for record in read_tsv(directory / "capture-manifest.tsv"):
        if record["status"] == "recorded":
            number, side = int(record["pair"]), record["side"]
            raw = read_json(directory / f"browser-{side}-{number}.json")
            grouped.setdefault(number, {})[side] = ledger[raw["measurement_run_id"]]
    browser_pairs = [
        (n, sides["control"], sides["candidate"])
        for n, sides in sorted(grouped.items())
        if set(sides) == {"control", "candidate"}
    ]
    if len(browser_pairs) < count:
        raise ValueError("Too few complete browser pairs")
    backend_report = read_json(directory / "backend.json")
    backend_pairs = [
        (i, *rows)
        for i, rows in enumerate(
            zip(
                backend_report["runs"]["baseline"], backend_report["runs"]["candidate"], strict=True
            ),
            1,
        )
    ]
    if len(backend_pairs) != count:
        raise ValueError("Incomplete backend pairs")

    if "--backend-retries" in sys.argv:
        if count > 1:
            crossings = [row["slower_pairs"] for row in quantify(backend_pairs, BACKEND).values()]
            if all(len(indices) < 2 for indices in crossings):
                for index in sorted({i for indices in crossings for i in indices}):
                    print(index)
        return

    for path in sorted(directory.glob("backend-retry-*.json")):
        retry = read_json(path)
        if not retry["valid"] or retry["corpus_before"] != backend_report["corpus_before"]:
            raise ValueError(f"{path.name} failed equivalence, budgets or corpus identity")
        (left,) = retry["runs"]["baseline"]
        (right,) = retry["runs"]["candidate"]
        backend_pairs.append((path.stem, left, right))

    browser = quantify(browser_pairs, BROWSER)
    backend = quantify(backend_pairs, BACKEND)
    report = {
        "tolerance": TOLERANCE,
        "browser": browser,
        "backend": backend,
        "backend_diagnostics": quantify(backend_pairs, BACKEND_DIAGNOSTICS),
        "backend_equivalence": backend_report["equivalence"],
    }
    holds = [
        name
        for section in (browser, backend)
        for name, row in section.items()
        if len(row["slower_pairs"]) >= 2
    ]
    report["repeatable_wrong_way_metrics"] = holds
    (directory / "whole-release.json").write_text(json.dumps(report, indent=2) + "\n")
    if holds and count > 1:
        raise SystemExit("Repeated slowdown beyond 1.3x: " + ", ".join(holds))


if __name__ == "__main__":
    main()
