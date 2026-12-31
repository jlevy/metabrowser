---
type: is
id: is-01mb70t3dxkgdp0bpb3d7602xj
title: Unify narrow scrollbars with smooth hover expansion and collapse
kind: task
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1391
    at: 2026-12-31T22:24:14.389Z
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-31T21:41:31.708Z
updated_at: 2026-12-31T22:24:14.390Z
started_at: 2026-12-31T21:43:17.271Z
---
Unify all scrollable surfaces onto a single 10px transparent native track (--scrollbar-width, retiring --scrollbar-width-main) with a 3px resting visible pill that smoothly expands inward to 6px via WAAPI-animated @property custom properties (--sb-v-open/--sb-h-open) when hovering anywhere in the 10px track and collapses smoothly on mouse-away, with zero layout shift (Delta clientWidth=0), direct-child style firewall, forced-colors override, reduced-motion snap, and 0 eager startup JS bytes.
