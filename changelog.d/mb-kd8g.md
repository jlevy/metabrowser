- A folder whose inventory provider keeps failing no longer reopens without end.
  Reopening counts against one budget until a reopened provider has served for a while,
  and past it the folder is left failed: `/api/index/progress`, `/api/index/meta`, and
  `/api/capabilities` report the failed index with its `provider_failure` issue instead
  of answering an error, and the server tries to reopen the folder on its own every few
  minutes, so a cause that clears heals without a restart.

- Requests no longer wait while the server reopens a folder after a provider failure.
  They answer at once with the retryable inventory error, index progress reports the
  folder as scanning, and a reopen that hangs no longer holds the server, or its
  shutdown, with it.

- The index progress, metadata, and capability answers carry the index’s typed `issues`,
  and `/api/capabilities` reports the index `status`.
