- Added explicit compact (`16px`) and standard (`18px` branch/tag, `20px` status/PR
  badge, `24px` filter pill) CSS size tokens and shared `mb.statusBadge` SDK helper.

- Unified `.file-header-badge` (`22px` → `20px`, plus `.file-header-badge-compact`
  `16px`), `.counterpart-group` (`22px` → `24px`), and `.table-live-pill` (`26px` →
  `24px` pill).

- Added `{ size: "standard" }` (`18px` `.git-ref-standard`) for prominent branch chips
  including the Files-tab top-level branch chooser, pull-request and stack headers,
  `/pulls` wide rows, and commit page headers while keeping compact `16px` chips in
  history rows, dropdown lists, and dense tables.
