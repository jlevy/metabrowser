- GitHub notices that say when the next attempt is due give the time as your clock reads
  it, a time of day when it is today and a short date and time otherwise.
  The Pulse panel, Pulse, Activity, and Contributors printed an ISO timestamp, and the
  Pulls list and a pull request’s changed files the full date and time.
  For plugins, `metabrowser.rateLimitText` now takes the envelope’s ISO stamp and
  formats it itself, and the new `metabrowser.refreshHoldText` says what an envelope’s
  `hold` means, with the same time
  ([Refresh Holds](docs/project/architecture/arch-plugin-github.md#refresh-holds)).
