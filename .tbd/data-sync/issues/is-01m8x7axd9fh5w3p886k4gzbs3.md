---
type: is
id: is-01m8x7axd9fh5w3p886k4gzbs3
title: Investigate Mermaid rendering across PR diff and document views
kind: task
status: closed
priority: 2
version: 4
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T05:51:46.086Z
updated_at: 2026-12-03T05:56:45.654Z
started_at: 2026-12-03T05:52:24.570Z
closed_at: 2026-12-03T05:56:45.653Z
close_reason: "Investigation complete: comparison-source behavior is documented; complete Document markup and required module availability verified. No diagnosed regression or code change. Browser paint limitation recorded."
resolution: null
duplicate_of: null
---
Investigate a user-reported Mermaid rendering failure in PR browsing. Distinguish source-preserving comparison views from complete-document rendering, verify the installed build and routes, and record public-hygiene-safe evidence. Do not include private repository identifiers, document text, or operational artifacts. This is a read-only investigation unless a narrow verified regression is found.

## Notes

Read-only investigation completed with installed metab 0.16.0. The intended behavior is explicit in docs/reviewing-pull-requests.md (Rendered Markdown in Changes) and docs/project/specs/active/plan-2026-08-21-mermaid-diagram-rendering.md (Non-Goals): comparison views preserve Mermaid source. CLI --show on both the local file and the exact compared revision classifies Markdown, default Document, with complete text; the two file blobs match. The existing server Document render returns HTTP 200 with exactly seven data-kpress-diagram="mermaid" figures and no sanitizer diagnostics. Its Markdown diagram adapter, placement module, Mermaid ESM entry, and KPress diagram/control modules (including their stamped manifest URLs) all return HTTP 200 with JavaScript media types. The targeted comparison returns the complete added-file patch, availability ready. No product regression was diagnosed, and no source, native app, live-server selection, or private repository state was changed. Paint was not observed: CUA local browser access is unavailable, and the existing headless Chrome runner requires a new profile while the mandated external scratch volume is absent; no internal-disk fallback was used. Private identifiers, document text, and operational artifacts are intentionally omitted.
