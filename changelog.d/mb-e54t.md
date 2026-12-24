- Added the unified `/api/updates` and `/api/updates/item` activity composer and the
  **Activity** (`Y`) chronological news feed on Git repository roots, with kind filter
  chips, honest source coverage, inline clumped-update disclosure, contributor filtering
  (`View all in Activity`), and keyset `Load more` pagination
  ([Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).

- Added cached GitHub repository activity, event, and offline KPress-sanitized release
  notes routes (`GET/POST /api/plugin/github/activity{-refresh}`,
  `GET /api/plugin/github/release-markdown`) alongside incoming and outgoing GitHub
  `/pulse`, `/activity`, and `/graphs/contributors` counterpart routing.
