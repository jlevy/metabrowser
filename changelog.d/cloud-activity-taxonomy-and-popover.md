- Unified Cloud Status activity bars, legend swatches, live popover filters, and
  event-log row badges around one provider-agnostic traffic taxonomy (`classify_traffic`
  in `event_log.py`) separating traffic category (`API`, `Git Sync`, `Local`, and
  `Link`) from outcome (`Errors`). MenuMeters bars stack Local (teal), Git Sync (blue),
  API (purple), and Errors (red), while `/api/event-log/view/*` and
  `/api/plugin/event-log/*` emit semantic `traffic` and `provider` fields and support
  multi-category `traffic=` filtering.

- Streamlined the compact Cloud Status popover log into a single row of color-coded
  multi-select category chips (`API`, `Git Sync`, `Local`, defaulting to `API` +
  `Git Sync`), semantic traffic row badges without noisy `"ok"` labels on healthy rows,
  and a fixed 4-column tabular summary strip (`Records`, `Spans`, always-present
  `Unfinished`, and `Covers` with the `From` UTC timestamp in a hover tooltip) that
  prevents layout shifts and column wrapping during live updates (`mb-6mh1`), while
  full-page event logs retain engineering filters with human-readable `Status` labels
  ([Design System](docs/design-system.md#operational-status)).
