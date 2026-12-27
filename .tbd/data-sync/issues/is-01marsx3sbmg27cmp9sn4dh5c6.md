---
type: is
id: is-01marsx3sbmg27cmp9sn4dh5c6
title: An issue page never asks again after its refresh failed
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-26T09:11:28.299Z
updated_at: 2026-12-27T16:05:44.570Z
started_at: 2026-12-26T09:12:03.017Z
closed_at: 2026-12-27T16:05:44.570Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Found 2026-12-26 (real browser). /issue/101 asked once when its record went stale, the job failed, GitHub was healthy from +110 s, and no further ask was sent through +250 s. By reading: staleAutoAsked in issue-page.js is a boolean reset only on current or a new revision; the pull page's automaticAskWait is the pattern to follow. Sibling of mb-jphr.
