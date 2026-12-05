---
type: is
id: is-01m93zm5yhkypzmqjkhfx4cz86
title: Keep cold filename results independent of pull request polling
kind: bug
status: in_progress
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-07-17-scalable-file-search.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/974
    at: 2026-12-05T20:54:19.630Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01kxnx9waq2h69ey9kb0mcg5hq
hold: null
hold_until: null
created_at: 2026-12-05T20:51:42.160Z
updated_at: 2026-12-05T21:50:49.105Z
started_at: 2026-12-05T20:53:03.041Z
---
Held 0.17.0 wheel on an isolated public direct PR view with about 15,000 files. The stock catalog completed about 75 ms after trusted query input, but one actionable file row appeared only about 6.39 seconds after input, near the completed filename candidate batch. Warm plain-folder wiring returned in 29.6 ms in a separate one-sample pilot. The direct-PR warm follow-up refused on input handling and supplies no paired comparison. The held palette defers catalog refresh while the mixed search is searching, and PR lookup can recheck on 180/400/800/1600/3000 ms delays. Verify the precise boundary with provider events and make catalog-backed file refresh independent of the PR provider without restarting its polling or breaking selection, cancellation, or fallback. Keep performance inference distinct from single-path reproduction. Scope as focused stabilization, separate from the held release artifacts.

## Notes

Second isolated browser trace reproduced the mechanism: catalog complete 81.6ms after input, original mixed request remained at zero file candidates through PR polling and settled at 6210.0ms, exact 150ms coalescer then re-queried, local ranking published 22.7ms after that request, visible file row at 6387.2ms. Same-document warm input visible in 22.2ms. Keep first refusal and both raw receipts. V2 manifest 6b8ce6f122ebf2860a3d3827e297d88f2add8bc42755dd83235d86eb81eb3443. Astra design: refresh one provider on the current request, preserve PR progress/signal and selection identity, revision-order each batch and keep fallback eligibility and cancellation correct. Do not simply remove the guard and restart all providers.

Astra reviewed initial diff 5075d8b0. It confirms independent file-provider publication, but the old 150ms catalog debounce still imposes a ~232ms lower bound in the reproduced fixture. Detached provider callback errors also left the search promise unresolved. Both defects and the stale spec paragraph are in the focused fix round. Cold- and warm-browser timing remains unmeasured for the candidate.

The amended diff 4443bcba has no remaining Astra findings. With timers frozen, the regression opens the expected result before the original Pulls job settles. Follow-up also proves deterministic subscriber rejection and one current event order. Focused verification passed; local make verify is running on an external-backed APFS copy. The reviewed candidate has not yet produced new cold/warm browser timings.

After two lint-equivalent block formatting fixes, the exact staged candidate is c24e99d0. Full lint, browser types, parity and startup asset budget passed, and 21 focused API/search checks passed on the real isolated environment. First local suite image dropped below the existing 1 GiB cache reserve and caused setup refusals, so it was interrupted and retained under private evidence manifest 55db0f6f. Full verification is restarted with the same dependency locks and a 7.8 GiB external-backed APFS fixture volume. No push yet. Independent evidence-probe review requires exact selected rank and settled original PR, with the follow-up in progress.
