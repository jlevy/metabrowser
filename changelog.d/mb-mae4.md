- **Reusable fontset CSS, export, storage, and change-event contract (`mb-mae4`):**
  Exposed `compile_fontset_base_css()` for host-neutral `@font-face` and design-token
  compilation (supporting both HTTP blob URLs and inline `data:font/woff2;base64,...`
  data URIs), added `--font-serif` alongside `--font-sans` and `--font-mono`, dispatched
  `metabrowser:fontset-change` (`{ detail: { id, epoch } }`) on `window` once a switched
  or freshly pulled fontset stylesheet settles, added `metab font export` (`json` /
  `yaml`) for deterministic built-in fontset export, and introduced the pluggable
  `FontCacheStorage` protocol with `StdlibFontCacheStorage` so downstream tools can
  share or customize the local `.woff2` cache without coupling to `metabrowser.home`.
