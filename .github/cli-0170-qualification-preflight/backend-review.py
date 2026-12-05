"""Report the stock installed-wheel backend pairs and fixed retry rule."""

import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("paired_review", Path(__file__).with_name("paired-review.py"))
if spec is None or spec.loader is None:
    raise RuntimeError("Cannot load the unchanged paired release reviewer")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)

# The release notes identify these three metadata changes. Pin the complete
# values from exp-152, independently of the comparison tool's shortened display.
PUBLISHED = (5, "526dd932ae6bbed9e2e5e4a2d134b3f4aeacf9abcb6a156a9f3b94724c16708c", 500_000)
CANDIDATE = (6, "543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6", 1_000_000)
EXPECTED_FIELDS = {
    "tallies.file_type_registry.fingerprint",
    "tallies.file_type_registry.revision",
    "tallies.tally_cache_max_files",
}


def metadata(run):
    tallies = run["final_tallies"]
    registry = tallies["file_type_registry"]
    return (registry["revision"], registry["fingerprint"], tallies["tally_cache_max_files"])


def verify_stock_report(root, stem, report, pairs):
    age = review.read_json(root / f"age-stability-{stem}.json")
    if age["age_stability_valid"] is not True or age["pairs"] != pairs or age["exit_status"] not in (0, 1):
        raise ValueError(f"{stem}: age guard did not admit this phase")
    records = report["equivalence"]
    if len(records) != pairs:
        raise ValueError(f"{stem}: missing stock reports")
    expected_failures = []
    for entry in records:
        raw = review.read_json(root / entry["raw"])
        equivalence = entry["equivalence"]
        if raw["equivalence"] != equivalence or raw["corpus_unchanged"] is not True:
            raise ValueError(f"{entry['raw']}: stock evidence changed")
        rows = equivalence["rows"]
        tallies = equivalence["tallies"]
        differing = {line.split(":", 1)[0] for line in tallies["differences"]}
        if (
            rows["difference_count"] != 0
            or rows["differences"]
            or rows["missing_fields"]
            or tallies["missing_fields"]
            or tallies["difference_count"] != len(EXPECTED_FIELDS)
            or len(tallies["differences"]) != len(EXPECTED_FIELDS)
            or differing != EXPECTED_FIELDS
        ):
            raise ValueError(f"{entry['raw']}: unexpected row or tally difference")
        measured = dict(zip(entry["order"], (raw["runs"][slot][0] for slot in ("baseline", "candidate")), strict=True))
        if metadata(measured["baseline"]) != PUBLISHED or metadata(measured["candidate"]) != CANDIDATE:
            raise ValueError(f"{entry['raw']}: release tally metadata does not match the exact expected values")
        expected_error = "tallies responses differ (3 found)"
        if entry["candidate_validation_errors"] != [expected_error]:
            raise ValueError(f"{entry['raw']}: a candidate or corpus hard gate failed")
        expected_failures.append(f"{entry['raw']}: {expected_error}")
    if report["valid"] is not False or report["validation_errors"] != expected_failures:
        raise ValueError(f"{stem}: stock report differs from the documented release metadata exceptions")


def main() -> int:
    root = Path(sys.argv[1])
    original = review.read_json(root / "backend.json")
    verify_stock_report(root, "backend", original, 5)
    baseline = original["runs"]["baseline"]
    candidate = original["runs"]["candidate"]
    if len(baseline) != 5 or len(candidate) != 5:
        raise ValueError("The protocol requires all five original backend pairs")
    pairs = [(index, *rows) for index, rows in enumerate(zip(baseline, candidate, strict=True), 1)]
    slower = [row["slower_pairs"] for row in review.quantify(pairs, review.BACKEND).values()]
    retry_indices = (
        sorted({index for group in slower for index in group}) if all(len(group) < 2 for group in slower) else []
    )
    if "--retry-indices" in sys.argv[2:]:
        for index in retry_indices:
            print(index)
        return 0
    retries = [root / f"backend-retry-{index}.json" for index in retry_indices]
    if set(root.glob("backend-retry-*.json")) != set(retries):
        raise ValueError("Retained backend retries differ from the fixed retry rule")
    equivalence = list(original["equivalence"])
    for path in retries:
        retry = review.read_json(path)
        verify_stock_report(root, path.stem, retry, 1)
        if retry["corpus_before"] != original["corpus_before"]:
            raise ValueError(f"{path.name} failed corpus identity")
        (left,) = retry["runs"]["baseline"]
        (right,) = retry["runs"]["candidate"]
        pairs.append((path.stem, left, right))
        equivalence.extend(retry["equivalence"])
    metrics = review.quantify(pairs, review.BACKEND)
    holds = [name for name, row in metrics.items() if len(row["slower_pairs"]) >= 2]
    output = {
        "backend": metrics,
        "backend_diagnostics": review.quantify(pairs, review.BACKEND_DIAGNOSTICS),
        "backend_equivalence": equivalence,
        "accepted_release_metadata_fields": sorted(EXPECTED_FIELDS),
        "repeatable_wrong_way_metrics": holds,
    }
    with (root / "backend-release-review.json").open("x", encoding="utf8") as stream:
        json.dump(output, stream, indent=2)
        stream.write("\n")
    return int(bool(holds))


if __name__ == "__main__":
    raise SystemExit(main())
