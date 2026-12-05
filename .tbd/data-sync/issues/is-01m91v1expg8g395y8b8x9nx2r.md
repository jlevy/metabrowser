---
type: is
id: is-01m91v1expg8g395y8b8x9nx2r
title: Preserve browser benchmark captures when profile cleanup races Chrome
kind: bug
status: open
priority: 2
version: 2
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47455875992/artifacts/15903934401
    at: 2026-12-05T00:53:06.286Z
labels: []
dependencies: []
parent_id: is-01m91csrmfcsgv86p7ajscgbnj
created_at: 2026-12-05T00:53:05.588Z
updated_at: 2026-12-05T00:53:06.287Z
---
Hosted cadence run 47455875992 wrote the browser profile, trace, and server response for arm 5 before temporary Chrome profile removal failed with ENOTEMPTY. The measurement launcher aborted and did not produce the ordinary receipt for that arm. Preserve already-written measurement evidence and report cleanup separately, with bounded teardown, without accepting a capture that failed measurement validation. Keep the frozen cadence run and release qualification unchanged.
