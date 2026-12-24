- **App contract:** Redesigned the `metab` CLI around explicit subcommands (`open`,
  `serve`, `remote`, `fetch`, `show`, `api`, `walk`, `diff`, `check`, `config`, `cache`,
  `recent`, `plugins`, `logs`, `doctor`, `docs`, and `help`) with lazy command loading,
  standardized `--json` and `--color` global options (plus `--format yaml` on `api` and
  `walk`), and an updated macOS app CLI contract (`apps/macos/metab-contract.toml`,
  version probe `metab --color never --version`). Removed legacy flat-flag modes and
  bare `metab TARGET` invocation.
