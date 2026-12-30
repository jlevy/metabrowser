- **Background font cache warmup:** Once a compatible `metab` runtime is adopted, the
  macOS app invokes `metab font pull --all` asynchronously in the background so curated
  font themes (`KPress`, `Public`, `Hanken`, `Hyperlegible`, `Noto`, and `Plex`) are
  cached locally for offline rendering, and Help > Check Setup… surfaces the new `fonts`
  doctor check.
