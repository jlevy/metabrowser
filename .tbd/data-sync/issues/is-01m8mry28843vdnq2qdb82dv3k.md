---
type: is
id: is-01m8mry28843vdnq2qdb82dv3k
title: Place Markdown link identity icons before their labels
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/970
    at: 2026-11-29T23:21:45.068Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-11-29T23:06:09.540Z
updated_at: 2026-11-29T23:57:01.801Z
started_at: 2026-11-29T23:14:10.382Z
closed_at: 2026-11-29T23:57:01.800Z
close_reason: "Merged PR #970 as cf0fd069c1fe460f1bed7ab54a7a0b9777535964 from reviewed head 56ee9127f178394df369a093fb9ac0df3b9804f6. Independent Astra Review A approved, the guide is ready, PR CI 46322860118 and prior current main 46324998103 were green. Supplemental full verification is tracked under current release bead mb-vo9s."
resolution: null
duplicate_of: null
---
Make the shared external link decorator put GitHub and other supplied destination identity marks before the text in rendered Markdown and its callers. Preserve link text, wrapping, image-only behavior, navigation, focus and accessibility. Verify real Markdown, link variants and updated live behavior, document the leading identity-icon convention, and land a separate reviewed PR.
