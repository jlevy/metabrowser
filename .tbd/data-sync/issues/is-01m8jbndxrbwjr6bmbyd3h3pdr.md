---
type: is
id: is-01m8jbndxrbwjr6bmbyd3h3pdr
title: Pinned deadline fixture can reach the Markdown memory guard first on Python 3.14t
kind: bug
status: closed
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/953
    at: 2026-11-29T00:43:27.042Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hmakgyx3k77mn13v0yj6ek
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T00:35:46.231Z
updated_at: 2026-11-29T01:09:44.633Z
started_at: 2026-11-29T00:36:16.737Z
closed_at: 2026-11-29T01:09:44.632Z
close_reason: "Fixed by PR #953 at cfcf96ca52e3c87e0296a3a48f57476b4dec8da8, merged as 97997d66927b557e0613a063198a4b10fadde814. Independent senior Review A approved with no findings. Candidate CI 46207845255 passed all 47 applicable checks with exact current-red-main tested=yes proof. Exact postmerge main CI 46208814771 completed success on attempt 1, including all 20 Chrome shards on four interpreters. Original failure reproduced under true free-threaded Python before the fixture correction; all existing deadlines, production limits, and behavioral assertions remain unchanged."
resolution: null
duplicate_of: null
---
Exact postmerge main CI 46206054474 at 9237538d7f54e73d74dc714534e72db4dfd24185 failed unit (3.14t, 2/2), job 141169388633: tests/test_inert_render_deadline.py::test_a_pathological_pinned_document_is_refused_at_the_deadline_while_the_server_answers expected HTTP 422 but got 503 at line 137. The log states Markdown child reached its memory budget on slow.md; a later reload reached render_deadline after 5.01 seconds. The test uses a 2 MiB pathological token run and assumes the deadline guard wins. No matching known-flake bead was found in open/closed pathological, render_deadline, or memory-budget searches. The production memory response is deliberately uncached because allocator pages can be retained from earlier requests; inspect exact code and independent RSS regression coverage, then isolate the deadline fixture without weakening production limits, widening waits, or removing its real-child render and responsiveness assertions. Full exact latest-main-red gate and independent review required before merge. Evidence: https://github.com/jlevy/metabrowser/actions/runs/46206054474/job/141169388633

## Notes

The exact original main failure reproduced independently under Python 3.14.7 free-threaded with GIL disabled: the same HTTP 503 and Markdown-child RSS-budget log (1 failed in 15.10 s). The fix reduces PATHOLOGICAL from 2 MiB to its existing measured 239 KiB input. The default five-second deadline, real child process, every responsiveness/refusal-cache/recovery assertion, and production RSS limit remain unchanged. The full 12 deadline cases plus four separate RSS regressions passed (16 tests in 13.55 s); normal pre-commit Ruff and codespell passed. Final head cfcf96ca52e3c87e0296a3a48f57476b4dec8da8 includes only a related stale-comment correction after the initial functional fix at 8632693beaa1bb78a5ad27e60eaa75a272f3837c. Independent strong senior Review A, round 1, approves the final head with zero findings and no dedicated reviews required: https://github.com/jlevy/metabrowser/pull/953#pullrequestreview-6100767683. The reviewer ran the exact real-child deadline case and four RSS regressions (5 passed in 8.27 s) on the functionally identical earlier head and verified the final comment-only diff. Both live guide steps and all references are ready at final pins. Full exact final-head red-main CI 46207845255 is running against main run 46206054474 / head 9237538d7f54e73d74dc714534e72db4dfd24185. Parent authorized normal pre-commit and focused local verification, with only the named redundant local pre-push quality command excluded; full hosted red-main and release make verify remain mandatory. No production or workflow changes.
