---
type: is
id: is-01mapnbsczh2jf8frnk2zw2fp3
title: Tighten macOS title-bar URL/link spacing and improve light-mode swipe indicator prominence
kind: task
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1227
    at: 2026-12-25T13:22:36.354Z
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01mappmcydfc63rpnj61zxx50w
hold: null
hold_until: null
created_at: 2026-12-25T13:13:37.438Z
updated_at: 2026-12-25T13:35:48.172Z
started_at: 2026-12-25T13:13:47.471Z
---
Reduce dead air between copy-link icon, local URL text, and open-in-browser upper-right arrow in NavigationTitleBar/NavigationURLButton (right-aligning URL text toward the arrow so middle truncation never detaches the arrow); add appearance- and accent-aware frosted tint, stronger border, and high-contrast chevron to SwipeIndicatorView so two-finger swipe indicators read clearly in light mode across Graphite and chromatic macOS accents.
