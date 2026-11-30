- `/api/index/meta`, `/api/capabilities`, and the event stream’s `capability.update`
  report the inventory’s filesystem watcher in one vocabulary whatever engine serves:
  its state is `off`, `starting`, `running`, or `failed`, and its mode `native`,
  `polling`, or `none`. A root with no watcher running now reports mode `none`, where
  `/api/capabilities` claimed `polling` and `/api/index/meta` said `off` or named the
  mode the watcher last ran with, and a watcher still choosing reports `none` where
  `/api/index/meta` said `auto`. The engine’s own words for its watcher stay in
  `watch_reason` and the backend’s `reason`.

- `/api/capabilities` reports `events.stream` as `off`, with a reason, whenever the
  watcher is off or has failed, where it said `polling` though nothing polled, as after
  a discovery budget stopped the watcher.
  A live stream’s reason is `inventory-done+watch-native`, which named the Python
  watcher’s library before.
