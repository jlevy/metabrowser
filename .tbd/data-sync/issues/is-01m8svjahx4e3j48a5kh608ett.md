---
type: is
id: is-01m8svjahx4e3j48a5kh608ett
title: GitHub stack navigation stays loading when member refresh does not start
kind: bug
status: in_progress
priority: 1
version: 4
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T22:28:22.713Z
updated_at: 2026-12-01T22:42:20.531Z
started_at: 2026-12-01T22:28:45.969Z
---
First opening a stack’s changed files leaves cold member requests in an automatic no-op refresh loop. Load missing members using the same rules as the stack page and terminate waiting when further background work cannot yield a comparison.

## Notes

Live diagnosis: a 22-member stack had 9 pending and 0 fetching. Reads looped about once per second and automatic POST returned HTTP 200 not_cached. An isolated native WebKit run confirmed cold fetch admission, 9 pending to 0, and changed files rendering without navigation. Cold run took about 48 seconds before individual-slot admission. The cached rerun showed 43 file rows in 1.39 seconds. Astra identified close-time cancellation, per-slot wakeups, and full-capacity idle behavior for regression coverage.
