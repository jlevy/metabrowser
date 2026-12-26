---
type: is
id: is-01mapq08ja5mzfktaytpsf2tfb
title: "Address PR #1215 reviews A, B (O(N) autolinks, PR hover fallback, anchors)"
kind: task
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
review: null
created_at: 2026-12-25T13:42:16.905Z
updated_at: 2026-12-26T05:35:37.250Z
closed_at: 2026-12-26T05:35:37.250Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---

## Notes

PR #1215 (stack/issues-p2-4-cross-links-previews-and-contributors @ fba743b16). Formal GitHub Reviews A, B published on PR #1215. Fix:
- B1 (Blocker Security) + A1 (High) + B2/A5: Rewrite autolink_github_references in pull_text_render.py as an O(N) CommonMark-aware scanner (zero backtracking regexes, handles \#123 escapes, multi-line <pre>/<code>/<a>, 4-space indented code blocks, link reference definitions, parenthesized URLs, rejects ./.. repo names, matches lowercase gh-N). Pin <5ms on 20KB unpaired '[' and 24KB repeated '#1 ' in unit test!
- A2: link-preview-providers.js fall back to cached pulls when hovering autolinked #N for a PR.
- A3: In-app #issuecomment-<id> navigation onto already-open issue/PR scrolls & highlights.
- A4/B3: activity-model.js:499-511 verify served repo <o>/<r> and matching issue number before localizing GitHub issue URLs.
- A6: DOM node construction in contributors-view.js:1732.
