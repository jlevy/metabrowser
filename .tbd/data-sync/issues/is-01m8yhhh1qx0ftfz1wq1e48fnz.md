---
type: is
id: is-01m8yhhh1qx0ftfz1wq1e48fnz
title: Align text-adjacent icons through one optical baseline
kind: bug
status: closed
priority: 2
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1050
    at: 2026-12-03T18:35:05.125Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47190250592
    at: 2026-12-03T19:59:41.182Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-03T18:09:22.998Z
updated_at: 2026-12-03T20:45:01.145Z
started_at: 2026-12-03T18:10:22.816Z
closed_at: 2026-12-03T20:45:01.145Z
close_reason: "Merged through #1056 into main at 7d342d7. Each original reviewed PR is marked merged by GitHub. Exact standard CI passed and native development build 6942 was restarted with the merged managed CLI. Post-merge and full source-attested runs are tracked on #1056."
resolution: null
duplicate_of: null
---
Check icons beside text visually, including file navigation and inline filename links, PR row labels, PR titles and PR views. Use one adjustable shared design token for the slight upward offset and apply it by construction. Use the same file icon height beside equal-sized text while the navigation retains a fixed column and inline uses natural icon widths. Preserve standalone icon centering, typography, color and hit targets.

## Notes

Verified live native development build 6942 and metab preview e7df80f in both restored repository windows. At 15 px PT Serif, the README document glyph ends 0.58 px below the baseline (previously 0.37 px above). The Files row glyph is 0.5 px higher and folder titles retain their original scoped CSS. The full combined verification runs against ee1328384, which matches deployed src/metabrowser and apps/macos byte for byte.
