- Set `WATCHFILES_FORCE_POLLING=1` when starting `metab` to receive live updates on
  folders where native filesystem notifications stall.
  Polling periodically scans the served directory tree.
  Watcher status shows when the environment selected polling.
