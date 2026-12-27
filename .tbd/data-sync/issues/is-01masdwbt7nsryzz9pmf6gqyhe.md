---
type: is
id: is-01masdwbt7nsryzz9pmf6gqyhe
title: "Work offline: open Issues pages keep asking the server and leave failed jobs"
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T15:00:35.271Z
updated_at: 2026-12-27T15:41:44.352Z
---
In manual offline mode the Issues list, an issue's page and the issue prefetch lane started a job about once a minute, each recorded as network_error. Fixed in layer 3 of the fixes stack through gh_budget.connectivity_would_defer. The pull request routes have the same fault, which mb-ggdp covers.
