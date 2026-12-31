---
type: is
id: is-01mb6c7tm05msa9fvafd6rp8nh
title: "Sync the post-merge Code Analysis checkout with upstream and audit #1339 and #1356"
kind: task
status: closed
priority: 2
version: 3
spec_path: TODO.md
delegate: codex-mb-upstream-d327
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
review: null
created_at: 2026-12-31T15:42:01.343Z
updated_at: 2026-12-31T16:01:44.712Z
started_at: 2026-12-31T15:42:16.472Z
closed_at: 2026-12-31T16:01:44.712Z
close_reason: "Fetched origin/main 0293639f5 (v0.20.0), fast-forwarded local main and resolved six conflicts in the original checkout with local merge fcd1d7e4e. The upstream tree and merged tree are both 8beed6372404385c6ec572f906e62b3774acbcaf. Reconstructing #1339 against the original squash base produces the exact squash tree. No open review threads on #1339/#1356. Retired upstream links removed. No branch republished. Main CI 52992011853 and all 53 release jobs in 52992070262 passed, including the PyPI verification retry. Matched the downloaded wheel and sdist digests with PyPI and the manifest. App contract qualify --require-published passed on the release and local CLI. Precommit, lint and types passed. 27 of 29 focused tests passed. Two doctor assertions and all 57 failures/errors before stopping make verify were traced to the group-writable scratch ancestor. Installed doctor, routes, and identical 13-file trees passed with missing FDU, 0.7.0 and 0.8.1 on normal storage. Checked the shipped JS separately from the vizz stack. For mb-goit, opened the Code summary on src and used the production view harness with delayed report responses. An inventory event for docs/guide.md and docs hid the current summary and issued a request for src. Two edits over 400ms apart then aborted two requests. Keep last valid results on same-scope refresh, coalesce edits into one successor, and preserve invalidation for unknown or in-scope changes. Release notes incorrectly claim removed panels and a retired native checklist step remains, tracked by mb-ufv5. Native follow-ups remain mb-q6kb."
resolution: null
duplicate_of: null
---
Fetch upstream and verify the squashed Code summary, CLI integration, review coverage, tracked follow-ups, main CI and the developer installation. Sync the local checkout without republishing retired branches or including the independent visualization stack.
