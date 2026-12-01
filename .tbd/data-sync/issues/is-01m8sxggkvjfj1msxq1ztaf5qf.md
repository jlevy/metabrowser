---
type: is
id: is-01m8sxggkvjfj1msxq1ztaf5qf
title: Calibrate inline monospace optical size with the standard font sets
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-12-01T23:02:20.535Z
updated_at: 2026-12-01T23:10:24.940Z
started_at: 2026-12-01T23:02:50.988Z
---
The shared relative sizing is in place, but the active rendered PR Docs sample still looks large to the reader. Compare nearby scale factors across document and chrome fonts, headings and body text, then adjust the single correction and verify the result in the web app.

## Notes

Compared x-height factors 0.95, 0.92, 0.90, 0.88 in four standard serif/sans and clean/system profiles in WebKit and Chromium. At 0.90 median advances in the standard serif faces were 96–101% of equivalent prose for six varied tokens; table text remained legible. The actual rendered PR Docs sample had three inline spans at x-height ratio 0.900, in an installed preview opened directly to Docs. The existing host token covers KPress document and fallback Markdown contexts.
