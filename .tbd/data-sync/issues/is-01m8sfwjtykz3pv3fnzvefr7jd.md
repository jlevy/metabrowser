---
type: is
id: is-01m8sfwjtykz3pv3fnzvefr7jd
title: Correct oversized inline code throughout pull request text
kind: bug
status: in_progress
priority: 1
version: 3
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
updated_at: 2026-12-01T19:04:19.219Z
started_at: 2026-12-01T19:04:18.157Z
---
The owner still sees oversized monospace in pull request text with local build 6714, which contains merged PRs #973 and #991. Reproduce the exact rendering surface in native WebKit and Chrome, verify the actual apparent size of inline code, and fix the remaining shared typography path without affecting code blocks. Cover the observed case and attach the reviewed PR.
