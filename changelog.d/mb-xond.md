- **Offline mode and connectivity recovery:** Added `--offline` (and the
  `METABROWSER_OFFLINE` environment variable) to `metab serve`, `metab open`,
  `metab show`, `metab api`, `metab doctor`, and `metab check` for guaranteed zero
  outbound network access against local folders and cached mirrors (while rejecting
  `metab fetch --offline` and `metab remote --offline`). Added
  `POST /api/source/connectivity` to report browser/native online, offline, constrained,
  or manual-offline hints, backed by an app-scoped connectivity coordinator with bounded
  pre-connect reachability probes, sleep/wake recovery, shared cross-surface rate-limit
  holds, SSE heartbeat watchdogs, and automatic browser projection recovery.
