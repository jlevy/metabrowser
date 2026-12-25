- **App contract:** `POST /api/source/link` now includes `"outcome"` on its responses
  and returns HTTP `502` with `code: "selection_fetch_failed"` when the refresh a
  pending link waited for could not reach the origin, instead of misreporting offline
  failures as `404`. Mirror link resolution also compares against the canonical origin
  URL for `file://` mirrors under the home directory, cross-process refresh followers
  enter the failure hold after another process’s failed refresh, and missing-commit
  lookups report companion pull-request fetch failures honestly.
