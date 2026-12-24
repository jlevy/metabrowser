- Unify GitHub refresh failure copy and background watch pausing behind a single
  `REFRESH_OUTCOME_POLICIES` table on `window.metabrowser`, covering all canonical
  `PullRefreshStamp.outcome` codes including `newer_cache`, `unknown_cache`, and
  `cache_unwritable`.
- Unify `GhServerError` refresh stamps to `github_unavailable` across Pulls, files,
  status, core, snapshot, and checkout paths, and stop Repo Pulse and Contributors from
  showing raw server `last_refresh.message` strings in reader notices.
