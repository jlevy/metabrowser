"""Collect stock backend comparisons in alternating order on an unchanged corpus."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("support", type=Path)
    parser.add_argument("projects", type=int)
    parser.add_argument("pairs", type=int)
    parser.add_argument("--retry", type=int)
    args = parser.parse_args()
    # Load the validator from the measured candidate's clean harness checkout.
    sys.path.insert(0, str(Path.cwd()))
    from devtools.compare_builds import comparison_failures

    evidence = args.support / "evidence"
    tree = args.support / f"project-{args.projects}"
    executables = {
        key: str((args.support / f"{directory}-env/bin/metab").resolve())
        for key, directory in (("baseline", "control"), ("candidate", "candidate"))
    }
    indices = [args.retry] if args.retry is not None else list(range(1, args.pairs + 1))
    stem = "backend" if args.retry is None else f"backend-retry-{args.retry}"
    rows: dict[str, list[dict[str, Any]]] = {"baseline": [], "candidate": []}
    comparisons = []
    failures = []
    fingerprint = None
    for pair in indices:
        order = ("baseline", "candidate") if pair % 2 else ("candidate", "baseline")
        raw_file = evidence / f"{stem}-pair-{pair}-stock.raw"
        command = [
            sys.executable,
            "-m",
            "devtools.compare_builds",
            str(tree),
            "--baseline",
            executables[order[0]],
            "--candidate",
            executables[order[1]],
            "--runs",
            "1",
            "--corpus-name",
            tree.name,
            "--output",
            str(raw_file),
        ]
        with raw_file.with_suffix(".log").open("w") as out:
            completed = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, check=False)
        if completed.returncode not in (0, 1):
            raise SystemExit(f"{raw_file.name} stock command exited {completed.returncode}")
        raw = json.loads(raw_file.read_text())
        if raw["resolved"] != {
            "baseline": executables[order[0]],
            "candidate": executables[order[1]],
        }:
            raise ValueError(
                f"{raw_file.name}: measured executables do not match the declared order"
            )
        if raw["valid"] != (completed.returncode == 0):
            raise ValueError(f"{raw_file.name}: inconsistent stock verdict")
        runs = {
            side: raw["runs"][slot]
            for slot, side in zip(("baseline", "candidate"), order, strict=True)
        }
        for side, observations in runs.items():
            (observation,) = observations
            rows[side].append(observation)
        errors = comparison_failures({**raw, "runs": runs})
        failures.extend(f"{raw_file.name}: {error}" for error in errors)
        if fingerprint is None:
            fingerprint = raw["corpus_before"]
        if raw["corpus_before"] != fingerprint:
            failures.append(f"{raw_file.name}: corpus changed between backend pairs")
        comparisons.append(
            {
                "pair": pair,
                "order": order,
                "raw": raw_file.name,
                "stock_exit": completed.returncode,
                "candidate_validation_errors": errors,
                "equivalence": raw["equivalence"],
            }
        )
    result = {
        "runs": rows,
        "corpus_before": fingerprint,
        "equivalence": comparisons,
        "validation_errors": failures,
        "valid": not failures,
    }
    (evidence / f"{stem}.json").write_text(json.dumps(result, indent=2) + "\n")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
