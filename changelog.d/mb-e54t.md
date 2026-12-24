- Added the **Activity** (`Y`) folder view on Git repository roots, with a four-band
  layout featuring a Pulse Summary KPI strip, pull-request and issue velocity bars,
  commit timeline and Mon–Sun weekday charts, collapsible GitHub-only **Releases** (with
  offline KPress-sanitized release notes), two-column **Branches and Tags** (with linked
  pull-request chips and inline `mb.refChip` branch and tag pinning), and a day-grouped
  unified news feed over `/api/updates` with kind filters, honest source coverage,
  inline clumped-update disclosure, and keyset pagination
  ([Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).

- Upgraded Overview’s **Recent Activity** digest in **Repository Pulse** to read the
  shared `/api/updates` projection with a **Full activity** link and clickable timeline,
  routed the root header’s latest release chip to `/view/#activity-releases`, added
  **View all in Activity** on contributor profiles, and wired GitHub `/pulse`,
  `/activity`, and `/graphs/contributors` incoming and outgoing counterpart URLs.
