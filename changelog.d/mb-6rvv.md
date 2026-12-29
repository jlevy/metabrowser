- **Selection chips with neutral borders, constant medium weight, and budgeted check
  marks:** Single-select segmented controls (`.chip-group[data-select="one"]`),
  multi-select chip clusters (`.chip-group[data-select="many"]`), and standalone boolean
  toggles (`.chip-toggle`) now keep neutral outer borders (`--viz-border`) and interior
  dividers (`--viz-border-subtle`) when selected, use constant `--weight-medium` across
  resting and selected states for zero width or letter-spacing shift, and show a
  budgeted-space leading check mark (`--chip-check-size`, opt-out via `showCheck: false`
  / `data-check="off"`) so selection remains legible without color
  ([Selection Kind Is Visible Before the Click](docs/design-system.md#selection-kind-is-visible-before-the-click),
  `mb-6rvv`).
