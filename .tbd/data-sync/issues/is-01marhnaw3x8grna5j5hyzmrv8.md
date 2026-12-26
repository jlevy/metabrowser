---
type: is
id: is-01marhnaw3x8grna5j5hyzmrv8
title: Let a page Refresh put the contributor question again for rows past its batch
kind: bug
status: in_progress
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T06:47:24.803Z
updated_at: 2026-12-26T09:12:00.812Z
---
Re-review of https://github.com/jlevy/metabrowser/pull/1237, 2026-12-26 (real browser, 27 rows). A page Refresh asks for the first 20 rows and the selected one. A row past them that is still unanswered is no longer asked about by Refresh, only when the tab next comes into view; main never asks again and calls it Unlinked. Fix: forget the standing ask when the reader's Refresh ends applied; a failed ask stays asked, so it cannot loop and costs at most one request a press. assert_a_question_is_put_once_until_something_changes needs the new cause. Also pin that Retry does not forget, and that a reset does. Being done on work/refresh-2.

## Notes

In https://github.com/jlevy/metabrowser/pull/1239 (draft, in review), 2026-12-26.
