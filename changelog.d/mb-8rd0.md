- **Repository Pulse shared visual polish, paginated GitHub releases, unified
  identities, and per-commit stacked bars:** Aligned `Overview`, `Pulse`, `Activity`,
  and `Contributors` onto shared borderless `.section-heading` titles, calm hairline KPI
  boxes, explicit timeframe/unit timeline captions with responsive X-axis ticks
  (`pulse-timeline-chart.js`), host merged-purple tokens (`--status-merged` and
  `--chart-series-merge`), and design-system hover rules
  (`--viz-data-mark-hover-filter`, never scaling vertical bars); added cached paginated
  GitHub **Releases** routes (`GET/POST /api/plugin/github/releases{-refresh}`) backing
  Pulse’s GitHub-only **Releases** band alongside the two-column **Branches and Tags**
  band; added `contributor_aliases` in `config.yml` with opaque in-memory hashing and
  unified GitHub contributor identity normalization across `Overview`, `Pulse`,
  `Activity`, `Contributors`, `/api/updates`, and `Commits`; and added measurement-gated
  per-commit stacked green addition, red deletion, and purple merge bars
  (`GET /api/git/pulse/commits`, `PULSE_COMMIT_BARS_MAX_COMMITS`) with hierarchical
  pull-request and stack grouping brackets (`commit_groups` on
  `GET /api/plugin/github/activity`) that degrade cleanly to bucketed cadence bars over
  cap or on shallow histories.
