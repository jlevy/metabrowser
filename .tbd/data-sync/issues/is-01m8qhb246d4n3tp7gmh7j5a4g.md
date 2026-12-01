---
type: is
id: is-01m8qhb246d4n3tp7gmh7j5a4g
title: Tiered prefetch ask and a lane that keeps up
kind: task
status: closed
priority: 1
version: 11
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
delegate: claude-code@spud10
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
child_order_hints:
  - is-01m8sk205sngya75azsx2nvg80
hold: null
hold_until: null
created_at: 2026-12-01T00:51:10.085Z
updated_at: 2026-12-01T20:51:16.555Z
started_at: 2026-12-01T05:06:10.572Z
closed_at: 2026-12-01T20:51:16.553Z
close_reason: "Merged in PR #1001"
resolution: null
duplicate_of: null
---
The lane runs one item at a time, records and files taking turns, and its caps count items started, not points charged. Tiers in the ask, files ahead of records within a tier, a few items at once, caps by points charged.

## Notes

Audit 2026-11-30 (quick.md, Chrome, #996 server, load 15): after LOCAL_LISTS_AT_ONCE and commits_present, the Pulls list's change lines still pend ~3.1 s on step 16 (G) and ~1.1 s on P. Rows drawn by the all-states walk (pulls?state=all&limit=8&after=...) are mostly merged pull requests whose lists the store cannot give from the base branch, so the lane reads them from GitHub one at a time. Next: tier the ask by what is on screen, and list a merged pull request from its record's comparison or merge commit in the store.

Done on #996 (2026-11-30): closed pull requests are listed from the store too, from the base.sha GitHub compares them from (f73f12f0e); one whose head and base commit the store holds is listed without the store's turn, before the fetch of the rest; a preempted preparation keeps what it made and retries up to PREPARE_PREEMPTIONS; a newer ask cancels one still waiting for the turn and keeps base-commit lists it names (918d0032f). Audit at load 80: merged rows' lists made 0.65 s after the ask, before the reader's 6.7 s job ended. Still open from this bead's title: tiering the ask by what is on screen, and caps by points charged.

Done on #996 (545b4273e): lists a new ask still names are kept (settled: a base-commit list always, a base-branch list inside FRESHNESS_WINDOW_S); an open pull request whose head the store holds is listed without the turn when the store fetched its base inside the window (store_last_fetch_at reads state.yml); a GitHub record no longer holds up the store's lists, which run LOCAL_LISTS_AT_ONCE at a time in a rolling window; the panel watches the lane every PREFETCH_WATCH_MS. Remaining hold misses in the film came from the store's startup refresh holding the turn under load.

Done on #999 (merged aa2069e82): the hidden, read-ahead Pulls tab asks the lane for its first rows' lists with `local` (store only, no records; skipped:not_local otherwise), so opening it finds their change lines drawn; lane tests that pinned the order of side-by-side lists, which turned main red on 3.14t, now assert order-free. Film at load ~7 before this: step 16 clean, steps 12/15 still pended 0.27 s and 0.94 s from asks sent only at P.

Film after #999 (load 5-11, 2026-12-01): the hidden ask made the 8 open lists at 2.75 s, so P showed change lines pending only 150 ms. Holds still fail on (1) `.mb-refreshing` 1.6 s after P: the lane's record read of the top row (989, three gh calls) breathes its title by design (readPrefetch -> refreshingTitles); decide whether a speculative record read should breathe; (2) closed rows of the all-states walk's later pages are asked for as drawn, pending 0.4-0.9 s at Enter and G; (3) the view ask at P+0.9 s re-made the 8 open lists the hidden ask made 13 s earlier (files_refresh_wanted said wanted): find why they were not current.


#1001 (merged f5cc74682, 2026-12-01): (1) the lane's speculative record reads no longer breathe a row; (2) rows landed on (tab's first, a navigation's or filter's) ask files at once, only scrolled rows wait FILES_DWELL_MS; (3) a hidden read-ahead tab reads the held stacks snapshot once (pull-stacks.js readAhead, no refresh, no poll) and re-asks on regroup. Item (3) of the earlier note was not a re-make: the hidden ask named #975-989 and stacks, read only after P, moved #930-949 into view. A stray demo server (18 h, same demo home, git fetching) was also stopped. CI on #1001 first failed test_link_card_chrome with `failed /api/plugin/github/stacks: net::ERR_ABORTED` (pause() aborted the read ahead); fixed in ab9f3bedd; 15 of 16 local runs then passed, the one failure's output was lost (filtered), so its mechanism is not known.
Film after #1001 at load 37-43 (other sessions' jobs): P and G pass their holds; Enter fails: #972/#980 change lines pend ~1-3 s while lists take 0.5-2.4 s each under load (0.15-0.3 s at normal load), and the new ask waits ~0.3 s behind P's four running stack-member lists (#930-#945). The #974 page itself showed "Loading the pull request"/"summary of changes" up to 1.5 s. gui-demo now records which elements are busy (`where`, #989 branch). Remaining ideas: a hidden tab asks for drawn stacks' members too (stackFiles is empty while hidden); a new ask could preempt running speculative lists. Refilm at normal load before more work.
