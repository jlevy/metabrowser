- **App contract:** `metab --doctor --json` adds `policy` and `scope` / `not recorded`
  detail rows to the `event_log` check so callers can distinguish environment policy
  from live server recording without claiming a running server is active.
- Report truthful event-log writer health (`event_log.HealthSnapshot`) in
  `/api/event-log`, `/api/event-log/failures`, and `METABROWSER_SETTINGS.EVENT_REPORTS`,
  separating process role, effective policy and source, live writer state (`recording`,
  `paused`, `unavailable`, `not_started`), current segment, and interruption errors.
  Have Details fetch live health on open instead of freezing at bootstrap settings, and
  update `metab --doctor` to report environment policy and saved storage without
  claiming a live server is recording.
