---
type: is
id: is-01m8hsk0bzwxtsfvqgkar9p35w
title: Read a Git source without switching the served source
kind: task
status: closed
priority: 2
version: 18
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hsk0z0medz8myn1ftjdyyx
parent_id: is-01m8hj8hnhgn8342g68ddfp1ra
child_order_hints:
  - is-01m8j57y7frmk356hv2z13r237
  - is-01m8j57yt2g65dah524wew8q5p
  - is-01m8j57znkteae867eeq29xa37
  - is-01m8j580b6qz1wac4j587dcvef
  - is-01m8j580yh9pyb8b53e4jfvy4m
  - is-01m8j5an7wwd04zk2effecmkg0
  - is-01m8j5pj7mhje7m3c3q9c30r02
  - is-01m8j5pk0240yyp5z62rk25rkb
  - is-01m8j6zbxxafzfg7hqmkq0sde3
  - is-01m8j7wgkcs1vsxygzepa97n1r
hold: null
hold_until: null
created_at: 2026-11-28T19:19:52.446Z
updated_at: 2026-12-25T01:48:50.204Z
started_at: 2026-11-28T19:19:54.454Z
closed_at: 2026-11-29T05:04:12.689Z
close_reason: "Verified on #940 at 0bf6150b. Independent follow-up I, posted tbd dispositions, exact Linux CI and macOS CI passed."
resolution: null
duplicate_of: null
---
Resolve typed sources against the repository authority and scope the returned subject to each read. Preserve checkout and mirror resource lifetime and existing content trust.

## Notes

Checkout resolver and qualified file and folder data reads are implemented in d1db06f95 on codex/source-qualified-routing, with request-local binding and a CLI golden. Moving the branch does not change the fixed revision or the server selection. Standalone mirror support and wiring the rest of the source-scoped serving surface remain.

Serving layer #940 at 0cf8e380 has its clean Astra follow-up in review G. The request-scoped reader keeps cache, file-age, and SQLite identities safe across explicit sources. The admitted-Git cold-start finding is tracked in mb-k8ze.
