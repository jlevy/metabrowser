- Eliminate multi-server SQLite lock contention in the GitHub pull-request catalog and
  SoftSchema collection index by running Metabrowser-owned SQLite caches in WAL mode
  through a shared `LocalSqlitePool` (`src/metabrowser/cache/local_sqlite.py`) with
  explicit `BEGIN IMMEDIATE` write retries, FD-free per-call privacy checks
  (`PrivateDirectory.verify_entry`), and zero-side-effect read-only `GET` access.
  Existing v1 and v3 pull-request catalogs upgrade in place to `CATALOG_SCHEMA = 4`
  without refetching from GitHub.
