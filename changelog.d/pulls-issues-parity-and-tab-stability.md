- Unified `/pulls` and `/issues` list-page chrome through
  `builtin_plugins/github/github-list-chrome.js` (`createListPageShell`,
  `renderListPageEmpty`, `renderListHeaderLine`, `renderListNavTotalLine`, and a two-row
  `mountListToolbar`) so both pages share identical `.mb-object-empty` alignment
  (respecting `--reading-inset`), omit redundant unfiltered totals from
  `.view-header-line` in favor of the canonical `Open / Closed / All` tab counts while
  keeping bold filtered matching counts, and maintain a fixed toolbar height across
  filter states and facet arrival
  ([Cross-Tab Visual Stability and Shared List Pages](docs/design-system.md#cross-tab-visual-stability-and-shared-list-pages)).

- Eliminated blank frames, redundant `/issues` refetches, transient `"Refreshing…"`
  flashes, and header/toolbar layout shifts when switching between Pulls, Issues, Files,
  and Commits by staging list-page mounts in `.preview-file-stage` until `ready`,
  retaining outgoing list DOM via `cancelPending()`, sharing the live Issues sidebar
  controller with `/issues`, and gating transient refresh copy with
  `.mb-delayed-loading`.
