- **App contract:** Added the `agents/watch` (`POST /api/plugin/agents/watch`) data hook
  and `agents_ledger` (`VERSIONED_STORES`) check in `metab plugins list --json` and
  `metab doctor --json`.

- Replaced the `agents` plugin’s per-session JSON cache fan-out with a unified
  fail-closed WAL SQLite ledger (`agents/ledger.py`, registered in `VERSIONED_STORES`
  and checked by `metab doctor`) that serves instant warm-overlay startups and ingests
  ongoing session appends in `O(delta)` bytes across Claude Code, Codex, Antigravity,
  and Gemini CLI.

- Made Gemini CLI discovery strictly stat-only, added incremental `updated_at_ms` delta
  queries for Codex, replaced Claude Code `ps` subprocess probes with in-process kernel
  start-time checks (`proc_pidinfo` on macOS, `/proc/<pid>/stat` on Linux), added
  `interrupted` status tracking and WCAG AA badges, and added build-scoped ETags (`304`)
  across agent catalog routes.

- Added `open_plugin_sqlite`, `publish_plugin_event`, and scoped ETag helpers to
  `metabrowser.plugin_api`, `mb.subscribePluginEvents` to the browser SDK, and the
  priority-tiered `SessionMonitor` (`POST /api/plugin/agents/watch`) pushing coalesced
  `/api/events` updates for watched agent homes and sessions.
