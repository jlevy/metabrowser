---
type: is
id: is-01mas1s5darfgh224vss9ed4qr
title: Refresh does nothing for a contributor past row 20 within a minute of the tab's own ask
kind: bug
status: in_progress
priority: 3
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T11:29:07.498Z
updated_at: 2026-12-26T12:05:51.770Z
started_at: 2026-12-26T12:05:51.770Z
---
Review of https://github.com/jlevy/metabrowser/pull/1239, 2026-12-26 (real browser, 26 authors). The server keeps GitHub's answer that it lacks a commit for 60 s (ABSENT_COMMIT_FRESH_FOR_S) unless the ask carries retry; the question refreshForReader repeats does not carry it. Send retry on it.
