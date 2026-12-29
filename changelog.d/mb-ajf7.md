- **App contract:** The macOS app runs `metab font pull --all` (`FontWarmup`) in the
  background once a compatible runtime is adopted so curated fontsets (`kpress`,
  `public`, `hanken`, `hyperlegible`, `noto`, and `plex`) stay cached for offline use.

- **Configurable font themes in the browser shell:** Added `/api/fonts/fontsets`,
  `/api/fonts/fontsets/<id>.css`, `/api/fonts/fontsets/<id>/pull`, and same-origin
  `/api/fonts/blobs/<sha256>.woff2`, migrating the Settings `Fontset` chooser to curated
  `KPress`, `Public`, `Hanken`, `Hyperlegible`, `Noto`, `Plex`, and `System` fontsets
  (plus custom installed fontsets) with a muted three-line Sans/Serif/Mono role and
  customization summary beneath the chooser, `"<Family> (mb cache)"` `@font-face`
  naming, per-role `size_adjust` and `unicode-range` glyph overrides, optical
  height/weight calibration, per-fontset `prose_line_height`, and live reload when
  editing cached `.fontset.yml` files.
