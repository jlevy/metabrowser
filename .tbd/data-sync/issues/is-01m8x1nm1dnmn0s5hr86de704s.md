---
type: is
id: is-01m8x1nm1dnmn0s5hr86de704s
title: Verify published CLI 0.16.0 and fresh project-local skill installation
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/publishing.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
created_at: 2026-12-03T04:12:45.484Z
updated_at: 2026-12-03T04:21:45.745Z
started_at: 2026-12-03T04:15:50.030Z
---
Run independent hosted post-publication metadata/files, all three pinned CLI invocations and doctor, and approved-source project-local Skill installation with reviewed skills 1.9.0. Verify source/tag identity, PyPI SHA256, npm SRI/cool-off, installed bytes and runner policy. Keep diagnostic changes off main and retain durable evidence; no local heavy installs or release mutations.

## Notes

Prepared independent hosted post-publication protocol on codex/cli-0160-postpublication-checks, exact local head 2ad4169b34ec02277e1f574fb64d3fb4e86ca952. It changes only .github/cli-postpublication-check.py and its diagnostic workflow; no main/product/publishing workflow changes. Scope is docs/publishing.md steps 8–10 for approved release 0.16.0 at 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6.

Checks include exact source/tag and public GitHub release identity; AGPL/Python classifiers/range/README/source-and-issue links from published PyPI metadata against approved source; downloads and verifies every PyPI file SHA256 and size; runs all three documented pinned help invocations, exact metab 0.16.0 --version and parsed --doctor --json, with a package-scoped first-party cool-off exception and refreshed package metadata. Fresh skills@1.9.0 installer must clear the 14-day UTC cutoff and match the reviewed SHA512 SRI, both its registry tarball and installed lock. It uses repository npm config with scripts disabled, approved git archive, a fresh project, --agent codex --yes --copy, cmp for installed SKILL.md files, and an explicit local-metab/uvx-latest runner-policy check.

Scoped checks passed: Python AST and negative guard, YAML, all shell blocks, exact branch/read-only-token guards, Ruff format/lint, codespell, check_ci, check_supply_chain and git diff --check. No local environments or package installations created. Actual package/installer downloads and smoke commands run only hosted; local records are compact orchestration/evidence under ignored .bench/cli-postpublication/0.16.0/.

Publication run 47033347281 is still executing its full release gate and PyPI returns 404 for 0.16.0. Diagnostic push is held until public metadata appears so the smoke is a real post-publication check rather than an expected propagation failure. Parent is monitoring publication; this agent owns the independent smoke through final artifact verification. No duplicate full make verify, tags, release mutation, or user preview.
