- Speed up GitHub pull-request Quick Search, ref-chooser branch lookups, and repeated
  catalog reads while reclaiming backfill disk bloat by upgrading `catalog.sqlite3` in
  place to `CATALOG_SCHEMA = 6` (`pull_catalog.py`): extracted scalar columns (`title`,
  `author`, `head_repository`, `head_ref`, `draft`, `merged_at`), secondary indexes
  (`pulls_head_repo_number`, `pulls_author_number`), and an external-content `pulls_fts`
  FTS5 index replace `json_extract` and Python UDF scans in `catalog_heads` and
  `catalog_search` (with escaped FTS5 token-prefix matching and a bounded scalar
  `pulls.title` fallback for mid-word or Unicode casefold substrings); a bounded
  process-local `(epoch, revision)` warm RAM overlay serves repeated `catalog_window`,
  `catalog_heads`, and `catalog_search` `GET` reads with zero filesystem side effects;
  and a one-shot post-backfill `VACUUM` with `TRUNCATE` checkpoint runs under the
  source’s maintenance `DirLock` once bulk backfill completes above
  `POST_BACKFILL_VACUUM_MIN_ROWS`, reclaiming ~41% of descending-insert B-tree bloat.
