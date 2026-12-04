---
type: is
id: is-01m8zbj32frvkkkwcxp4r651t9
title: Make Git ref freshness and memo admission one observation
kind: task
status: in_progress
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T02:02:15.485Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/365cd888b7c58775b2ebe377de26e9d60d94e5e4
    at: 2026-12-04T02:02:15.487Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181928222
    at: 2026-12-04T02:04:44.590Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47248214684
    at: 2026-12-04T02:04:44.591Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
created_at: 2026-12-04T01:44:04.430Z
updated_at: 2026-12-04T02:04:44.926Z
started_at: 2026-12-04T01:44:29.176Z
---
Use one checkout/mirror read boundary to bind Git ref rows, origin fetch metadata, and memo eligibility. A read that crosses a change must never claim a newer completion for older rows or enter the memo under a mismatched generation. Represent read uncertainty separately from actual refresh activity. Reuse existing Git ref fingerprints, HTTP memoization, request deadlines, and shared operational status where they apply. Keep release remediation and broad refresh abstractions independent.

## Notes

Implemented in #1066 head 365cd888b7c58775b2ebe377de26e9d60d94e5e4. Local commit 6b0a7bad77f2d9f6e4a9d15d8b952fe8bfc584f4 passed the normal pre-commit hooks. The hosted commit uses the identical verified Git tree 8c25c6d7a22af16440077ddfca9316573fa6e958.

Checkout and mirror lists now share observed_answer. It validates the same captured ref facts before and after a new read, and only admits the encoded response to the Git memo after that validation. The captured physical store record provides the default branch and last-success metadata while the refresh coordinator reports actual work and newer local outcomes. An exhausted read is an explicit source_refs_moved response. The chooser keeps the previous observation and retries GET only under its current request owner. Existing memo, ref fingerprints, request deadlines, refresh coordination, and operational status are reused.

Astra reviewed the boundary and the implementation. The final source passed 139 targeted route, chooser, privacy, and message tests plus Node replays, Ruff, Biome, changed-file Python types, browser types, and pinned Markdown formatting. The revised guide's seven steps and 20 references are ready through Metabrowser. Hosted PR validation is separate; the existing locked DOMPurify advisory in mb-eb0l still gates make verify and merge.
