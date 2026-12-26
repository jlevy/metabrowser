- Added a `VersionedStore` compatibility registry covering `config.yml`,
  `recent-targets.yml`, `layout.yml`, and each source’s pull-request catalog.
  `metab doctor` now detects newer `recent-targets.yml` files and newer or unknown
  pull-request catalogs with their remedies without modifying them, and
  `metab cache list` reports per-source catalog compatibility diagnostics without
  blocking `cache clean --source <slug> --apply`.
