---
type: is
id: is-01mb2ahvv0gtjxnaa3j9y9ayzc
title: Align and size PR nav comment count tally on the text baseline inline with profile avatar
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T01:55:35.391Z
updated_at: 2026-12-30T03:18:49.978Z
started_at: 2026-12-30T01:55:45.307Z
closed_at: 2026-12-30T03:18:49.978Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
In the Pulls nav column, .github-pulls-comments uses display: inline-flex; align-items: center; vertical-align: baseline; so Flexbox synthesizes the container baseline from the bottom edge of the first child (.github-inline-meta-icon SVG), pushing both the icon and count too high above the title text baseline and profile avatar. Check font sizing and alignment against .github-pulls-by / .actor-identity and Issues nav rows, fix consistently across densities, and add Chrome baseline/size assertions.
