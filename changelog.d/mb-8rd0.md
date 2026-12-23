- **Repository Pulse visual polish, unified identities, and per-commit stacked bars:**
  Aligned `Overview`, `Activity`, and `Contributors` onto shared borderless
  `.section-heading` titles, calm hairline KPI boxes, explicit timeframe/unit timeline
  captions with responsive X-axis ticks (`pulse-timeline-chart.js`), host merged-purple
  tokens (`--status-merged` / `--chart-series-merge`), and design-system hover rules
  (`--viz-data-mark-hover-filter`, never scaling vertical bars); separated GitHub
  **Releases** into a standalone paginated collapsible section
  (`GET/POST /api/plugin/github/releases{-refresh}`) and redesigned **Branches and
  Tags** into a two-column section using inline `mb.refChip` menus; added
  `contributor_aliases` in `config.yml` with opaque in-memory hashing and unified GitHub
  contributor identity normalization across `Overview`, `Activity`, `Contributors`,
  `/api/updates`, and `Commits`; and added measurement-gated per-commit stacked green
  addition, red deletion, and purple merge bars (`GET /api/git/pulse/commits`,
  `PULSE_COMMIT_BARS_MAX_COMMITS`) with hierarchical `#N` pull-request and `Stack #S`
  grouping brackets (`commit_groups` on `GET /api/plugin/github/activity`) that degrade
  to bucketed cadence bars over cap or on shallow histories.
