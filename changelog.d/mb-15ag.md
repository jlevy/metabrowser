- **Dedicated `Pulse` (`L`) and streamlined `Activity` (`Y`) root tabs:** Split
  repository telemetry and the chronological feed into two focused Git-root folder tabs
  in the order **Overview (`O`) · Pulse (`L`) · Activity (`Y`) · Contributors (`C`) ·
  Treemap (`M`)**
  ([Pulse Tab](docs/project/architecture/arch-interface-files.md#pulse-tab),
  [Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).
  `Pulse` (`L`) owns the period-selectable KPI strip, pull-request and issue velocity
  bars, stacked per-commit or bucketed commit timeline, Mon–Sun weekday chart,
  standalone GitHub **Releases** (`#pulse-releases`), and two-column **Branches and
  Tags** (`#pulse-refs`); `Activity` (`Y`) opens directly on the day-grouped
  chronological feed with zero telemetry bands above it; and **View on GitHub** maps
  `Pulse` to `/pulse` and `Activity` to `/activity`.
