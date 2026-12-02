---
type: is
id: is-01m8wg661gzzk60gt5rmv6r2r5
title: Make navigation metadata waits and retries terminate by construction
kind: bug
status: in_progress
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1021
    at: 2026-12-02T23:11:17.289Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1024
    at: 2026-12-02T23:43:08.984Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: pending
review_changed_at: 2026-12-02T23:43:10.113Z
created_at: 2026-12-02T23:07:13.839Z
updated_at: 2026-12-02T23:43:10.113Z
started_at: 2026-12-02T23:07:14.606Z
---
A request that cannot settle must release the visible loading state and any shared work queue. Give ordinary interactive metadata and refresh acknowledgements a shared bounded transport policy, preserve the ownership of existing server work and large comparison reads, and retry the failed operation. Cover real transport abort, cached data, queued work, and Retry with production-controller replays.

## Notes

Implemented and published guided draft #1024 at 8c7d0fb0e81f77a3585250c9ae2c9185857122cb. Named GitHub metadata and acknowledgement policies use the shell's public mb.errors primitive. Covered PR Files, stack metadata/admission replies, row readiness, ordinary Pulls windows/refresh, and shared stacks catalog reads/refresh. Readiness waits are owner-cancellable before claiming; claims and demand are recomputed after the comparison quiet wait. Lost serial stack acknowledgements pause subsequent admissions until observed or explicitly retried. Large comparisons and deliberate PR-record waits retain separate policies (record follow-up mb-3x02).

Regression evidence: the production operational session failed against 30201e17 with PR Files still loading after expiry; the independent real-keep/two-lane replay retained a readiness claim after disposal and sent no GET. Catalog replay failed against fecdd1553 with polling ownership retained. Current production replays settle those waits, retain visible rows/membership, repeat the failed operation on Retry, and preserve sent work ownership. Commands and fixtures are committed; no historical native symptom is attributed solely to these structural regressions.

Validation: all three check-JS projects and full make lint-check passed on the integrated source. Combined focused Python run was 29 passed plus two fixture dependency failures; both corrected cases passed when rerun (31 total cases). Existing PR page/Pulls goldens passed 15 blocks after fixture timing corrections; readiness, stack page, operational, and stack-files goldens also passed. The explicit central Node fixture runs actual request-error.js and injects its policy into exact production constructors. Latest-main merge-tree was clean without rebasing. The pre-push quality repetition was excluded under the targeted-plus-full-lint draft publication instruction; hosted CI is the full validation gate. No merge or deployment performed.
