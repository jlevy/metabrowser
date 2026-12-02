- A tree or catalog the inventory could not read at one version, because the files kept
  changing through every bounded attempt, now answers HTTP 503 with a `Retry-After`
  header and the body `{"error", "code": "inventory_version_moved", "retry_after_s"}`,
  instead of an internal server error.
  Any other inventory error a route meets, such as a request still running when the
  server shuts the inventory down, answers 503 with the code `inventory_unavailable` and
  no retry hint; a folder’s file view answers the same instead of a degraded preview.
  `metab --walk` stops with an error naming the code, `metab --show` of a folder stops
  with the code and its sentence instead of calling the folder a selection the browser
  cannot open, and `metab --api` prints the 503 body and exits non-zero.

- The event stream no longer fails when its first snapshot cannot be read, and no longer
  pauses for up to 30 seconds after a change it could not read again.
  Either way it asks the browser to resynchronize, with the outcome’s code as the
  reason, and the browser reconnects after its own backoff.
