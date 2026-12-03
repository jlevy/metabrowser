---
type: is
id: is-01m8xdc87aknjm41bxsynn9p8j
title: Indent file-type families under Overview Details headings
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1043
    at: 2026-12-03T07:55:11.526Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47061648978
    at: 2026-12-03T07:55:11.527Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-03T07:37:21.385Z
updated_at: 2026-12-03T08:23:10.457Z
started_at: 2026-12-03T07:39:02.893Z
closed_at: 2026-12-03T08:23:10.456Z
close_reason: "Landed as #1043 at be2421f0 after independent review and hosted Chrome tests for both the Overview hierarchy and metric alignment."
resolution: null
duplicate_of: null
---
In Files Overview Details, nest family labels below each category heading and distinguish extensions from their parent family. Keep metric columns aligned and check the narrow layout.

## Notes

Local implementation commit 23f42aacfef7575655fee03b13abbb06d96a5b09 is ready for parent review. Frozen make format and make lint-check passed, plus configured pre-commit checks and Node syntax checks. Existing Chrome fixture now verifies category/family/extension text nesting, containment, metric alignment and wrapping across pane widths and font sets. Hosted Chrome and full verify remain with the parent; no local browser profiles, builds, pushes or PR were created because the required scratch volume is unavailable.
