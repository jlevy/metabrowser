- **App contract:** `GET /api/cache/sources` now accepts repeatable bounded `url` query
  parameters (up to `MAX_URL_FILTERS`, rejecting excess or invalid values with HTTP
  `400`) for O(1) repository cache lookups without scanning the cache directory, the
  macOS app now posts reachability and wake hints to `POST /api/source/connectivity`,
  and Check Setup treats `network_error` doctor status as neutral informational state.

- Serving a GitHub pull-request URL on an already-cached mirror (`metab serve` /
  `metab open`) no longer blocks CLI startup waiting on a network pull-request fetch:
  cached pull requests open immediately and uncached pull requests bind on the cached
  mirror so the browser loads or reports offline status asynchronously.

- In the Cloud Status popover, **Open full logs** delegates to the native macOS Event
  Log window when hosted inside the macOS app’s WebKit bridge, while keeping the
  in-browser overlay modal unchanged in standalone browsers.
