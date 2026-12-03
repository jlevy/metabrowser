---
type: is
id: is-01m8z3jjv8jbx12jcvw1jxafaj
title: Keep long refs inside the open Files chooser
kind: bug
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1060
    at: 2026-12-03T23:27:22.195Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-03T23:24:31.975Z
updated_at: 2026-12-03T23:27:22.196Z
started_at: 2026-12-03T23:24:32.862Z
---
A long current branch name overflows the Files revision chooser on open. Keep the panel inside the navigation width, its ref actions usable, and the full ref available for names, copying and keyboard access. Verify open and closed geometry in the checkout Chrome session.
