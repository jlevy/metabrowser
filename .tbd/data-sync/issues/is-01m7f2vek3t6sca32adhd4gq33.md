---
type: is
id: is-01m7f2vek3t6sca32adhd4gq33
title: Object data model, views, and view state
kind: epic
status: in_progress
priority: 0
version: 33
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/453
    at: 2026-11-20T19:14:54.878Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/570
    at: 2026-11-20T19:14:54.879Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1125
    at: 2026-12-15T15:51:07.366Z
labels:
  - linear
  - Feature
dependencies: []
child_order_hints:
  - is-01m7kchtj4fw8xr6cqrjxen0ba
  - is-01m7kchv2nan1dcd9ad4mhwfw8
  - is-01m7kchvk4fztkxw0wfjrdahvr
  - is-01m7kchw2tyf5xxd9vkgqz2py0
  - is-01m7kchwjz8ccxpxq4zy82c4f5
  - is-01m7kchxb9vjmsxz3q6f57fsqa
  - is-01m7kchxxbppkwbbk0egc0r4xm
  - is-01m7kchyd90zv870mp4q856has
  - is-01m7kchyybxgp1syp0g1t968vv
  - is-01m7kchzfvn5kjgn33c5dwxa4k
  - is-01m7kcj00zrdycfj1pfgan5ad8
  - is-01m7kcj0h21ag8mg8jvy5vphd8
  - is-01m7kcj10pdf3kgddaacfs5t38
  - is-01m7kcj1g467xr9syzqj4j4fm6
  - is-01m7kcj1zhedcbge81ch06x6pk
  - is-01m7r76k6f8m2een1fvgt1a1ea
  - is-01m7wy7nzthzeq8efj0p7qckbd
  - is-01ma7gv250zyv2vsrrfy1982cf
  - is-01ma7gv30rbv5rdatr45g4h8x8
  - is-01ma7gv3shgj858cd7w08f4cxr
  - is-01ma7gv4kwjc70rk6pc91jkqsf
  - is-01maphq3m7gphffd6x7han056c
created_at: 2026-11-15T07:48:21.218Z
updated_at: 2026-12-25T12:09:54.051Z
duplicate_of: null
extensions:
  linear:
    id: 57820908-dc29-41e5-bba7-21e54f4df749
    linked_at: 2026-11-20T19:16:41.922Z
---
Approved 4-phase plan (docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md, merged in PR #1125, superseding PR #570). All decisions OD-1 through OD-8 settled as Option A (including Track Order A and OD-8 keymap: Issues=I, sqlite/fsqlite Info=D, folder Files=L). Prerequisite SQLite WAL + ProviderBlobStore cache (CATALOG_SCHEMA = 6, mb-vzw0) is live on main.

## Notes

2026-11-20 audit: The object model, view model, Recent tab, agent interface, host mode, plugin authoring and implementation map are in plan PR #570 (open, mb-aumr in progress). Host mode's beads are the epic mb-ycjx.
