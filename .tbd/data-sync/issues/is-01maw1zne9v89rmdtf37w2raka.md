---
type: is
id: is-01maw1zne9v89rmdtf37w2raka
title: "Cloud popover: provider-agnostic 3-category taxonomy (API / Git Sync / Local + Errors), clean category chips, and human Status labels"
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
labels: []
dependencies: []
parent_id: is-01m7wysap12x9d1xp4zz3m4sds
created_at: 2026-12-27T15:30:23.816Z
updated_at: 2026-12-27T15:30:23.816Z
---
Unify MenuMeters bars, legend, popover timeline filters, and row badges around one provider-agnostic taxonomy: API (purple, remote forge/service API calls like gh/glab/plugins), Git Sync (blue, remote git fetch/clone/ls-remote/pull/push), Local (teal, loopback HTTP requests + local git reads + local jobs), Errors (red outcome overlay), and Link (probe/connectivity state events visible whenever any remote category is shown). Replace the compact popover's raw Kind + Outcome ('ok', 'subprocess', 'loop') filter bar with color-coded multi-select [API] [Git Sync] [Local] chips (defaulting to API + Git Sync), omit noisy 'ok' labels on healthy popover rows, show semantic category badges instead of 'subprocess', and rename Outcome -> Status with human labels ('Succeeded', 'Failed', 'Timed out', 'Cancelled', 'In progress') in Open Full Logs.
