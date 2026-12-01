---
type: is
id: is-01m8svjahx4e3j48a5kh608ett
title: GitHub stack navigation stays loading when member refresh does not start
kind: bug
status: in_progress
priority: 1
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T22:28:22.713Z
updated_at: 2026-12-01T22:36:46.246Z
started_at: 2026-12-01T22:28:45.969Z
---
First opening a stack’s changed files leaves cold member requests in an automatic no-op refresh loop. Load missing members using the same rules as the stack page and terminate waiting when further background work cannot yield a comparison.

## Notes

Live diagnosis: a 22-member stack had 9 pending members with no refresh running. The sidebar read the stack about once per second and automatic cold-member refresh returned HTTP 200 not_cached. An isolated native WebKit run confirmed that the corrected sidebar admitted cold fetches, went from 9 pending to 0, and rendered changed files without navigating. Initial cold load was about 48 seconds with batched admission. Astra flagged collapse cancellation and recycling a free queue slot while remaining jobs run. Both are being incorporated and covered in the browserless transcript.
