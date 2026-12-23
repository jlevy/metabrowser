- **Breaking (`PLUGIN_SDK_VERSION` `0.9`):** Tighten `OperationalStatus`,
  `OperationalAction` (`kind: "activate" | "link"`), `OperationalDetails`,
  `MetabrowserEventDetailsQuery`, `MetabrowserEventDetails`, and GitHub refresh-failure
  models to remove optional fields, and build expandable event-log `Details` directly
  into `window.metabrowser.mountOperationalStatus`.
- Render operational status (including `Details` and `Retry`) and content advisories on
  the `/pulls` wide-row page, add `Details` and shared cache-compatibility copy on
  `/stack/<n>`, add ARIA `role` on pull-files notices, track `scan.outcome` in
  `row-readiness.js`, and surface shared outcome copy for `status_unavailable` on pull
  request checks.
