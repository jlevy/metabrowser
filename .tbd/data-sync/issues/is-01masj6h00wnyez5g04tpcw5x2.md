---
type: is
id: is-01masj6h00wnyez5g04tpcw5x2
title: How to bring the offline work stack up to date with main (40 conflicts from pull request 1239, tried and checked)
kind: task
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-26T16:16:02.559Z
updated_at: 2026-12-27T11:14:35.687Z
closed_at: 2026-12-27T11:14:35.687Z
close_reason: "Overtaken: the offline work stack's session brought it up to date with main on 2026-12-27, resolving pull request 1239 in its own way. My layers are rebased onto the result."
resolution: null
duplicate_of: null
---
# Bringing the offline work stack up to date with main

Checked on 2026-12-26 against main at `af7d3e6d3` and the stack's heads: oo-01 `f529a696d`, oo-02 `019aeb560`, oo-03 `24387e09c`, oo-04 `b94bfb3e0`, oo-05 `d53cf08fa`, oo-06 `71b88c372`. All of it was run in throwaway worktrees; no branch was moved or pushed. If one of these has moved since, run the two stops in section 2 again before relying on the counts.

## 1. Where it conflicts

The stack starts from `05df6ab6b`. Main has since gained pull requests 1239 (GitHub refreshes recover from failures), 1250 and 1252. Only 1239 conflicts. Merging main straight into a later head instead shows the same 40 hunks plus the one in oo-04.

| Layer | Conflicts when the stack is rebased onto main |
| --- | --- |
| oo-01, oo-02 | none |
| oo-03 | 40 hunks, all in `src/metabrowser/static/plugin-sdk-views.js` |
| oo-04 | 1 hunk in `tests/dom/contributors-identity-stories.js`, from its second commit |
| oo-05, oo-06 | none, once the two above are resolved as in section 2 |

## 2. How to resolve it

Layer 2 of the fixes stack (pull request 1254, branch `claude/fixes-2-refresh-retry`, `1f49ab6eb`) is 1239 already rewritten for this stack's shared poller, `fetchWithDeadline` and `onConnectivityChange`.
So do not resolve the 40 hunks one by one. Keep the layer's own copy of each file and put layer 2's change on it, which merges without a conflict. Nothing of main is lost: 1239 is main's only change to `plugin-sdk-views.js`.

```bash
L1=819ff77f7; L2=1f49ab6eb       # layer 2, and the commit it sits on
put() {                          # the layer's own copy of a file, with layer 2's change on it
  if git cat-file -e REBASE_HEAD:"$1" 2>/dev/null; then
    git show REBASE_HEAD:"$1" > .own; git show $L1:"$1" > .base; git show $L2:"$1" > .two
    git merge-file .own .base .two || echo "conflict left in $1"
    cat .own > "$1"; rm .own .base .two
  else git show $L2:"$1" > "$1"; fi
  git add "$1"
}
```

1. Rebase the stack onto main. It stops at oo-03. Run `for f in $(git diff --name-only $L1 $L2 | grep -v contributor); do put $f; done`, then continue.
2. It stops at oo-04's second commit. Run the same loop with `grep contributor` instead of `grep -v contributor`, then continue. The rest replays by itself.

This was tried with plain `git rebase`. With `gh stack rebase`, check first that `git log -1 REBASE_HEAD` names the layer's commit. The texts taken at oo-03 mention Cloud Status one layer early; their links resolve.

What this decides at oo-03, for a reviewer or for resolving by hand. The file holds the sources in the order repo-metadata (hunks 2–11), github-contributors (12–21), github-activity (22–30), github-releases (31–40).

| Hunks | Function | Keep | Why |
| --- | --- | --- | --- |
| 1 | constants above `fetchWithDeadline` | both sides, without main's "Measured" paragraph | the four sources need their own 30 s; the measurement was of main's server |
| 2, 12 | state of the first two sources | the layer's `activePostController`, not `pollCount` | the shared poller counts |
| 3, 13, 22, 31 | `cancelWork` | the layer's, ending with main's `standingAsk.abandon()` | `poller.cancel()` replaces main's timer code; an ask aborted here was never judged |
| 4, 5, 14, 15, 23, 24, 32–34 | `fetchStatus`, `fetchPage`, `fetchCursorPage` | the layer's request and errors, sent through `githubRequest`; main's `standingAsk.seen(...)` | `isTransportError`, and Cloud Status from oo-04 on, read the status those errors carry |
| 6–9, 16–19, 25–28, 35–38 | `postRefresh` | the layer's, plus `asked.answer(...)` and `asked.failed(...)` as layer 2 has them | a refusal is `null` here, so main's `REFUSED` goes |
| 10, 11, 20, 21, 29, 30, 39, 40 | `read`, `readOnce`, `onResume` | layer 2's `follow` | main's `standingAsk.due` with the layer's `poller.schedule`, in one place |

