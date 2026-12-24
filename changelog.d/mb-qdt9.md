- **Faster repository Pulse, Activity, and Contributors loading with zero loading
  flicker:** Eliminate breathing-box recreation strobes and stylesheet height jumps on
  `Pulse` (`L`), `Activity` (`Y`), `Contributors` (`C`), and Overview panels; decouple
  Overview’s `Recent Activity` feed from `git-pulse` indexing and eliminate duplicate
  `/api/updates` refreshes; defer hidden sidebar Pulls prefetching until Overview
  settles; add conditional `304 Not Modified` polling for GitHub activity and releases;
  and pre-warm sibling repository tabs and assets during idle time on Git and GitHub
  repository roots while keeping plain folders and subfolders quiet.
