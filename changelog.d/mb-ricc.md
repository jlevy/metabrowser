- **App contract:** `metab doctor --json` may emit `checks[].state = "info"` for calm
  optional-tool notices such as a missing `fdu` binary, and the macOS app resolves `fdu`
  into `ToolPaths` (searching login `PATH`, Homebrew, `~/.cargo/bin`, and
  `~/.local/bin`) so Finder-launched servers discover it automatically.

- **Built-in Code Analysis plugin self-disable wiring:** Added the built-in
  `code-analysis` plugin manifest, `fdu >= 0.8.0` availability check, capability probe,
  `/api/plugin/code-analysis/status` route, and `metab doctor` check.
  When `fdu` is absent or older than `0.8.0`, the plugin disables itself cleanly without
  raising a discovery error.
