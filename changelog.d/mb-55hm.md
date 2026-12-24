- Added a `VersionedStore` compatibility registry covering `config.yml`,
  `recent-targets.yml`, `layout.yml`, and `sources/*/pulls/catalog.sqlite3`.
  `metab doctor` now detects newer `recent-targets.yml` files and newer or unknown
  pull-request catalogs with upgrade and cleanup remedies without modifying them, and
  `metab cache list` reports per-source catalog compatibility diagnostics without
  blocking `cache clean --source <slug> --apply`.
