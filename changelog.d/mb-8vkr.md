- Replace the non-functional Retry action on `newer_cache` and `unknown_cache` GitHub
  refresh failures with a **Reset saved data** action across the Pulls panel, `/pulls`
  page, and pull-request page, calling `POST /api/plugin/github/cache-clear` for the
  current repository and starting a fresh fetch on success.
