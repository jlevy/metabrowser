---
type: is
id: is-01masd8140gpth3kdcetpm48b9
title: "Filtered pull requests: say none matches at once on a slow network, and close test gaps"
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T14:49:28.959Z
updated_at: 2026-12-27T15:41:44.352Z
---
From the independent review of pull request 1251 (layer 1). Its one bug is fixed there; these are left.
- First attempt on a hanging network: over a stale whole list with no match, the skeleton stands about
  31 s, where "0 matching · Refreshing…" would be as true as "399 matching · Refreshing…" is.
- Eight of 32 mutations survive: catalogKey without null facets, catalog_fetched or fetched_at;
  subscribers not told of a list change that paints nothing in the panel; pull_cores.py no longer
  waiting for the re-read; the abort in close(); generation when storing rows; due for a stale list
  not asked for yet.
- Keyboard focus on Clear filters is lost at the automatic retry (also before the change).
