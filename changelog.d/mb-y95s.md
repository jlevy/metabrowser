- Ride out a busy index instead of stopping at “Could not load files.”
  When the folder’s index answers that it changed while it was read, is being reopened,
  or is unavailable, the Files tree, folder views, and the other inventory reads wait as
  long as the server asks and try again, a bounded number of times.
  While the tree waits, the Files panel says the index is busy, or unavailable and when
  it will retry; when the retries run out, it shows the server’s own sentence.
  See
  [Inventory Retry](docs/project/architecture/arch-browser-shell.md#inventory-retry).
