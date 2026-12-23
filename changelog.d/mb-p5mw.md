- **App contract:** the macOS app now reads `code`, `found`, `supported`, and `error`
  from `cache-sources` (`metab api '/api/cache/sources?...' --root <folder> --json`)
  so HTTP 409 `future_format` responses report the newer cache format and advise
  upgrading `metab` via `Help > Check Setup…` instead of prompting to clone.
