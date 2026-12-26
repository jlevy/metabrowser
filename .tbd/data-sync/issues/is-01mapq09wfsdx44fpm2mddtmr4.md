---
type: is
id: is-01mapq09wfsdx44fpm2mddtmr4
title: "Address PR #1218 reviews A, B, C, D (PR commits backend, NUL framing, GhError, admission, perf)"
kind: task
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01mamjydsj214xbaa8bb2p3q67
review: null
created_at: 2026-12-25T13:42:18.254Z
updated_at: 2026-12-26T05:44:56.422Z
closed_at: 2026-12-26T05:44:56.422Z
close_reason: "Merged to main in Stack #1221 (#1218-#1220, merge commit c6a991c); all three GitHub Issues & PR Parity stacks (#1205, #1217, #1221) landed on main; deferred follow-ups remain open in mb-14z0, mb-03dc, mb-1w9n"
resolution: null
duplicate_of: null
---

## Notes

PR #1218 (stack/issues-p3-1-pr-commits-backend-and-routing @ abe5f064b). Formal GitHub Reviews A, B, C, D published on PR #1218. Fix:
- A1/C6 (Blocker): Catch gh.GhError with refresh_outcome_for_error & reset_at (pull_commits_refresh.py); enforce refresh_is_due failure cooldown on absent/stale envelopes (pull_commits_route.py).
- C1/A6/B3 (Blocker+High): Fix ETag 304 pagination when page k has 100 rows to still probe page k+1; check held.reader/held.source before reusing ETags; re-verify active_account() before persisting; check listed.source/listed.reader on read; wrap refresh with _whose(ask.retry).
- B1/A9/C5 (High Security): Switch git log framing in pull_commits.py to NUL (\x00) framing (eliminates commit-message delimiter injection by construction).
- A2/C3 (High): Fix git log ordering/cap so HEAD is never dropped on >250-commit PRs; pass -m --first-parent for merge-commit --numstat; support root commits (4b825dc642cb6eb9a060e54bf8d69288fbee4904) in commit_first_parent_in_pull_comparison.
- A3 (High): Do NOT overwrite PR #n's pull-<n>.json manifest during single-commit rendered diff / image reads (pull_snapshot.py, pull_rendered_diff.py).
- B2/A4 (High Security): Enforce record.source, observed_reader, post-await published revalidation, and lowercase revision in pull_commit_comparison_handler (sidekick.py — race audit).
- A5/B4 (High): Normalize ISO timestamps via _normalize_iso_timestamp; catch per-item ValidationError; guard x-ratelimit-reset with isascii() and isdigit() + try.
- C2/A7 (High): Scope commit job tracking to WeakKeyDictionary[RefreshCoordinator, ...] (no process-global _COMMIT_JOBS); close async TOCTOU before coordinator.start; read envelope before start (race audit).
- C4 (High): static/pull-route.js:385-393 route /pull/<n>/commits (file==='') through showCommit('') / clear commit detail.
- D1/D2/A8/C7 (High): Query contributor profiles/attributions directly by commit SHA/email instead of read_contributors_snapshot(); cache local git log --numstat commits by (source,base,head) in bounded LRU; include enriched author fields + base_ref/capped/truncated in pull_commits_etag; verify macOS contract (#1220 A8).
