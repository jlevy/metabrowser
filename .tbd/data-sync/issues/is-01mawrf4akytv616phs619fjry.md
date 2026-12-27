---
type: is
id: is-01mawrf4akytv616phs619fjry
title: Fix macOS app About CLI version, selectable text, stable repo loading anchor, and title-bar drag space
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1266
    at: 2026-12-27T23:14:56.845Z
delegate: antigravity-fe959989@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-27T22:03:19.224Z
updated_at: 2026-12-27T23:14:56.846Z
started_at: 2026-12-27T22:05:49.290Z
---
Four native macOS app fixes: (1) Show connected metab CLI version in About panel alongside native app version; (2) Make Settings CLI version and all native informational text mouse-selectable/copyable and establish native macOS app design system rules; (3) Keep loading spinner, headline, and path anchored vertically when dynamic waiting/progress details appear or change; (4) Size title-bar chooser frame to visible text+chevron inside a fixed chooser slot so space right of chooser is draggable while Back/Forward stay stationary and long repo names truncate with an ellipsis.

## Notes

Implemented on branch fix/macos-app-polish (commit dd9604ea6), pull request #1266 (https://github.com/jlevy/metabrowser/pull/1266). Guided review verified ready via metab readback; rebuilt apps/macos/build/dev/Metabrowser.app; watching CI.
