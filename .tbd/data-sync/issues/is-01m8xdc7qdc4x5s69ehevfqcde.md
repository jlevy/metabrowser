---
type: is
id: is-01m8xdc7qdc4x5s69ehevfqcde
title: Match the Markdown icon hue to link blue
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1042
    at: 2026-12-03T07:55:11.170Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47061085343
    at: 2026-12-03T07:55:11.171Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-03T07:37:20.876Z
updated_at: 2026-12-03T08:02:55.495Z
started_at: 2026-12-03T07:38:35.047Z
closed_at: 2026-12-03T08:02:55.494Z
close_reason: "Palette and generated CLI outputs shipped in #1042 at 301fb76f, with independent exact-head review and hosted CI."
resolution: null
duplicate_of: null
---
Tune Markdown's shared file-family color. Use the link hue and a slightly darker tone in both themes. Preserve the file palette's measured separation and the one family color used across surfaces.

## Notes

Local implementation committed as e00e6be1143299c16c21dcb8d5d44137c999746a on codex/markdown-link-blue. Exact shared link hue 246.71; lightness_rank -0.25 paints oklch(53.00% 0.1386 246.71) / oklch(66.00% 0.1546 246.71), both darker than link. Nearest family PowerShell: delta-E 0.046701 light / 0.051179 dark (floor 0.015). Surface contrast minimum: 4.4003 light, 4.0041 dark. Registry revision 6 and generated contract/golden metadata refreshed. 125 targeted registry/color/taxonomy/design tests passed; 13 golden Python tests passed; 3 tryscript files with 14 commands passed. Contract, palette, hygiene, changelog checks and precommit hooks passed. An isolated pin golden replay showed the documented mb-5zkq module-order issue; replaying the full module passed. Full make verify and real browser proof remain with the parent agent, along with push, PR, review and merge.
