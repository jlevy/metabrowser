- Upgraded the SoftSchema plugin’s SQLite collection cache to normalized v4 tables
  (`meta`, `files`, `schemas`, `records`, `problems`) with full `LOCAL_SQLITE_POOL`
  operational parity ([SQLite Architecture](docs/project/architecture/arch-sqlite.md)):
  `PRAGMA user_version`, 100-byte header, and exact `sqlite_schema` admission with zero
  triggers, atomic corruption recovery via `replace_database` under `DirLock`,
  `passive_checkpoint` and bounded `VACUUM` hygiene, incremental per-file stat and
  schema-digest diffing, and bounded per-cell payloads that keep large Markdown record
  bodies authoritative on disk (`mb-jv7n`, `mb-2xxh`).

- Added cold-scan phase and record progress reporting (`phase`, `records_processed`, and
  `files_total`) to `/api/plugin/softschema/collection` across both local and pinned Git
  scans and wired the browser status display to report path discovery and record
  indexing counts without visible loading prose (`mb-odgs`, `mb-v9bm`).

- Added bounded decoded-row retention (`MAX_RETAINED_ROWS`), saved cursor-anchor upward
  reloading (`MAX_CURSOR_ANCHORS`), and physical scroll-segment rebasing
  (`SEGMENT_REBASE_PX`) to the shared browser table view (`table-model.js` and
  `table-view.js`) so large windowed tables keep browser heap and `tbody` scroll height
  bounded across arbitrary scroll depths (`mb-lfhy`, `mb-gvew`).
