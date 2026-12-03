---
type: is
id: is-01m8wnvyry48dyq62aa0d94sqf
title: Pull page shows "Loading the guide" for 80-290 ms because guided-review.js loads on demand when the page opens
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
created_at: 2026-12-03T00:46:30.173Z
updated_at: 2026-12-03T00:46:30.173Z
---
The README demo take (quick-macos-frame, filmed through vidtk ce7bd25 on 2026-12-02) fails verify's holds and loading checks at step 15: opening a pull request page shows the busy state "Loading the guide" for 241 ms. The page fetches guided-review.js on demand when it opens, which took 80-290 ms across takes, past the 50 ms --loading-state-delay. A pull page that shows a guide needs its script before the reader asks for it: prefetch it with the page's other assets (see the asset loading tiers in docs/project/architecture/arch-browser-shell.md), and measure before choosing the tier. Blocks the README demo (mb-44an).
