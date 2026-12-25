- GitHub notices that say when the next attempt is due give the time as your clock reads
  it, a time of day when it is today and a short date and time otherwise.
  The Pulse panel, Pulse, Activity, and Contributors printed an ISO timestamp, and the
  Pulls list and a pull request’s changed files the full date and time.
  For plugins, `metabrowser.rateLimitText` and `metabrowser.refreshHoldText` now take
  the envelope’s ISO stamp and format it themselves
  ([Refresh Holds](docs/project/architecture/arch-plugin-github.md#refresh-holds)).
