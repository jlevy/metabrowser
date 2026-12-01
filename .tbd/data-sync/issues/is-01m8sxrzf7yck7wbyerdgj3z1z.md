---
type: is
id: is-01m8sxrzf7yck7wbyerdgj3z1z
title: One read fits fdu's per-read bound, and prioritize replaces its set with fdu's path bound
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpgnx13qyh0ccy4ezbm85
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T23:06:57.894Z
updated_at: 2026-12-01T23:12:43.256Z
started_at: 2026-12-01T23:10:54.349Z
---
Plan step 0.5. A ReadRequest holds at most MAX_QUERIES_PER_READ entry queries (fdu answers them as one lookup under G1) and at most a new contract constant of projections in all, counted as fdu counts them: that lookup as one, each group of a grouped tree and each preset and recency window of a NavigationQuery as one, every other query as one; the constant names fdu's MAX_READ_PROJECTIONS (#231) as its source. /api/diagnostics/pending-tallies (events_route.py: one DiagnosticsQuery plus an EntryQuery and a DirectoryQuery per sampled path) samples only what fits one read, so PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT (settings.py) falls; check every other consumer's request against the bound, the shell page's first tree (server.py inline read) among them. PriorityRequest takes at most a contract constant sourced from fdu's MAX_PRIORITY_PATHS; refresh keeps MAX_COMMAND_PATHS, equal to fdu's MAX_REFRESH_PATHS. Each prioritize call replaces the provider's priority set (fdu's rule, stated by #230); the Python provider stops adding to its set (python_inventory.py prioritize). max_depth stays; fdu ignores it until G37 (a cost difference). Phase 1's fdu job holds each constant equal to its fdu source. Update the Consumer Mapping. Review A4 on #1003.
