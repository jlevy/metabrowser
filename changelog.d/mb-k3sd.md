- Eliminate all remaining `source_alias_lock` contention in the GitHub plugin by adding
  the consumer-agnostic Model 3 `ProviderBlobStore`
  (`src/metabrowser/cache/provider_blobs.py`) and upgrading `catalog.sqlite3` in place
  to `CATALOG_SCHEMA = 5` with `pull_ops`, `repo_ops`, and `blob_meta` tables decoupled
  from `checkpoint.revision`. All 11 small GitHub sidecar JSON families now commit
  atomically in WAL without touching `checkpoint`, all 7 Tier 2 GitHub JSON blobs store
  content-addressed under `pulls/blobs/` with write-ahead staging, CAS commits, ABA
  `utimensat` dedup protection, grace-period orphan GC, and zero-side-effect read-only
  `GET` reads, and existing v1, v3, and v4 catalogs upgrade in place while sweeping
  superseded legacy JSON files.
