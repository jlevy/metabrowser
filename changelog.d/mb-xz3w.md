- Hardened the built-in `agents` plugin against symlink root escapes, external Codex
  `rollout_path` pointers, non-regular/FIFO files, symlinked SQLite sidecars, and
  crafted SQLite views, and updated Claude Code (`2.1.358+`) and Codex (`0.180+`) log
  and rollout mappings (omitting `api-request-route` credentials from log summaries,
  recognizing PascalCase `item_completed` items and `client_turn_id`, discovering
  compressed `.jsonl.zst` subagents, and fixing `usage`/`rate_limit` chart colors, cache
  lineage invalidation, and browser view state bugs).
