---
type: is
id: is-01m8wnvzcgd42b8nh46jwnenz3
title: A Pulls row's change line stays pending for about 1.1 s when the row's changed-files list is not cached
kind: bug
status: open
priority: 1
version: 2
labels: []
dependencies: []
created_at: 2026-12-03T00:46:30.799Z
updated_at: 2026-12-03T01:33:57.774Z
---
The README demo take (quick-macos-frame, filmed through vidtk ce7bd25 on 2026-12-02) fails verify's holds and loading checks at step 15: the Pulls row for #977 showed its change line pending for 1.1 s, because the take's kept cache did not hold that pull request's changed-files list. Either the visible-first prefetch (plan-2026-11-30-prefetch-visible-first.md) should read each visible row's changed files before the row is shown, or the demo setup run should leave them in the kept cache; find which read was missing and why. Blocks the README demo (mb-44an).

## Notes

Diagnosis 2026-12-02 (from the #1016 session): not a regression in vidtk's port, and not an app change since 2026-12-01. The busy state dates from 425851a5c (2026-11-16).

- gui-demo (#989's take.mjs, run today on its own setup's kept cache) shows the same thing: #977's change line was pending about 1.5 s at Enter on #974 in 2 of its 4 Chrome takes. vidtk, on a copy of that same kept cache, showed it (about 1.6 s) in 2 of 4.
- It is a race. Polling GET /api/plugin/github/pulls-prefetch every 150 ms during the takes showed the same sequence in both tools. Quick Search's pick (the 2026-12-01 read-ahead, 7acc496da and bec7692c7) queues files lists for #974's neighbours (977, 971, 962) 0.35 to 0.5 s into the `type 974` step. Enter follows 0.42 to 0.63 s later in both tools. The lane takes 0.49 to 0.94 s to list #977 from the store, so whichever finishes first decides the take.
- The missing read is in setup. Neither setup leaves 977, 962, 971, 975, 976, 981 or 520 listed in the kept cache, neither gui-demo's (which waits for the page to settle after each step) nor vidtk's. In a polled vidtk Chrome setup, the pick queued f977 at t=30.00 s. 160 ms later, the running item r1029 was preempted by the cold read of #974. The lane then dropped its whole queue, recording no outcome for f977; it stops on preemption, as fce6602f5 (2026-11-11) made it. None of the page's later asks named 977 again.
- gui-demo's settle after each step does not help. Once the item is dropped, the row shows no pending state, so the settle is satisfied.
- Fix candidates: have the Pulls page ask again for rows a dropped queue left unlisted, or have the lane keep queued items across a preemption. A demo-side mitigation would be a second unfilmed setup pass against the warm store. It is untested.
