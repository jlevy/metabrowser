---
type: is
id: is-01mb9pbh48867xe9008xj9rvsc
title: Website agent-friendly Markdown mirrors, /llms.txt, and CLI docs footer
kind: feature
status: closed
priority: 2
version: 3
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2027-01-01T22:36:31.694Z
updated_at: 2027-01-01T23:17:15.173Z
started_at: 2027-01-01T22:37:26.602Z
closed_at: 2027-01-01T23:17:15.173Z
close_reason: "Merged Website Stack #1430 (#1426 and #1429) to main (51ccaa3)"
resolution: null
duplicate_of: null
---
Implement Option A for metabrowser.dev: generate /index.md from homepage sources, fix all broken relative links in published docs/*.md via AST-aware Markdown link rewriting, emit <link rel='alternate' type='text/markdown'> and <link rel='describedby' href='...llms.txt'> on every page, generate /llms.txt (llmstxt.org format), add subtle CLI footer pointing agents to uvx metabrowser@latest docs and llms.txt, and add Render Content-Type/Link headers in render.yaml.
