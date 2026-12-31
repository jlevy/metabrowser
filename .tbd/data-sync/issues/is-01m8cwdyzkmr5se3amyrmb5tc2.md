---
type: is
id: is-01m8cwdyzkmr5se3amyrmb5tc2
title: "test_nothing_in_the_files_panel_moves_from_document_start_to_settled: a 0.00004 shift once in CI"
kind: bug
status: open
priority: 3
version: 10
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555474843/job/145784674100
    title: Repeated Files navigation shift with exact rectangles
    at: 2026-12-05T18:57:03.223Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/53004329252/attempts/1
    title: "Website PR 1365 at 27a9a68be: Refresh x263 to x200 at 716 ms before first tree frame at 1082 ms. The shift matches the 61 px network control plus 2 px gap. Reproduce with a server response split before that control."
    at: 2026-12-31T17:12:09.005Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-26T21:33:20.755Z
updated_at: 2026-12-31T17:12:10.757Z
started_at: 2026-12-05T18:56:33.837Z
---
CI on https://github.com/jlevy/metabrowser/pull/891 at d9463651 (run 45897013864, attempt 1, chrome 1/6): tests/test_files_totals_stable_chrome.py failed one of its 31 cases, 'ignored slow 180px light', with a layout shift of 4.4e-05 at 103 ms whose sources were button#nav-refresh.icon-btn.nav-refresh and div#root-details.root-details. The PR touches no Files panel code; the same test passed 3/3 locally at that head and on the job's one re-run. Find what moves the refresh button and root details by a fraction of a pixel on a slow, narrow pane, rather than loosening the zero-shift bound.

## Notes

Recurred 2026-11-27 on https://github.com/jlevy/metabrowser/pull/912 at a9ddb1cd (run 45925705141, attempt 1, chrome 1/6): case 'none unknown slow 300px dark', shift 2.77e-5 at 94 ms, source button#nav-refresh alone, before the panel's first frame (105 ms). At the 1280x900 window and the 24 px icon button that score is a move of roughly 30 px. The pane is at its default 300 px here, so the width script cannot explain it. Passed 3/3 locally at that head. The session now records each source's previousRect/currentRect and the viewport (tests/dom/files-totals-stable-chrome.mjs), so the next failure says which way it moved.

Recurred on #1071 (2677518b0) run 47555474843 job 145784674100. Case ignored slow 300px dark at 94 ms. The 24px refresh button moved from x=263 to x=231, with no other contributing source. Scope is the inherited Files navigation layout test. Retried the failed shard once on the same revision.

Static review confirms the involved Files header markup, stylesheet and test are unchanged from main. The 32px movement matches the reserved settings control and gap. The leading hypothesis is an incremental HTML paint before the following settings element has been parsed. A deterministic split response would verify this. Consider reserving both trailing controls in one server-rendered wrapper if confirmed.

Attempt 2 of the same #1071 hosted run passed without code changes. The inherited Files navigation shift remains open for a targeted fix.
