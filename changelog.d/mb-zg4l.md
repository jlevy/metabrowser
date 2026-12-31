- Hardened the standalone Table platform across `delimited`, `structured`, `sqlite`,
  `fsqlite`, and the shared table view: added `.psv` (pipe-delimited) support,
  multi-type quick search (`text`, numbers, dates, booleans), exact `LIMIT + 1` SQLite
  pagination, live-refresh resilience, stat-only fSQLite generation checks, bounded
  `structured` parse memory with root-switch cache invalidation, composable multi-filter
  predicates per field, rich URL/list cells, copy/export (TSV/CSV/JSON), Prev/Next
  inspector navigation, and demand-driven auto-continuing bounded search.
