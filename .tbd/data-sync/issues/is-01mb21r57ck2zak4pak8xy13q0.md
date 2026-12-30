---
type: is
id: is-01mb21r57ck2zak4pak8xy13q0
title: "Harmonize PR and Issue headers: author+ages row, unified badges+labels row, branch row with right-aligned Browse code"
kind: task
status: closed
priority: 1
version: 5
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
review: null
created_at: 2026-12-29T23:21:44.427Z
updated_at: 2026-12-30T01:47:38.072Z
closed_at: 2026-12-30T01:47:38.072Z
close_reason: "Merged in PR #1308"
resolution: null
duplicate_of: null
---
Unified PR and Issue page header layout:
1. Title + #number (with View on GitHub on the right)
2. Author + ages + discussion line directly under title:
   - PR: '<avatar> jlevy wants to merge N commit(s) · Opened 2d ago · [💬 N comments]' (+ stack chip at right end if stacked)
   - Issue: '<avatar> jlevy opened 2d ago · [💬 N comments]' (consistent with PR)
3. Unified wrapping row of all status badges, readiness badges, issue-type chips, and GitHub labels:
   - PR: '[ Open ] [ Ready to merge ] [ repo tooling ] [ plans and docs ] [ research ]'
   - Issue: '[ Open ] [ Issue Type ] [ label1 ] [ label2 ]'
4. Branch row (PRs): '<head> → <base>' on the left, 'Browse code' on the right
5. Change size + Diff summary (PRs): '1 commit · 3 files changed · 30.5 KB compressed (89.8 KB raw diff)'
Check Stack page header consistency as well.

## Notes

First-principles header information hierarchy (also document in docs/design-system.md):
1. Title (#number + View on GitHub)
2. Who opened & when (+ discussion tally, stack chip on right)
3. All badges & labels (state, readiness/type, GitHub labels together on one wrapping row)
4. Branches & browsing (<head> → <base> on left, Browse code on right; PRs/Stacks)
5. Details of the change (change size line + Diff summary; PRs/Stacks)
Apply matching priority order to Issues (Title → Who opened & when + comments → All badges & labels) and Stacks.
