- The root header’s repository standing and the Pulse panel no longer show a loading
  placeholder forever while GitHub holds background updates (a rate limit, the
  background budget floor, the hourly ceiling, or a wait after a failure).
  The header shows nothing, and the panel says why, with when the next attempt is due
  and Retry; once that time passes, the page asks again by itself.
  The repository metadata, activity, releases, and contributors routes name the hold
  their page’s own background update would meet in a new `hold` field, which replaces
  the releases route’s `rate_limit_reset_at`
  ([Refresh Holds](docs/project/architecture/arch-plugin-github.md#refresh-holds)).
