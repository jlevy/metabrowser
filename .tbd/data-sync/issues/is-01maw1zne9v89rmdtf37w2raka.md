---
type: is
id: is-01maw1zne9v89rmdtf37w2raka
title: "Cloud popover: provider-agnostic 3-category taxonomy (API / Git Sync / Local + Errors), clean category chips, and human Status labels"
kind: feature
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
labels: []
dependencies: []
parent_id: is-01m7wysap12x9d1xp4zz3m4sds
child_order_hints:
  - is-01maw5tepsr6rq1r9p03xytym5
  - is-01maw5tg077samxqy4a4573hj9
  - is-01maw5tgmf4savsbsprvy5jqjz
  - is-01maw5thge0nqmx0gway9ggtsq
  - is-01mawcxt1jtnvm42rb1pjj68ge
review: null
created_at: 2026-12-27T15:30:23.816Z
updated_at: 2026-12-27T21:43:49.791Z
closed_at: 2026-12-27T21:43:49.791Z
close_reason: "Merged PR #1262 into main"
resolution: null
duplicate_of: null
---
Unify MenuMeters bars, legend, popover timeline filters, and row badges around one provider-agnostic taxonomy: API (purple, remote forge/service API calls like gh/glab/plugins), Git Sync (blue, remote git fetch/clone/ls-remote/pull/push), Local (teal, loopback HTTP requests + local git reads + local jobs), Errors (red outcome overlay), and Link (probe/connectivity state events visible whenever any remote category is shown). Replace the compact popover's raw Kind + Outcome ('ok', 'subprocess', 'loop') filter bar with color-coded multi-select [API] [Git Sync] [Local] chips (defaulting to API + Git Sync), omit noisy 'ok' labels on healthy popover rows, show semantic category badges instead of 'subprocess', and rename Outcome -> Status with human labels ('Succeeded', 'Failed', 'Timed out', 'Cancelled', 'In progress') in Open Full Logs.
