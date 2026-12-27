---
type: is
id: is-01masdwbt7nsryzz9pmf6gqyhe
title: "Work offline: open Issues pages keep asking the server and leave failed jobs"
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
review: null
created_at: 2026-12-26T15:00:35.271Z
updated_at: 2026-12-27T16:05:44.602Z
closed_at: 2026-12-27T16:05:44.602Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
In manual offline mode the Issues list, an issue's page and the issue prefetch lane started a job about once a minute, each recorded as network_error. Fixed in layer 3 of the fixes stack through gh_budget.connectivity_would_defer. The pull request routes have the same fault, which mb-ggdp covers.
