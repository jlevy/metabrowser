- Upgraded repository cache checks (`RepositoryCache`) to batch O(1)
  `GET /api/cache/sources?url=...` queries with a loopback HTTP fast path against
  running local-folder servers.

- Added `ShellCore` connectivity bridge types (`NetworkSnapshot`,
  `ConnectivityStateMachine`, `ConnectivityClient`) and
  `GitHubFailure.Kind.rechecksOnReconnect` for OS network-change and sleep/wake
  recovery.

- Check Setup now maps offline and `network_error` doctor findings to a neutral `info`
  state (`info.circle`, secondary label color) excluded from setup attention warnings.

- Decoupled uncached cold clones from already-cached mirrors via a separate
  `LaunchLane.cloningRepositories` port walk and launch gate, persisted ready cached
  mirror windows in `session.json` with a batch cache check on launch so evicted caches
  never trigger unasked clones, added `SystemReachability` (`NWPathMonitor` and wake
  recovery broadcasting `POST /api/source/connectivity` and auto-retrying reconnectable
  failures), added a native offline error overlay with Reload to `WebPane`, and bridged
  the Cloud Status popover’s **Open full logs** button to the native Event Log window.
