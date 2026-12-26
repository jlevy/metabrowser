- Add a header **Cloud Status** control (`#nav-network-btn`, beside **Refresh**) with a
  WCAG-verified connectivity indicator (online, degraded, offline, and server
  disconnected), a live MenuMeters-style network activity meter fed by memory-only
  ETag-validated `GET /api/health` and `ActivityMeter`, and a scrollable popover
  (`#network-status-panel`) offering **Check now**, **Work offline**, subsystem health
  summaries, GitHub API telemetry, and an embedded live JSONL event-log minibrowser over
  `GET /api/event-log/view/{timeline,slowest,kinds,errors}` with a published
  `event-log-record-v1.schema.yaml` schema and **Open full logs** overlay
  ([Operational Status](docs/design-system.md#operational-status),
  [Real-Time Debugging](docs/dev-realtime-debugging.md#browsing-the-log)).

- Unify inline error presentation around a two-tier grammar (`mb.renderInlineNotice` and
  `mb.objects.registerHealthProvider`): retire fragmented inline **Details** and
  late-wait injections in favor of the Cloud Status popover, suppress noisy inline
  GitHub degradation banners over healthy local Git and cached views in Overview, Pulse,
  Activity, Contributors, Pulls, and pull request pages, and preserve honest inline
  recovery notices when views have no saved content or saved GitHub data requires
  **Reset saved data**
  ([Reader Messages](docs/design-system-messages.md#where-the-detail-goes)).
