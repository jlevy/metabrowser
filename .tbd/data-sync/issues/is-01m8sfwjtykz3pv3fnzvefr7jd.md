---
type: is
id: is-01m8sfwjtykz3pv3fnzvefr7jd
title: Correct oversized inline code throughout pull request text
kind: bug
status: in_progress
priority: 1
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/973
    at: 2026-12-01T19:04:19.217Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/991
    at: 2026-12-01T19:04:19.219Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-12-01T19:04:15.964Z
updated_at: 2026-12-01T19:16:07.279Z
started_at: 2026-12-01T19:04:18.157Z
---
The owner still sees oversized monospace in pull request text with local build 6714, which contains merged PRs #973 and #991. Reproduce the exact rendering surface in native WebKit and Chrome, verify the actual apparent size of inline code, and fix the remaining shared typography path without affecting code blocks. Cover the observed case and attach the reviewed PR.

## Notes

Build 6714 includes both merged typography PRs and serves the matching current CSS. Native WebKit matched x-height in all 16 controlled PR-shaped measurements. The same text was 9.6–18.4% wider in monospace, which may affect perceived size. Existing Chrome PR coverage samples an h1 in a clone. Reproduce the reported PR view and add native coverage of the actual failing surface before changing the shared metric.
