---
type: is
id: is-01marsx3sbmg27cmp9sn4dh5c6
title: An issue page never asks again after its refresh failed
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T09:11:28.299Z
updated_at: 2026-12-26T09:11:28.299Z
---
Found 2026-12-26 (real browser). /issue/101 asked once when its record went stale, the job failed, GitHub was healthy from +110 s, and no further ask was sent through +250 s. By reading: staleAutoAsked in issue-page.js is a boolean reset only on current or a new revision; the pull page's automaticAskWait is the pattern to follow. Sibling of mb-jphr.
