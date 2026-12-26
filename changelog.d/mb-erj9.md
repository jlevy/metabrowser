- Activity no longer says “Showing local Git activity while GitHub activity refreshes.”
  when GitHub activity is held rather than refreshing: it says why instead, and
  `/api/updates` reports the held `github-activity` source as `held` with the hold’s
  reason, not `pending`.
