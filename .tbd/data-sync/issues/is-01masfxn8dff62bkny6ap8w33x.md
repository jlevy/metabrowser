---
type: is
id: is-01masfxn8dff62bkny6ap8w33x
title: A saved-data catalog with a damaged schema stays broken until Reset saved data is pressed
kind: bug
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T15:36:14.861Z
updated_at: 2026-12-27T15:41:44.352Z
---
Damaged rows or search index are replaced by the next refresh, but when the catalog's version cannot be read every refresh fails until Reset saved data. Seen on a real server with damaged copies while fixing mb-52ra, which stops the damage but does not repair a store damaged earlier. Possible fix: take user_version from the file header and treat the store as ordinary damage (about 15 lines); it changes a deliberate rule, so decide first.
