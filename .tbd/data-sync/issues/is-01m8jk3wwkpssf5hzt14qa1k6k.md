---
type: is
id: is-01m8jk3wwkpssf5hzt14qa1k6k
title: Run hosted complete make verify for the repaired Pulls keyboard fixture
kind: task
status: closed
priority: 1
version: 6
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46217416731
    at: 2026-11-29T02:50:06.295Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T02:46:00.333Z
updated_at: 2026-11-29T03:24:26.483Z
started_at: 2026-11-29T02:46:13.670Z
closed_at: 2026-11-29T03:24:26.482Z
close_reason: Exact repaired source d4de5483b747af6c9d7016ab3ff78aad393e4aae completed full hosted make verify successfully on run 46217416731 attempt 1, job 141204547536 (33m8s), including all test tiers, 167 golden files, both audits, built sdist/wheel inspection and isolated installed-wheel smoke. Own job log confirms the exact checkout.
resolution: null
duplicate_of: null
---
In addition to unchanged-source 47fbd9526 attempt 2, run a separate isolated hosted complete make verify for exact test-only repair d4de5483b747af6c9d7016ab3ff78aad393e4aae. The source is remotely reachable; only tests/dom/github-pulls-stacks-chrome.mjs differs from its exact release-main base. Shipping/runtime/tooling code and dependency locks match source 47fbd9526. Use a new external worktree and verification-only workflow branch, retaining the trusted verify job and removing comparison. Do not mutate the original verification branch/run, root checkout, existing diagnostic branch, main, tags, releases, or publication. Report the run ID immediately and the complete result.

## Notes

Hosted run 46217416731, attempt 1, verify job 141204547536, checks out exact source d4de5483b747af6c9d7016ab3ff78aad393e4aae. The isolated workflow head is 3e404a0ed2fcc2a8add178d9da9cedbd6d4fd2d4 on codex/cli-014-exact-verify-d4de548. The workflow has only the trusted verify job, semantically identical to the successful 7e7cda99c job, with read-only token permissions and unchanged pinned tools/actions. Its source checkout, branch trigger, and display metadata are the only selection changes; comparison and control input are absent. Checkout/tool setup succeeded and the literal complete make verify step is in progress. The source differs from original release source 47fbd9526 only in tests/dom/github-pulls-stacks-chrome.mjs; shipping/tool code and locks are unchanged. Normal pre-commit ran; YAML parse, job-identity and Git diff assertions passed. Only the previously authorized named redundant local pre-push quality command was excluded. Original 47fbd9526 run 46214082031 attempt 2 stays running and untouched under mb-2t1q. No root checkout, original verification branch, existing diagnostic branch, main, PR, tag, release, or publication was changed.

Completed: exact repaired source d4de5483b747af6c9d7016ab3ff78aad393e4aae passed the complete hosted make verify on its first attempt: run 46217416731, verify job 141204547536, in 33m8s. The own job log confirms the full checkout SHA. Unit tier: 11209 passed, 72 allowed skips, 1 expected failure. Serial: 78 passed, 1 allowed skip. Chrome: 93 passed. All 167 golden files and 1234 commands passed. npm audit reported zero vulnerabilities; Python audit reported no known vulnerabilities or adverse statuses in 70 packages. Sdist and wheel 0.14.0.dev1252+d4de548 passed distribution inspection and isolated installed-wheel CLI/API smoke. The original source also passed its authorized second attempt under mb-2t1q. Both isolated branch definitions retain the original verify job and no comparison job. Only verification workflow files were authored; no shared source, main, original diagnostic branch, tag, release, or publication was mutated by this verification work.
