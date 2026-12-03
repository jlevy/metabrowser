---
type: is
id: is-01m8wnvzcgd42b8nh46jwnenz3
title: A Pulls row's change line stays pending for about 1.1 s when the row's changed-files list is not cached
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
created_at: 2026-12-03T00:46:30.799Z
updated_at: 2026-12-03T00:46:30.799Z
---
The README demo take (quick-macos-frame, filmed through vidtk ce7bd25 on 2026-12-02) fails verify's holds and loading checks at step 15: the Pulls row for #977 showed its change line pending for 1.1 s, because the take's kept cache did not hold that pull request's changed-files list. Either the visible-first prefetch (plan-2026-11-30-prefetch-visible-first.md) should read each visible row's changed files before the row is shown, or the demo setup run should leave them in the kept cache; find which read was missing and why. Blocks the README demo (mb-44an).
