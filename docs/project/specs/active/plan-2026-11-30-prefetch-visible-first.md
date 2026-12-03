# Feature: Prefetch What Each View Shows First

**Date:** 2026-11-30

**Author:** Joshua Levy, with Claude

**Status:** In progress under `mb-fnfr`. Reusing the kept comparison and first-document
paths is underway. The loading audit, remaining prefetch paths, and acceptance rerun are
open.

## Overview

A reader should never open a pull request tab, or a pull request they can see in the
Pulls list, and then watch it load.
Metabrowser already prefetches in many places, and a pull request’s comparison is held
in one keep the whole document shares, which joins a read on its way and answers a
second from memory. The gaps are the reads that do not go through it: the Docs tab’s
comparison, the rendered documents both Docs and Changes draw first, which the server
answers `no-store` and every mount fetches again, and the pages’ polling.
The server’s prefetch lane runs one item at a time, and its hourly caps count items
started rather than what GitHub charged.
This plan makes every read idempotent and cheap to repeat, so that prefetching can be
aggressive, and orders that prefetching by what each view shows at its top: first what
the reader is most likely to see next, then everything deeper while the page is idle.

It is the product rule that the measurement campaign in
[the post-load performance plan](plan-2026-11-26-post-load-performance.md) measures; it
uses that campaign’s instruments and ledger where they fit.

## Goals

- **No loading after a click on something visible.** Switching a pull request page’s tab
  (Guided Review, Conversation, Docs, Changes, Checks), or opening a pull request whose
  row is in view, shows its top content on the next frame, with no spinner, placeholder,
  or “Refreshing…” line, once the page has been open and idle for a moment.
- **Idempotent reads.** A read of something already held or already in flight joins it.
  Nothing on the client or the server fetches the same thing twice for the same
  revision. A repeated read costs a lookup, not a request.
- **Priority by what is on screen.** Prefetch in tiers: the top of each tab of the open
  pull request; then the rows in view and the top of the tab each would open on; then
  the rest of those tabs and the rows beyond the fold, for as long as the page is idle
  and the budget allows.
- **Aggressive within the GitHub budget.** With repeats free, spend the budget on
  prefetch rather than holding it back: conditional requests that answer `304` cost
  nothing, and the governor (`gh_budget.py`) still bounds the account.

## Non-Goals

- Changing what any view shows, or its layout.
- Prefetching content no visible view leads to, such as pull requests outside the list’s
  loaded pages.
- Replacing the governor or the rate-limit floor; this plan spends inside them.

## Background

Measured 2026-11-30 on this repository served from a clone of `main`, in headless Chrome
at 1200 × 820, with live `gh`, on a host at a load average of 20 to 140, so the timings
are diagnostic, not judged.
The probe is `attic/gui-demo/probe/pull-load.mjs` on the gui-demo branch: it samples
every visible element whose class names loading, pending, a skeleton, a placeholder, or
refreshing, every 40 ms, and counts the page’s fetches from Resource Timing.

| Surface | What a reader sees | For how long |
| --- | --- | --- |
| Pull request page, first open (`/pull/974`) | Guided Review placeholder bars (`github-pull-loading`) | 1.2 s |
| Same | The size placeholder in the summary line (`github-pull-summary-pending`) | 0.6 s |
| Same | “Refreshing…” (`mb-refreshing`) on a pull request merged a day earlier | 1 to 6 s |
| Pulls list beside it | Every visible row’s change-line placeholder (`github-pulls-change-pending`) | over 7 s |
| Docs tab, after the page settled | A spinner (`github-pull-diff-loading`) | 0.09 to 0.26 s |
| Conversation, Changes, Checks, Guided Review, after the page settled | Nothing | — |

The Docs spinner is a read that nothing prefetched.
The page prefetched the whole comparison and the first screen’s documents in their
Concise view, with `prefetch=1`, and Docs asks for the comparison narrowed to
`group=type:docs` and for each document in its `prefer-full` view: other addresses.
Pressing D read the narrowed comparison (78 ms) and then the three documents, and a
second visit to Docs, which the browser’s cache answered the comparison for, still read
the documents again, since the route answers them `no-store`.

In 28 s on that one page, the browser made 193 requests for 84 distinct addresses:
`pull-cores-prepare` 50 times, `pulls-prefetch` 30 times, `stacks` 8 times, the open
pull request’s record 7 times, and `pull-refresh` 6 times, most of them about once a
second.

The prefetch lane (`pull_prefetch.py`, read from `GET pulls-prefetch` at the end of the
run) was running one record, with 15 items queued behind it, records and files lists
taking turns. A record from GitHub took 3 to 5 s, so the visible rows’ change lists
waited behind records.
Its caps are 12 records and 20 files lists an hour (`RECORDS_PER_HOUR`,
`FILES_PER_HOUR`), while GitHub reported 3,926 of 5,000 core points left that hour.

## Design

### Approach

**One idempotent read per thing, on both sides.** The comparison keep
(`createComparisonKeep` in `comparison-prefetch.js`) is the model: answers by key within
a bound on their size, a request on its way joined by a second asker and abandoned only
when every asker has gone, and a key that names the commits, the build, and the store,
so nothing invalidates it but a new key.
Every read a tab draws its first screen from goes through such a keep, at the exact
address and view the tab will ask, so that a prefetch is a read the tab then finds:
first the Docs tab’s narrowed comparison, then the rendered documents, then the guided
review’s first steps and the conversation’s parts.
The keep moves into the SDK when a second plugin needs it, the diff plugin’s rendered
documents being the first.
On the server, the lane’s jobs already run under the pull request’s key, which a
reader’s request joins and promotes, and the rendered documents are kept one projection
a file; the audit checks each route the pages read for the same.

