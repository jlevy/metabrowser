- **App contract:** Added the built-in `log-tail` plugin (with the `Tail` view and
  `log-tail/records` hook) to `metab plugins list --json` and `metab doctor --json`.

- Added bounded, FD-safe file following (`read_live_file`) with recent, forward
  (`after`), and backward (`before`) line paging, and a standalone `log-tail` plugin
  (`Tail`, key `L`) for live `.log`, `.out`, `.err`, and `.jsonl` files.

- Added non-blocking `/api/file?projection=metadata` support for views that declare
  `accepts_metadata = true` (including the `agents` Session view), avoiding eager
  full-file JSONL parsing on open and keeping Session and Tail available on logs larger
  than 64 MiB.

- Added inert Markdown fragment rendering (single and batched) on
  `POST /api/kpress/render` and exposed `formatNumber`, `mountMarkdownFragment`, and
  `filterControls.liveToggle` on `window.metabrowser`.
