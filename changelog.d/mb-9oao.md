- Each version of Metabrowser now keeps a repository’s GitHub data (the pull-request
  list and records, changed files, statuses, repository metadata, contributors,
  activity, and releases) in a provider store of its own,
  `sources/<slug>/provider/<format-id>/`, where every version used to share the source’s
  `pulls/` directory. The format id names every shape the build saves, so versions that
  save different shapes never open the same files: a build no longer answers
  `newer_cache` because a newer build used the same cache, two builds no longer replace
  each other’s catalogs, and **Reset saved data** and `cache-clear` clear only what the
  running version saved.
  What earlier versions saved in `pulls/` is left exactly as it is.
  The cost is one fetch: the first time a version opens a repository it has nothing
  saved for it, so its GitHub data is fetched again, and until that refresh succeeds,
  for example offline, the pull requests an earlier version had saved are not shown
  (`mb-9oao`).

- A pull-request catalog that is well formed but is not the shape its version names is
  no longer replaced with an empty one: it is kept, the refresh ends `unknown_cache`,
  and **Reset saved data** clears it.
  Only a file SQLite cannot read as a database is replaced and fetched again.

- `metab doctor` and `metab cache list` check the pull-request catalog of the running
  version’s own store and no longer report one another version keeps.
  The remedy `metab doctor` gives for a catalog it cannot read is **Reset saved data**
  or the `cache-clear` command, which clear that store alone, in place of
  `metab cache clean --source`, which removes the whole source.
