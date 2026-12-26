- Added GitHub Issues catalog browsing for GitHub repositories and checkouts: a new
  `Issues` (`I`) navigation tab beside `Pulls`, the `/issues` wide-row collection page,
  offline WAL-cached SQLite storage (`CATALOG_SCHEMA = 9` with `issues`, `issues_fts`,
  and bounded newest-first closed-issue backfill), unified Quick Search (`#`) lookup
  across pull requests and issues, in-app `/issues` KPI links on Overview and Pulse,
  SQLite-backed `issue_velocity`, and an `issues` source in `GET /api/updates`.

- Upgraded `/pulls` and `/issues` with shared faceted filtering (`Author`, `Labels`,
  `Assignees`, `Milestones`, `Type` or `Reviews`, and `Sort`), debounced search,
  Comfortable and Compact density toggle, URL query synchronization, bold titles and
  `#N` identifiers, `+N` label overflow, stacked assignee avatars, milestone pills,
  comment counts, and review-decision badges; reassigned SQLite’s `Info` view shortcut
  key from `i` to `d` to reserve `I` globally for `Issues`.
