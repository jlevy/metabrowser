---
type: is
id: is-01m8sy2v24aj8d30ax2wpygd4j
title: Check optical baseline alignment of inline code in Markdown
kind: bug
status: closed
priority: 2
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1020
    at: 2026-12-02T22:37:29.822Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
review: null
created_at: 2026-12-01T23:12:21.046Z
updated_at: 2026-12-03T00:23:23.049Z
started_at: 2026-12-01T23:19:36.581Z
closed_at: 2026-12-03T00:23:23.049Z
close_reason: null
resolution: null
duplicate_of: null
---
Inline code looks vertically offset alongside serif and sans prose. Measure the glyph baseline separately from the border and padding of the inline-code box with the standard font sets, and adjust the shared treatment if the measurements support it.

## Notes

The final installed 0.92 preview recorded zero glyph baseline offset in 24 WebKit and Chromium heading, paragraph, and table cases. The shared padding reduced mean absolute distance from the neighboring capitals’ center from 0.72 to 0.26 CSS px. Astra reviewed specificity and retained glyph room. Both Chrome typography tests passed, the native WebKit Docs sample read 0.920, and the final Docs preview was reopened in the default browser.

The follow-up on Metabrowser PR #1006 found the native app still serving the prior 0.95 development runtime, while the browser preview had been limited to a different PR. Measured the exact same Conversation and Guided Review on the prior native and new browser backends. The old build read 0.950; the new shared rule read 0.920 (0.919 for strong text rounded by Chromium). Restarted the native app with the combined stack and typography preview, opened #1006 using metab in the default browser and native app, and rechecked the native backend in WKWebView. It measured 0.920 across 316 Conversation and 36 Guided Review inline spans. Both existing stack and typography changes are preserved; release gates are separate.
