---
type: is
id: is-01masm5f42emd22j6e6rqfyanf
title: "PR #1255 A5: say the rail's links could not be fetched where reading them again will not help"
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T16:50:25.026Z
updated_at: 2026-12-27T15:41:44.352Z
---
Suggestion from review A on PR #1255 (https://github.com/jlevy/metabrowser/pull/1255#pullrequestreview-6515726889).

The metadata rail says 'Not fetched yet' (src/metabrowser/builtin_plugins/github/metadata-rail.js:181-184) while what is linked is null: for a pull request whose timeline is missing or 'unavailable' (pull-page.js describePullMetadata, development), and for an issue whose record is not enriched (issue-page.js). When the read can never succeed, as for a timeline that stays 'unavailable' or an issue whose GraphQL read GitHub refuses, the text stays forever. Where the answer says asking again will not help (retryable false), say 'Could not be fetched' instead.

Waits on: the answer carrying whether the timeline or enrichment read is retryable to the page, a design decision on which outcomes count as final.
