---
type: is
id: is-01m8zq5rpeafavx5bvaamdmfwn
title: Audit and fix end-to-end Codex session visibility in the local viewer
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m8zqcd9z8e3vdwz1r5sycrc1
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
hold: null
hold_until: null
review: null
created_at: 2026-12-04T05:07:03.501Z
updated_at: 2026-12-04T05:10:41.214Z
started_at: 2026-12-04T05:08:09.783Z
closed_at: 2026-12-04T05:08:43.614Z
close_reason: Verified the local spike fixes in ChatGPT and passed the standalone viewer test suite
resolution: null
duplicate_of: null
---
Check the connected session catalog, live meter and historical coverage, conversation details, and exact JSON. Cover synthetic plain and compressed transcripts, paused/live transitions, keyboard and compact layout in ChatGPT’s browser. Keep the spike evidence available for native plugin delivery.

## Notes

The local spike now queries the full Codex index and pages archived and live results independently of file watchers. Session detail gives the conversation its own reading pane and shares retained rows between Conversation and the Metabrowser tree. Cursor paging covers uncompressed, gzip and Zstandard rollouts. The live meter preserves observed counts across watcher changes, and longer-range charts label sampled lower bounds.

Verified in ChatGPT’s built-in browser with the real local catalog and synthetic sources. Exercised catalog pagination, search and sorting, archived conversation and child navigation, older records, Markdown, collapsible plan and tool details, exact JSON popovers, pause/resume, raw-tree scrollback, provenance, keyboard dismissal and compact viewport. All 23 standalone viewer tests passed.

Native delivery remains tracked under mb-tmfs. The complete historical usage ledger remains tracked under mb-46et.
