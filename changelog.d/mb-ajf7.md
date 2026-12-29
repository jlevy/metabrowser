- **App contract:** The macOS app runs `metab font pull --all` (`FontWarmup`) in the
  background once a compatible runtime is adopted so curated fontsets (`clean` and
  `noto`) stay cached for offline use.

- **Configurable font themes in the browser shell:** Added `/api/fonts/fontsets`,
  `/api/fonts/fontsets/<id>.css`, `/api/fonts/fontsets/<id>/pull`, and same-origin
  `/api/fonts/blobs/<sha256>.woff2`, migrating the Settings menu font selector to
  curated `Clean`, `System`, and `Noto` fontsets (plus custom installed fontsets) with
  live reload when editing cached `.fontset.yml` files.
