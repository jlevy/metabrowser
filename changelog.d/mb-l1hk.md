- Added reusable `.btn-primary`, `.field-input`, `.field-textarea`, `.panel-card`
  (`.panel-card-head`, `.panel-card-body`), `.toolbar-divider`, and
  `body.standalone-page` primitives to `static/styles.css` and documented them under
  [Control Families](docs/design-system.md#control-families).
- Fixed missing `metabrowser-diff-host` styling on pull-request single-commit diff views
  (`/pull/<n>/commits/<sha>`) and ensured `mountDiffView` applies the scope class on any
  mounted diff container.
- Fixed WebKit/`WKWebView` resetting the Commits sidebar scroll offset to the top when
  virtualized history rows remount during scrolling.
