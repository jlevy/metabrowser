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

- **Overview two-section split (`Pulse Overview` and `Recent Activity`):** Replaced the
  single Repository Pulse block above **File Overview** and **README** with two
  independently collapsible, persisted sibling summary sections sharing `mb.objects`
  projections with zero duplicate fetches: **Pulse Overview**
  (`data-section="pulse-overview"`, **Full pulse** → `#pulse`) projecting `Pulse` (`L`)
  with the About strip and 15 rem wide-pane rail (homepage, topics, the last several
  releases with relative ages, and community files), shared KPI strip, compact commit
  timeline, and concise Top Contributors (with aligned share bars) and Branches cues,
  and **Recent Activity** (`data-section="recent-activity"`, **All activity** →
  `#activity`) projecting `Activity` (`Y`)’s top recent changes with zero README layout
  shift
  ([Folder Overview Is a Panel Stack](docs/project/architecture/arch-interface-files.md#folder-overview-is-a-panel-stack)).