**Push, not poll.** Where a page polls to learn that a refresh finished
(`pull-cores-prepare`, `pulls-prefetch`, the record), it waits on the server’s event
instead, or asks once with the validator it holds, so an unchanged answer is a `304` and
repaints nothing.

**Tiers of prefetch, in order.**

1. The open pull request: its record, header sizes, and the top of every tab: the guided
   review’s first steps, the first screen of the conversation, the first rendered
   document, the first files of the changes, and the checks summary.
2. The rows in view: each row’s change line, then its record and the top of the tab it
   opens on, in row order from the top.
3. The J/K neighbours of the open row, then the rows below the fold, then the other tabs
   of the rows in view.

A tier starts when the one before it is done or waiting on the network, and all of it
stops when the page is hidden.
Files lists the store can give locally go first in every tier, as they do now, since
they cost GitHub nothing.

**A lane that keeps up.** The server lane runs a few items at once instead of one, files
lists ahead of records within a tier, and its hourly caps count the points GitHub
charged rather than the items started, so a refresh that answers `304` costs the cap
nothing. Speculative work’s share of the process’s ceiling (`SPECULATIVE_CORE_PER_HOUR`)
and the governor’s floor stay the bounds, since several servers share one account.

**“Refreshing…” only when it is news.** A record the catalog says is current is shown
without the refreshing line; the line appears only when the catalog says the record
changed, or when a refresh the reader asked for is running.

### Components

- `builtin_plugins/github/comparison-prefetch.js`: the keep, and the Docs comparison’s
  key.
- `builtin_plugins/diff/index.js`: the rendered documents’ keep, and its prefetch at the
  view a tab opens with.
- `src/metabrowser/static/` SDK: the keep, once two plugins share it, and the event a
  page waits on.
- `builtin_plugins/github/pull-page.js`, `pulls-panel.js`: read through the keeps, and
  ask for the tiers.
- `builtin_plugins/github/pull_prefetch.py`, `gh_budget.py`: the lane’s concurrency,
  order, and caps.
- `pull_freshness.py` and the page’s refresh state: when “Refreshing…” shows.

### API Changes

`POST /api/plugin/github/pulls-prefetch` gains the tiers in its body, in order, in place
of the flat lists. It is an internal contract (the server, the shell, and the built-in
plugins ship together), so it changes everywhere in one commit, with its golden.

## Implementation Plan

### Phase 1: Prefetch Visible First

- [x] Docs reads its narrowed comparison through the keep, prefetched once the page
  knows the comparison changes a document: a second visit to Docs shows no spinner and
  sends no comparison request.
- [x] The rendered documents through a keep, prefetched at the view each tab opens with:
  Concise for Changes and `prefer-full` for Docs.
  A first visit to Docs shows no spinner and sends no request for its documents.
- [ ] Add the loading audit: a gui-demo scenario that opens the Pulls list, opens
  several visible pull requests, and visits every tab, with every loading class above in
  the target map’s `busy` list, and a report of each loading state seen and for how
  long, per step. Record the baseline in the ledger.
- [ ] Audit double fetching from the same run: every address fetched more than once for
  the same revision, client and server, with a golden for the server’s join behaviour
  where one is missing.
- [ ] The keyed read cache in the SDK, with tests for joining, revision invalidation,
  and disposal; move the pull page, Pulls list, and guided review reads onto it.
- [ ] Replace the polling loops with the server’s event or a validated single ask.
- [ ] The tiered prefetch ask, client and server, with the lane’s concurrency, order,
  and caps; goldens for the new body.
- [ ] The Docs tab’s first document and the guided review’s first steps in tier 1.
- [x] “Refreshing…” only when the catalog says the record changed.
- [ ] Rerun the audit: no loading state after the page has settled, on any tab or any
  visible row, and the cold-open times recorded against the baseline.

## Testing Strategy

- The loading audit is the acceptance check: zero loading states on a tab switch or a
  visible row after the page settles, and no address fetched twice for one revision.
- Unit tests for the read cache and the tier ordering, browserless against the
  production modules as the parity rules require.
- Goldens for the prefetch route’s new body and the lane’s order, against the fake `gh`.
- The post-load campaign’s journeys, rerun on the integrated change, for the guards it
  names: startup cost, memory, reads on screen, and rate-limit spending.

## Rollout Plan

One stack of pull requests on `main`, the audit first, each layer passing `make verify`.

## Open Questions

- How many items should the lane run at once before it competes with a reader’s own
  requests on a slow network?
  The audit’s cold-open times decide it.
- Should the client cache outlive a page reload (IndexedDB), or is the server’s cache
  enough for a reload to be instant?

## References

- [Post-load navigation and fetch performance](plan-2026-11-26-post-load-performance.md)
- [PR freshness and prefetch](../done/plan-2026-11-11-pr-freshness-and-prefetch.md)
- `src/metabrowser/builtin_plugins/github/pull_prefetch.py`, its module docstring

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
