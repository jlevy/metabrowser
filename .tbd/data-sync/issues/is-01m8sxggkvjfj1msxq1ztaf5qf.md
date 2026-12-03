---
type: is
id: is-01m8sxggkvjfj1msxq1ztaf5qf
title: Calibrate inline monospace optical size with the standard font sets
kind: bug
status: closed
priority: 2
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1020
    at: 2026-12-02T22:37:29.379Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
review: null
created_at: 2026-12-01T23:02:20.535Z
updated_at: 2026-12-03T00:23:23.012Z
started_at: 2026-12-01T23:02:50.988Z
closed_at: 2026-12-03T00:23:23.011Z
close_reason: null
resolution: null
duplicate_of: null
---
The shared relative sizing is in place, but the active rendered PR Docs sample still looks large to the reader. Compare nearby scale factors across document and chrome fonts, headings and body text, then adjust the single correction and verify the result in the web app.

## Notes

Compared 0.95, 0.92, 0.90 and 0.88 in four standard serif/sans and clean/system native font profiles. Reader selected 0.92 after comparison. The single inherited x-height factor covers KPress and fallback Markdown. The packaged preview with the tuned size and centered background was opened directly to the same Docs tab. Both existing Chrome typography tests passed on the final change.

The follow-up on Metabrowser PR #1006 found the native app still serving the prior 0.95 development runtime, while the browser preview had been limited to a different PR. Measured the exact same Conversation and Guided Review on the prior native and new browser backends. The old build read 0.950; the new shared rule read 0.920 (0.919 for strong text rounded by Chromium). Restarted the native app with the combined stack and typography preview, opened #1006 using metab in the default browser and native app, and rechecked the native backend in WKWebView. It measured 0.920 across 316 Conversation and 36 Guided Review inline spans. Both existing stack and typography changes are preserved; release gates are separate.
