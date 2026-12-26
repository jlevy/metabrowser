---
type: is
id: is-01mapq07cvpee9sm8szx28jnez
title: "Address PR #1213 reviews A, B, C, D + stack A6/A7 (conversation, rail & XSS/ReDoS)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
review: null
created_at: 2026-12-25T13:42:15.706Z
updated_at: 2026-12-26T05:35:37.238Z
closed_at: 2026-12-26T05:35:37.238Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---

## Notes

PR #1213 (stack/issues-p2-2-shared-conversation-and-rail @ 5ee3ae545). Formal GitHub Reviews A, B, C, D published on PR #1213. Fix:
- A1/C1 (Blocker): Fix parseUnifiedTimelineProjection & groupReviewThreads (conversation-view.js:298-300,848-855) to match ReviewThreadState wire schema (string root_comment_id, optional/derived id).
- A2/C2 (Blocker): Fix all 11 wire field names in renderTimelineEventRow (conversation-view.js:530-746) to match timeline_events.py (commit_oid, previous_ref_name/current_ref_name, requested_reviewer/requested_team, source_*/subject_*, issue_type_name/prev_issue_type_name, source_state_reason === "not_planned"|"duplicate") + add Python->JS wire-schema parity test!
- B1 (High Security): Strictly validate internal href (single leading /, not //, safe allowlisted route prefix) in commitRef/entityMention (github-ui.js, conversation-view.js, metadata-rail.js) to prevent javascript: XSS.
- B2 (High Security): Replace O(N^2) regex in extractSuggestionBlocks (conversation-view.js:774-784) with O(N) line-by-line fence parser.
- Stack-level A6 (High): Call mb.ownDelegate(copyBtn) on commitRef({copyable:true}) (github-ui.js:898-910).
- User mb-ecqn / A7: Delete duplicate .github-milestone-pill/.github-issue-type-pill CSS block (styles.css:3307); delete .github-rail-label and use labelChip/.github-pull-label directly (metadata-rail.js:289); align .github-team-mention & .github-reaction-pill to --radius-chrome + --compact-chip-height.
- A3/A4/A5/B3/C3/D1: Fix stickyHeaderBar intersection (boundingClientRect.bottom <= rootTop); open ancestor <details> in scrollToCommentFragment; remove double decorateExternalLink in commitRef; clamp milestone pct to [0,100]; map duplicate->not_planned; cache parsed SVGs in registryIcon.
Verify: pytest -q tests/test_github_conversation_rail_session.py tests/test_design_vocabulary.py.
