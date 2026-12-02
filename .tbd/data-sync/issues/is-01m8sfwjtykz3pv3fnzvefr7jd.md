---
type: is
id: is-01m8sfwjtykz3pv3fnzvefr7jd
title: Correct oversized inline code throughout pull request text
kind: bug
status: closed
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/973
    at: 2026-12-01T19:04:19.217Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/991
    at: 2026-12-01T19:04:19.219Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1004
    at: 2026-12-01T22:39:31.302Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-12-01T19:04:15.964Z
updated_at: 2026-12-01T22:39:56.148Z
started_at: 2026-12-01T19:04:18.157Z
closed_at: 2026-12-01T22:39:56.147Z
close_reason: "PR #1004 merged after Astra review and green CI. Native WebKit on a rendered PR Docs case measured the inline code x-height at 0.95 of adjacent prose."
resolution: null
duplicate_of: null
---
The owner still sees oversized monospace in pull request text with local build 6714, which contains merged PRs #973 and #991. Reproduce the exact rendering surface in native WebKit and Chrome, verify the actual apparent size of inline code, and fix the remaining shared typography path without affecting code blocks. Cover the observed case and attach the reviewed PR.

## Notes

Build 6714 includes both merged typography PRs and serves the matching current CSS. Native WebKit matched x-height in all 16 controlled PR-shaped measurements. The same text was 9.6–18.4% wider in monospace, which may affect perceived size. Existing Chrome PR coverage samples an h1 in a clone. Reproduce the reported PR view and add native coverage of the actual failing surface before changing the shared metric.

Astra reviewed the shared parent-relative CSS scale and existing invariant. Local commit 626ba3dca4beb0c5c86e9bfe060fff52b8e917bc uses one 0.95 optical factor, shared by x-height adjustment and its em fallback. The exact Docs view changed from 1.000 to 0.950 x-height ratio across all measured inline samples, with code blocks kept on their own type scale. Focused Chrome/design tests and normal commit hooks passed. Native build 6714 was relaunched with development CLI 0.16.0.dev69+1c2dbb2, and both native servers serve the new stylesheet. The standard full gate is running before the guided PR opens.
