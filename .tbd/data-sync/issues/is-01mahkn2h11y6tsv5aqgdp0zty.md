---
type: is
id: is-01mahkn2h11y6tsv5aqgdp0zty
title: Detect out-of-date metab CLI against all cached repo catalogs and state files in metab --doctor and macOS Check Setup
kind: feature
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
review: null
created_at: 2026-12-23T14:07:32.384Z
updated_at: 2026-12-24T02:25:29.482Z
closed_at: 2026-12-24T02:25:29.482Z
close_reason: "Merged in Phase 3 formal stack #1180 (#1177, #1178, #1179) -> origin/main bf2e9ef"
resolution: null
duplicate_of: null
---
Follow-up from the 2026-12-23 Pulls newer_cache investigation.

- Today metab --doctor (src/metabrowser/cli/doctor.py) only checks top-level config.yml and layout.yml (FutureLayoutFormatError), reporting cache: ok even when sources/<slug>/pulls/catalog.sqlite3 was written by a newer metab (e.g., schema 8 vs CLI max 5) or recent-targets.yml has a newer format (NewerFormatError).
- Extend cache_check (and config_check for recent-targets.yml) in src/metabrowser/cli/doctor.py to scan all cached repository catalogs under <cache>/sources/*/pulls/catalog.sqlite3 (read-only via catalog_refusal / PRAGMA user_version + WAL check so uncheckpointed WAL upgrades are detected accurately, not just header[60:64]) and report overall cache compatibility with the current CLI version: surface affected repo count/names, found vs supported schema versions, and an explicit upgrade or per-repo cache-clear remedy.
- Because apps/macos/Sources/Metabrowser/CheckSetupPane.swift and DoctorReport.swift dynamically render all checks rows from metab --doctor --json, this automatically surfaces in the macOS app Help > Check Setup UI (verify against apps/macos/metab-contract.toml and tests/golden/cli-doctor.tryscript.md).
- Also consider surfacing the same per-source compatibility status in metab --cache-list (cli/cache_maintenance.py).

## Notes

Updated per 2026-12-23 rigor review: define a required VersionedStore compatibility registry iterated by cli/doctor.py and cli/cache_maintenance.py, backed by a Python AST gate scanning PRAGMA user_version, *_SCHEMA, FORMAT_HISTORY, and Future*FormatError/Newer*Error so no persisted versioned store can be omitted from Doctor or macOS Check Setup.
