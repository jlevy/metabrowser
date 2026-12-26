- Fixed **Reset saved data** damaging a repository’s saved GitHub data while a second
  Metabrowser was using the same cache.
  While a reset waited to close the server’s connections to the saved data, pages that
  read it meanwhile opened and closed its files beside those connections, which dropped
  the file locks SQLite relies on, and a reset that could not finish could leave the
  data without its write-ahead log.
  Saved rows could then go missing without a word, or the data be damaged so that no
  refresh could write it until it was reset again.
  Only data fetched from GitHub is kept there, and it is fetched again.
  A server now lets nothing else open the saved data’s files until its connections to
  them are closed, and a reset removes the database before anything else.
  Saved data that could not be read is replaced the same way, so another Metabrowser
  that opens it just then no longer damages the empty data that takes its place.
  If another program makes a file in its place just then, the refresh says so and names
  the command that clears the cache.

- **Reset saved data** no longer waits without end for a page of the same server that is
  still reading the saved data.
  It gives up in time to say that the data could not be reset, removes nothing, and can
  be pressed again; `POST /api/plugin/github/cache-clear` answers `409 cache_busy`. A
  refresh that waited for the same reason says to retry in a moment, and does not name
  the command that clears the cache.
  A reset that another Metabrowser keeps from the saved data’s lock all that time
  answers `409 cache_busy` too, where it answered `409 cache_unwritable`.
