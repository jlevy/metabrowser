- Each version of Metabrowser now keeps a repository’s GitHub data (the pull-request
  list and records, changed files, statuses, repository metadata, contributors,
  activity, and releases) in a provider store of its own,
  `sources/<slug>/provider/<format-id>/`, where every version used to share the source’s
  `pulls/` directory. The format id names every shape the build saves, so versions that
  save different shapes never open the same files: a build no longer answers
  `newer_cache` because a newer build used the same cache, two builds no longer replace
  each other’s catalogs, and **Reset saved data** and `cache-clear` clear only what the
  running version saved.
  What earlier versions saved in `pulls/` is left exactly as it is (`mb-9oao`).

- A version that opens a repository for the first time begins with what the version
  before it saved: the first read copies that version’s pull-request list, statuses,
  repository metadata, contributors, activity, and releases into its own store, with no
  request to GitHub, so they are shown at once and offline, at the age they were
  fetched, and the next refresh asks GitHub only for what changed since.
  The pull requests opened most recently come with their records, changed files, and
  timelines; in a repository where some hundreds were opened, the older ones are fetched
  again when they are next opened, and are not available offline until then.
  The earlier version’s files are only read.
  A list saved before the last **Reset saved data** is not brought back, by this version
  or a later one. A **Reset saved data** in one version does not clear what another
  version has already copied into its own store: each version clears its own.
  While the copy cannot be made, in a cache directory that cannot be written or on a
  disk with no room, the earlier version’s list of pull requests is shown from where
  that version keeps it, but not the pull-request pages it saved: a pull request’s own
  page and its changed files read as not cached until the copy can be made, where the
  earlier version went on showing them.
  A refresh of the list in that time ends `cache_unwritable` without asking GitHub for
  the list. Until old stores are collected, each version that opened a repository keeps
  its own copy of that repository’s GitHub data.

- A pull-request catalog that is well formed but is not the shape its version names is
  no longer replaced with an empty one: it is kept, the refresh ends `unknown_cache`,
  and **Reset saved data** clears it.
  Only a file SQLite cannot read as a database is replaced and fetched again.

- `metab doctor` and `metab cache list` check the pull-request catalog of the running
  version’s own store, as it stands, and no longer report one another version keeps.
  The remedy `metab doctor` gives for a catalog it cannot read is **Reset saved data**
  or the `cache-clear` command, which clear that store alone, in place of
  `metab cache clean --source`, which removes the whole source.
