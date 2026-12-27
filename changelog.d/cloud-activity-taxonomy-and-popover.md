- Unified Cloud Status activity bars, legend swatches, live popover filters, and
  event-log row badges around one provider-agnostic traffic taxonomy (`classify_traffic`
  in `event_log.py`) separating traffic category (`API`, `Git Sync`, `Local`, and
  `Link`) from outcome (`Errors`). MenuMeters bars stack Local (teal), Git Sync (blue),
  API (purple), and Errors (red), render discrete `1px` surface-separated request ticks
  for each individual request up to each meter’s readability cap (falling back smoothly
  to proportional category bands on denser bursts), and `/api/event-log/view/*` and
  `/api/plugin/event-log/*` emit semantic `traffic` and `provider` fields with
  multi-category `traffic=` filtering.

- Streamlined and layout-stabilized the compact Cloud Status popover across all five
  tabs (`Timeline`, `Errors`, `By kind`, `Latency`, and `GitHub API`): replaced raw
  engineering filters with one row of color-coded multi-select category chips (`API`,
  `Git Sync`, `Local`, defaulting to `API` + `Git Sync`), added semantic traffic row
  badges without noisy `"ok"` labels on healthy rows, locked fixed 4-column grids on the
  summary and GitHub API stat strips (`mb-6mh1`), reserved `scrollbar-gutter: stable`,
  non-wrapping tabular meter/bandwidth readouts, fixed narrow-row duration/outcome
  columns, and `table-layout: fixed` numeric columns on `By kind` and `GitHub API`
  tables so live updates and tab switches never shift layout, while full-page event logs
  retain engineering filters with human-readable `Status` labels
  ([Design System](docs/design-system.md#operational-status)).
