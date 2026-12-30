- Added a unified top-down tiered warm-up coordinator (`warmup-scheduler.js`, strict
  `T1 -> T2 -> T3` idle draining with `T4` pointer/keyboard preemption), server and
  client `/api/counterpart` LRU caches, wave-batched parallel script and KPress asset
  loading, clean `Home` zero-refetch resume, exact T2 cache-key alignment across Folder
  (`Treemap`, `Pulse`, `Activity`, `Contributors`) and Structured (`/parsed`) views, and
  tiered GitHub Pulls, Stacks, and Issues warm-up with background core-walk throttling.
