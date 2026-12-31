- **App contract:** `metab doctor --json` adds a `fonts` check row reporting local
  fontset cache health (`ok` when uncached or cached; `warning` when edited YAML is
  invalid, URLs are stale, or the cache directory cannot resolve).

- **Configurable fontsets and `metab font` CLI:** Added the composable `Fontset/v1`
  SoftSchema contract (`clean`, `system`, and `noto` built-in fontsets),
  content-addressed local `.woff2` cache under `application_cache() / "fonts"`,
  deterministic CSS compiler, `metab font` (`list`, `show`, `pull`, `validate`,
  `remove`), and `metab cache clean --fonts`.
