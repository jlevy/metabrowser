- Hardened automatic live-update ordering and lifecycles across Git history, GitHub PR
  and stack views, PR changed-files trees, and Live Data Tables: multi-page stale Git
  history replays now keep a single finite retry budget and saved place, stack mounts
  use unique mount claims (`createMountClaim`) and preserve Guided Review step, diff
  scroll position, and focus across auto-follow, stack backtracks probe retention with
  route-scoped conditional validators before replacing the active comparison, PR and
  stack comparisons share one `transitionLiveComparison` state machine that clears
  obsolete pins and offers on upstream reversion, delayed PR file-tree refresh
  acknowledgments cannot overwrite newer reads, and pausing a Live Data Table cancels
  queued and in-flight live updates until resumed
  ([Automatic Live Updates](docs/design-system.md#automatic-live-updates)).
