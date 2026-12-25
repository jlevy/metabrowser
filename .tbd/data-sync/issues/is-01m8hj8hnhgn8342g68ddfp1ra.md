---
type: is
id: is-01m8hj8hnhgn8342g68ddfp1ra
title: Restore explicit Git source choices through history and copied addresses
kind: feature
status: closed
priority: 2
version: 15
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: codex@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01m8hsjz02w9mycn16dvs37s1e
  - is-01m8hsk0bzwxtsfvqgkar9p35w
  - is-01m8hsk0z0medz8myn1ftjdyyx
  - is-01m8hsk1j3j63phape41hbvq5f
  - is-01m8jwqfdfk22yejcgn1hhyyb2
hold: null
hold_until: null
created_at: 2026-11-28T17:11:49.680Z
updated_at: 2026-12-25T01:48:46.166Z
started_at: 2026-11-28T22:19:48.634Z
closed_at: 2026-11-29T05:44:03.846Z
close_reason: "The navigation stack #942 passed exact-head Linux and macOS workflows across #930, #940 and #941. Browser and native history, branch freshness, pinned revisions, clipboard, and title-bar layout were verified end to end. Independent reviews, guides, and disposition replies are published."
resolution: null
duplicate_of: null
---
Implement phase 2 after the draft spec is reviewed. Specify source-qualified routes and validate restoration in browsers and the native host without changing other windows.

## Notes

Phase 2 routing decision. The URL describes the intended view, including Git source, path, presentation, and fragment. A named branch or PR-head route follows the named ref, a fixed revision serves the exact commit, and a working-tree route serves the live checkout. Direct open, reload, and navigation through built-in browser or WebKit history use the same serving and cache-validation rules. Do not add history-specific commit storage, source-switch replay, or a separate resolver. Resolving one view must leave other windows on their own sources.

Astra reviewed design PR #927 and the current serving code. Preferred candidate: one code-browsing family using /tree/worktree/<path>, /tree/branch/<name>/<path>, /tree/rev/<oid>/<path>, and /tree/pull/<number>/<path>. Percent-encode a branch name as one segment. Keep existing PR and commit-diff pages, and preserve the documented behavior of old unqualified links. Produce scoped source reads for the rendered page, including its data and raw files. A render may use its resolved object ID for consistency across its reads; links and browser history keep the selector from the URL. Browse code becomes an ordinary link.

Acceptance: open a file on main, leave the page, advance main, then go Back in Chromium and native WebKit. Ordinary foreground refresh should bring the view to the new tip. Repeat with a fixed revision, a second window on a different source, and a direct copied URL. Test browser back-forward cache using the existing page lifecycle and measure whether a stale first paint occurs. Cache headers alone are not a guarantee. The URL spelling is a proposal pending this validation.

Implementation started in codex/source-qualified-routing at d1db06f95 from main. Codec and checkout file API are tested; qualified browser code pages, raw and plugin reads, Browse code links, and cross-host history verification remain.

Implementation is in GitHub stack #942 (#930, #940, #941). Independent tbd follow-ups are pinned to the current heads. In Chromium and native WebKit, revisiting a named branch resolves the current tip and a fixed revision keeps its commit. The guides show each layer and their shared acceptance checks.
