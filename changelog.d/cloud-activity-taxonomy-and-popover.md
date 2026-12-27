- Unified Cloud Status activity bars, legend swatches, live popover filters, and
  event-log row badges around one provider-agnostic traffic taxonomy (`classify_traffic`
  in `event_log.py`) separating traffic category (`API`, `Git Sync`, `Local`, and
  `Link`) from outcome (`Errors`). MenuMeters bars stack Local (teal), Git Sync (blue),
  API (purple), and Errors (red) as additive fixed-height `2px` request bricks separated
  by `1px` surface gaps (`ACTIVITY_METER_CONFIG.barSliceMode = "fixed"`, with exact
  integer `--meter-bar-width` columns across all 24 popover bars); saturated bursts keep
  every brick subdivided across all present categories with a top overflow hairline
  (`data-overflow="true"`) rather than collapsing into solid slabs, and
  `/api/event-log/view/*` and `/api/plugin/event-log/*` emit semantic `traffic` and
  `provider` fields with multi-category `traffic=` filtering.

- Streamlined and layout-stabilized the compact Cloud Status popover across all five
  tabs (`Timeline`, `Errors`, `By kind`, `Latency`, and `GitHub API`): replaced raw
  engineering filters with one row of color-coded multi-select category chips (`API`,
  `Git Sync`, `Local`, defaulting to `API` + `Git Sync`), added semantic traffic row
  badges without noisy `"ok"` labels on healthy rows, made static status displays
  (`.network-status-inflight`, `.network-status-badge`) square (`--radius-chrome`) per
  the design system, locked `.network-status-badge` to a fixed `.file-header-badge-slot`
  width with concise state labels (`Online`, `Degraded`, `Offline`, `No server`,
  `Reconnecting`) so clicking **Work offline** never shifts neighboring controls, locked
  fixed 4-column grids on the summary and GitHub API stat strips (`mb-6mh1`), reserved
  `scrollbar-gutter: stable`, non-wrapping tabular meter/bandwidth readouts, fixed
  narrow-row duration/outcome columns, and `table-layout: fixed` numeric columns on
  `By kind` and `GitHub API` tables so live updates and tab switches never shift layout,
  while full-page event logs retain engineering filters with human-readable `Status`
  labels ([Design System](docs/design-system.md#operational-status)).
