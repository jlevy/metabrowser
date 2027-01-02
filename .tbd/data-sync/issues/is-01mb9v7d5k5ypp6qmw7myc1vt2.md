---
type: is
id: is-01mb9v7d5k5ypp6qmw7myc1vt2
title: "metab open: foreground serve on TTY without native app, require explicit --detach on non-TTY, and switch homepage examples to open"
kind: feature
status: closed
priority: 2
version: 3
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2027-01-02T00:01:39.505Z
updated_at: 2027-01-02T00:54:03.568Z
started_at: 2027-01-02T00:02:24.812Z
closed_at: 2027-01-02T00:54:03.568Z
close_reason: "Merged in PR #1437"
resolution: null
duplicate_of: null
---
Design: metab open never spawns an implicit detached daemon. When the native app is available, hand off to the app. When no native app is available: (1) on an interactive TTY, run serve directly in the foreground (live clone progress, Ctrl-C shutdown, Windows compatible); (2) on a non-interactive TTY without --detach, fail cleanly and suggest passing --detach (explicit opt-in returning PID/URL/log for monitoring and cleanup) or running metab serve under the harness daemon runner. Explicit --open-in app / --open-in browser / --detach remain strict. Once shipped, update homepage and Quick Start uvx examples to uvx metabrowser@latest open.
