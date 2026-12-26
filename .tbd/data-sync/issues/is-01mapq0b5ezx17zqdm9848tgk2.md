---
type: is
id: is-01mapq0b5ezx17zqdm9848tgk2
title: "Address PR #1220 reviews A, B, C, D (hover avatars, avatar host pin, conversation commits)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01mamjydsj214xbaa8bb2p3q67
review: null
created_at: 2026-12-25T13:42:19.565Z
updated_at: 2026-12-26T05:44:56.436Z
closed_at: 2026-12-26T05:44:56.436Z
close_reason: "Merged to main in Stack #1221 (#1218-#1220, merge commit c6a991c); all three GitHub Issues & PR Parity stacks (#1205, #1217, #1221) landed on main; deferred follow-ups remain open in mb-14z0, mb-03dc, mb-1w9n"
resolution: null
duplicate_of: null
---

## Notes

PR #1220 (stack/issues-p3-3-conversation-commits-and-vocabulary @ 1229553f3). Formal GitHub Reviews A, B, C, D (+ Whole-Stack Assessment) published on PR #1220. Fix:
- A1/D2 (High): Render cached contributor avatars in git-panel.js commit hover cards too.
- B1 (Medium Security): Pin avatar URLs in git-panel.js / plugin-sdk-views.js to https://avatars.githubusercontent.com/... so no arbitrary external HTTPS host loads under no-CSP shell.
- A2/C1/C2: Never misattribute null event.author to PR opener in pull-page.js commitRow; update cached row nodes when enriched author/avatar/subject arrives; lowercase event.oid.
- A3/D1/A5/A9: Add position:relative on .github-pull-commit-actor; patch contributor avatars in place in git-panel.js instead of tearing down virtual rows (loading:'eager'); add pulse-digest-rows.js test assertions; update spec base-branch note + file follow-up bead for deferred grouped 'added N commits' / per-row <> browse button.
