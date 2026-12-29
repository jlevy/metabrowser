- **App contract:** The macOS app runs `metab font pull --all` (`FontWarmup`) in the
  background once a compatible runtime is adopted so curated fontsets (`kpress`,
  `hyperlegible`, `noto`, `public`, and `hanken`) stay cached for offline use.

- **Configurable font themes in the browser shell:** Added `/api/fonts/fontsets`,
  `/api/fonts/fontsets/<id>.css`, `/api/fonts/fontsets/<id>/pull`, and same-origin
  `/api/fonts/blobs/<sha256>.woff2`, migrating the Settings `Fontset` chooser to curated
  `KPress`, `Hyperlegible`, `Noto`, `Public`, `Hanken`, and `System` fontsets (plus
  custom installed fontsets), `"<Family> (mb cache)"` `@font-face` naming, role
  `unicode-range` glyph overrides, and live reload when editing cached `.fontset.yml`
  files.
