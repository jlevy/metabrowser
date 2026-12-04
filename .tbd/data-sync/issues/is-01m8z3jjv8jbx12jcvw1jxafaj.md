---
type: is
id: is-01m8z3jjv8jbx12jcvw1jxafaj
title: Keep long refs inside the open Files chooser
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1060
    at: 2026-12-03T23:27:22.195Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47227407701
    at: 2026-12-04T00:18:35.125Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47228990550
    at: 2026-12-04T00:18:35.126Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47235013476
    at: 2026-12-04T00:18:35.126Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-03T23:24:31.975Z
updated_at: 2026-12-04T00:18:35.126Z
started_at: 2026-12-03T23:24:32.862Z
---
A long current branch name overflows the Files revision chooser on open. Keep the panel inside the navigation width, its ref actions usable, and the full ref available for names, copying and keyboard access. Verify open and closed geometry in the checkout Chrome session.