By hand, also take from layer 2: `createStandingAsk`, `holdNamed`, `refreshPaused`, `githubRequest`, `isRefreshing`, and `runStates` with `RUN_ABORTED`.
Beware of 42 lines that git merges without a marker: they still use `autoRefreshAttempted` and `autoRefreshWasSpeculative`, which main removed. They are in `startBackgroundRefresh`, `refresh`, `onResume`, `onAcquire`, `onConnectivityChange` and `onInvalidate`; layer 2 has each of them on `standingAsk`.

At oo-04 the one hunk needs both sides: main's `savedGitHubData` and the layer's `objects: observedStore`.

The loops also bring layer 2's copies of 1239's tests. Without them eight of 1239's tests fail at oo-03: some because their `AbortSignal` is not a class (section 4), others because this stack rightly behaves differently, as when it asks again after a request that got no answer.

**Each layer passes alone after this**, main's 1239 tests included. Run at each layer's head: lint, the test files that the layer or 1239 changed, and the transcripts either changed.

| Layer | `make lint-check` | Tests | Transcripts | Startup bytes left |
| --- | --- | --- | --- | --- |
| oo-03 | passes | 505 pass, 43 need a newer Git | 13 of 13 | 346 |
| oo-04 | passes | 445 pass | 21 of 21 | 346 |
| oo-05 | passes | 917 pass, 2 need a newer Git | 11 of 11 | 254 |
| oo-06 | passes | 243 pass | 8 of 8 | 254 |

The tests that need a newer Git (the test machine had 2.43.0) fail there without this change too, so CI has to confirm them. Not run: the whole suite, the macOS app's tests, and a real browser on the rebased layers.

## 3. What becomes of layer 2

It comes out empty: git drops the commit, and pull request 1254 can be closed with a note that oo-03 and oo-04 now hold it (mb-jphr, mb-mt16, mb-euc2, mb-v1ei, mb-ybwq).
That includes what main does not have yet: mb-ybwq (an open contributor's page no longer asks again while the server still names a wait, when its own clock is ahead), the rules and transcript for a connection that goes and comes back, and stories for a partial releases list and for another repository.
Keeping part of it in layer 2 was not tried. Its tests and stories share files with the rest, so that means cutting them by hand.

The other layers follow with `--onto`, leaving layer 2 out. This was run too, with no conflict:

```bash
git rebase --onto <new oo-06> 71b88c372 claude/fixes-1-filtered-pulls
git rebase --onto claude/fixes-1-filtered-pulls 1f49ab6eb claude/fixes-3-issues-pages
git rebase --onto claude/fixes-3-issues-pages acca0e71b claude/fixes-4-saved-data-in-use
git rebase --onto claude/fixes-4-saved-data-in-use 5af86ed30 claude/fixes-5-pool-close
```

## 4. Traps

- **30 s, not 15 s.** `GITHUB_SOURCE_REQUEST_TIMEOUT_MS` stays above `PROJECTION_REQUEST_TIMEOUT_MS`. The server's own waits (`SEED_READ_WAIT_S` and `BUSY_TIMEOUT_MS`) add up to exactly the shorter one; `tests/test_github_source_deadline.py` fails with it.
- **Startup size.** Very little is left; section 2 has the bytes for each layer.
- **Transcript limits.** `cli-ui-contributors` has 1,996 of 2,000 lines from oo-04 on. The one block of `cli-ui-github-refresh-failed-requests` is close to the longest the runner can compare, so split it before adding stories.
- **No notice does not mean no failure.** `describeOperationalStatus` returns null for a connection failure over saved rows, because Cloud Status says it. Code that takes null for "fine" is wrong here.
- **`AbortSignal` must be a class in test sandboxes.** Given a plain object, `fetchWithDeadline` sets no deadline and says nothing. `tests/dom/request-deadlines.js` in layer 2 has the right form.
- **Still worse than main after this.** From oo-03 on, `snapshot_verdict` names no hold while `connectivity_would_defer` is true, so a page does not ask again by itself once GitHub can be reached again; main's does. And when a refresh fails, and its wait ends, all while the page is hidden, the page does not ask again as it is shown, because hidden pages do not poll here.
