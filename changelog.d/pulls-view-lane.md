- The Pulls list no longer makes the pull requests in view wait while its background
  walk of the catalog waits.
  On a cold start the rows in view are prepared as soon as the list arrives, where they
  waited up to 30 s for the walk’s next try, and asking for a view while GitHub holds
  the walk no longer makes the walk ask again sooner.
