---
type: is
id: is-01m8wnvyry48dyq62aa0d94sqf
title: Pull page shows "Loading the guide" for 80-290 ms because guided-review.js loads on demand when the page opens
kind: bug
status: open
priority: 1
version: 2
labels: []
dependencies: []
created_at: 2026-12-03T00:46:30.173Z
updated_at: 2026-12-03T01:33:58.166Z
---
The README demo take (quick-macos-frame, filmed through vidtk ce7bd25 on 2026-12-02) fails verify's holds and loading checks at step 15: opening a pull request page shows the busy state "Loading the guide" for 241 ms. The page fetches guided-review.js on demand when it opens, which took 80-290 ms across takes, past the 50 ms --loading-state-delay. A pull page that shows a guide needs its script before the reader asks for it: prefetch it with the page's other assets (see the asset loading tiers in docs/project/architecture/arch-browser-shell.md), and measure before choosing the tier. Blocks the README demo (mb-44an).

## Notes

Diagnosis 2026-12-02 (from the #1016 session): not a regression in vidtk's port, and not an app change since 2026-12-01.

- The import on demand dates from f62315035 (2026-11-18). The module was renamed guided-review.js in acfcaa17d.
- Quick Search's pick warms the guide's first step, but not the module. The first step is warmed by warmGuide (d4fa4c943, 2026-11-30) and the pick's warm (00efee884, 2026-12-01). The module is imported only when a guide is painted, or by a pull page's guideAhead when it is idle on another tab. So the first guide a take shows pays for the import.
- Which step pays depends on the live corpus at P:
  - vidtk macOS take 3: P landed on stack #1026's overview, which shows no pull guide, so #974 paid 241 ms.
  - Chrome takes on a later cache: P landed on #1025, whose description has a guide, so P paid 133 to 283 ms.
- gui-demo (#989's take.mjs, run today) showed "Loading the guide" for 133 to 283 ms at step 12 in all 4 of its Chrome takes.
- A one-frame flash (33 to 40 ms) at #974, after the module had loaded at P, appeared in 2 of 4 vidtk Chrome takes and 0 of 4 gui-demo takes. The busy-state test (checkVisibility with opacity and visibility, then clipping) is the same code in both tools, and 4 takes each are too few to attribute the flash.
