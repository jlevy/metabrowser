---
type: is
id: is-01mb70t3dxkgdp0bpb3d7602xj
title: Unify narrow scrollbars with smooth hover expansion and collapse
kind: task
status: closed
priority: 2
version: 5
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
review: null
created_at: 2026-12-31T21:41:31.708Z
updated_at: 2027-01-01T01:41:37.655Z
started_at: 2026-12-31T21:43:17.271Z
closed_at: 2027-01-01T01:41:37.655Z
close_reason: "Merged to main via PR #1391 (Stack #1392, bca77e9): unified 12 px scrollbars with 3 px <-> 8 px WAAPI hover expansion, 6 px approach zone, unobstructed .resize-handle, and subpixel view-header wrap fix."
resolution: null
duplicate_of: null
---
Unify all scrollable surfaces onto a single 10px transparent native track (--scrollbar-width, retiring --scrollbar-width-main) with a 3px resting visible pill that smoothly expands inward to 6px via WAAPI-animated @property custom properties (--sb-v-open/--sb-h-open) when hovering anywhere in the 10px track and collapses smoothly on mouse-away, with zero layout shift (Delta clientWidth=0), direct-child style firewall, forced-colors override, reduced-motion snap, and 0 eager startup JS bytes.

## Notes

Refined after live browser review: widened --scrollbar-width from 10px to 12px (3px resting -> 8px expanded pill), added 6px inward hover approach zone (HOVER_SLOP_PX=6, 18px hover activation region, track-only pointerdown drag lock, pointerleave preserves active drags), and shifted .resize-handle onto divider + main left gutter (width: 2px; margin-left: -2px; ::after left: 0; right: -6px; ::before 4px pointer-events: none hover line) so #tree-content scrollbar thumb stays 100% unobstructed.
