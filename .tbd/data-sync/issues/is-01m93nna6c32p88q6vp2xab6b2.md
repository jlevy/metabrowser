---
type: is
id: is-01m93nna6c32p88q6vp2xab6b2
title: Enforce the three loading cases through shared design-system components
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106
    at: 2026-12-05T18:22:10.252Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
child_order_hints:
  - is-01m93qdbt9cyhgwsq7teeekfx6
hold: null
hold_until: null
review: null
created_at: 2026-12-05T17:57:33.512Z
updated_at: 2026-12-05T19:04:07.467Z
started_at: 2026-12-05T17:59:15.575Z
closed_at: 2026-12-05T19:04:07.466Z
close_reason: "Shared progress construction and reported stack/chooser cases are implemented at f02cd1332. Exact-head Astra review and hosted ci-ok passed. PR is ready: https://github.com/jlevy/metabrowser/pull/1106"
resolution: null
duplicate_of: null
---
Case 1: a fast completion stays visually quiet. Case 2: missing or unready page content uses the existing delayed breathing placeholder shaped to its slot. Case 3: an already-rendered surface gaining data uses one small delayed spinner in its existing status/control position, like Files crawling. Keep current Files crawl and initial page behavior. Shared typed render/state API owns quiet delay, semantic busy state, accessible announcement, skin and lifecycle. Use a structural enforcement seam and contract invariants, without an inventory of CSS/text assertions. Clearly document how to add a loading state and keep factual advisories, warnings and errors in their existing components.
