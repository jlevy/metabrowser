- Replaced visible inline loading and refreshing status prose with shape-only progress
  indicators across overview, sidebar, and GitHub views, backed by a static AST and HTML
  gate (`docs/design-system.md#loading-states-are-shapes-not-sentences`). Bumped
  `PLUGIN_SDK_VERSION` to `"0.10"` because `window.metabrowser.renderIndexProgress` now
  accepts a typed `MetabrowserIndexProgress` descriptor instead of a raw message string.

- Harmonized merged pull-request icons with an upper-right completion checkmark,
  regular-weight merge commits in the Commits tab and PR Commits view,
  `--label-font-size` PR commit day headings with relative freshness ages, vertical-rail
  Conversation timeline events with first-line avatar alignment, and wrapping
  `.section-heading-row` heading headers so Overview tallies and action links (such as
  `RELEASES · 10 Total` and `All releases`) never collide or truncate.
