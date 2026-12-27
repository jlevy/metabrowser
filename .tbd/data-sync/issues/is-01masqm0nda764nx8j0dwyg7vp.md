---
type: is
id: is-01masqm0nda764nx8j0dwyg7vp
title: "Activity: read the feed again when a source it named as not loaded arrives"
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T17:50:47.469Z
updated_at: 2026-12-27T15:41:44.352Z
---
From review B of PR 1255 (suggestion B5).

The Activity feed is not read again when a source it named as not loaded yet arrives, as the "A feed that lacks a source says so" bullet of `docs/project/architecture/arch-interface-files.md` says. `plugin-sdk-views.js` polls `/api/updates` only while `commits` or `refs` is pending, and the view reads again only when GitHub activity settles, so "Issues not loaded yet." stays after the Issues list has loaded until the reader does something.

Fix: while a GitHub source is pending, read the feed again slowly, for example every `UNANSWERED_READ_MAX_MS` (`operational-requests.js`), so that "not loaded yet" clears by itself; then drop the limitation from the bullet and pin it in the Activity session.
