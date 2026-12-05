---
type: is
id: is-01m93zm5yhkypzmqjkhfx4cz86
title: Keep cold filename results independent of pull request polling
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-07-17-scalable-file-search.md
labels: []
dependencies: []
parent_id: is-01kxnx9waq2h69ey9kb0mcg5hq
created_at: 2026-12-05T20:51:42.160Z
updated_at: 2026-12-05T20:51:42.160Z
---
Held 0.17.0 wheel on an isolated public direct PR view with about 15,000 files. The stock catalog completed about 75 ms after trusted query input, but one actionable file row appeared only about 6.39 seconds after input, near the completed filename candidate batch. Warm plain-folder wiring returned in 29.6 ms in a separate one-sample pilot. The direct-PR warm follow-up refused on input handling and supplies no paired comparison. The held palette defers catalog refresh while the mixed search is searching, and PR lookup can recheck on 180/400/800/1600/3000 ms delays. Verify the precise boundary with provider events and make catalog-backed file refresh independent of the PR provider without restarting its polling or breaking selection, cancellation, or fallback. Keep performance inference distinct from single-path reproduction. Scope as focused stabilization, separate from the held release artifacts.
