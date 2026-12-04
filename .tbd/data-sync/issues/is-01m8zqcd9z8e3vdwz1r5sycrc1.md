---
type: is
id: is-01m8zqcd9z8e3vdwz1r5sycrc1
title: Independent Astra design review of the Codex sessions viewer
kind: task
status: closed
priority: 2
version: 16
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - design
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
child_order_hints:
  - is-01m8zqes4rpscb10aqp1pytz6z
  - is-01m8zqesmdszc44xhhay37dbpt
  - is-01m8zqjfafr17zq7yh6gxh1ge1
  - is-01m8zqjfrz68fs815nmktb7y63
  - is-01m8zqjg7ygeznnemw3m8nj8a6
  - is-01m8zqq6ha8es8386k05p9raq6
  - is-01m8zqq712p9es2rmkv7fpjywf
  - is-01m8zqq7fftc93nk09za03rezj
  - is-01m8zqq7yhnk8p2cdb794mvajy
  - is-01m8zqq8d4brs4592ed11kty22
  - is-01m8zqq8vvz19br3y5ctfej125
  - is-01m8zr3pttzpq2rhee1bmx8k42
hold: null
hold_until: null
review: null
created_at: 2026-12-04T05:10:41.214Z
updated_at: 2026-12-04T05:31:03.557Z
started_at: 2026-12-04T05:11:09.369Z
closed_at: 2026-12-04T05:31:03.556Z
close_reason: Independent review findings tracked and verified in the local prototype
resolution: null
duplicate_of: null
---
Review the complete viewer against actual Metabrowser components and design tokens. Record evidence and acceptance criteria for catalog, overview and charts, popovers and keyboard, transcript, and raw records. Track each confirmed fix and any shared design-system extension, then verify the corrected workflow in the built-in browser.

## Notes

Independent Astra review used synthetic sessions in ChatGPT at desktop and narrow widths. It found issues in link semantics, live catalog freshness, tab semantics, detail dialogs, deep Back navigation, status announcements, turn grouping, chart values, raw locators, prompt height, indexed-only transcripts, and hover styling. Each finding has a child bead.

The revised prototype passed 31 tests. The built-in browser verified new entries arriving without reload, current selection and roving links, focused dialogs, text and chart details, nested child navigation, and Back restoring the root’s paused inspection after two levels. An indexed-only fixture opened its recorded conversation and Raw JSON with item ordinals and a disabled Live control.

Shared production-component extraction remains under mb-3vlx, native delivery under mb-tmfs, and on-demand child timelines under mb-r41a.
