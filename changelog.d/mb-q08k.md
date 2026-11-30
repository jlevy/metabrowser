- A folder whose inventory provider failed and could not be reopened now answers HTTP
  503 with the code `inventory_unavailable` and a `Retry-After` of the seconds until the
  server next tries to reopen it, instead of `inventory_provider_failed` with a
  one-second retry, indefinitely.
  An inventory that is closed answers the same code with no `Retry-After`, and
  `metab --walk` names the code in its error.

- Every inventory error a route meets now answers a typed 503 instead of an internal
  server error: a read still running when its provider failed, a refresh whose change
  the server could not confirm, and a provider answer inconsistent with itself among
  them. A folder’s file view answers the same instead of a degraded preview.

- The event stream no longer pauses for up to 30 seconds after a change it could not
  reread. It asks the browser to reload at once, with the outcome’s code as the reason,
  and its first snapshot asks with `inventory_unavailable` for a folder left failed.
