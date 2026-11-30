- `/api/index/meta` and `/api/capabilities` report the inventory’s filesystem watcher in
  one vocabulary whatever engine serves: `watch_state` and each backend’s `state` are
  `off`, `starting`, `running`, or `failed`, and `watch_mode` and each backend’s `mode`
  are `native`, `polling`, or `none`. A root with no watcher running, as one left failed
  is, now reports mode `none` where `/api/capabilities` claimed `polling`, and a watcher
  still choosing reports `none` where `/api/index/meta` said `auto`. The engine’s own
  words for its watcher stay in `watch_reason` and the backend’s `reason`, and a live
  event stream’s `events.reason` is `inventory-done+watch-native`, which named one
  engine’s library before.
