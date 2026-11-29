---
type: is
id: is-01m8jbndxrbwjr6bmbyd3h3pdr
title: Pinned deadline fixture can reach the Markdown memory guard first on Python 3.14t
kind: bug
status: in_progress
priority: 1
version: 3
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hmakgyx3k77mn13v0yj6ek
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T00:35:46.231Z
updated_at: 2026-11-29T00:37:32.602Z
started_at: 2026-11-29T00:36:16.737Z
---
Exact postmerge main CI 46206054474 at 9237538d7f54e73d74dc714534e72db4dfd24185 failed unit (3.14t, 2/2), job 141169388633: tests/test_inert_render_deadline.py::test_a_pathological_pinned_document_is_refused_at_the_deadline_while_the_server_answers expected HTTP 422 but got 503 at line 137. The log states Markdown child reached its memory budget on slow.md; a later reload reached render_deadline after 5.01 seconds. The test uses a 2 MiB pathological token run and assumes the deadline guard wins. No matching known-flake bead was found in open/closed pathological, render_deadline, or memory-budget searches. The production memory response is deliberately uncached because allocator pages can be retained from earlier requests; inspect exact code and independent RSS regression coverage, then isolate the deadline fixture without weakening production limits, widening waits, or removing its real-child render and responsiveness assertions. Full exact latest-main-red gate and independent review required before merge. Evidence: https://github.com/jlevy/metabrowser/actions/runs/46206054474/job/141169388633
