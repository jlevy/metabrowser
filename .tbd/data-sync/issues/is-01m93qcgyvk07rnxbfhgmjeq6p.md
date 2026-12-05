---
type: is
id: is-01m93qcgyvk07rnxbfhgmjeq6p
title: Diagnose cold Agents usage fixture timeout in hosted Chrome
kind: bug
status: in_progress
priority: 2
version: 12
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47551166415/job/145771262952
    title: Layout layer before-navigation fixture timeout
    at: 2026-12-05T18:31:44.501Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1085
    at: 2026-12-05T18:34:14.819Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555476470
    title: Layout layer CI passed on fixture fix
    at: 2026-12-05T19:00:56.099Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555476125/job/145784799941
    title: Earlier layout layer reproduces usage readiness failure
    at: 2026-12-05T19:04:04.605Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557490031
    title: Current exact run on the fixture’s originating layer
    at: 2026-12-05T19:07:40.680Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91e6gn5fm6ct2sx3z0f44h4
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:27:42.682Z
updated_at: 2026-12-05T19:07:40.681Z
started_at: 2026-12-05T18:28:11.797Z
closed_at: null
close_reason: null
resolution: null
duplicate_of: null
---
CI run 47551166415 on the #1085 layout layer timed out in the Agents Usage fixture before browser navigation. Record per-attempt coverage and request phase, identify the cause, and verify the owning layer in Chrome. The captured job is 145771262952.

## Notes

The #1085 fix passed hosted run 47555476470. The #1081 CI run 47555476125 then reproduced the same prior test fixture gap: the cold usage poll found only the Claude fixture and exhausted the deadline. Move the already-verified catalog readiness change to the earlier layer and retain the top provider-aware fixture setup.
