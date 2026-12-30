- Added Gemini support (Antigravity `~/.gemini/antigravity` and Gemini CLI `~/.gemini`)
  and a unified `PROVIDERS` registry to the built-in `agents` plugin: Antigravity
  `conversation_summaries.db` discovery with parent/child nesting,
  `AntigravityLogParser` for `transcript_full.jsonl` and `transcript.jsonl`,
  non-blocking `presence/*.lock` liveness probes, Gemini CLI
  `tmp/*/chats/session-*.json` discovery and session views, dangling-symlink tolerance,
  and strict exclusion of `oauth_creds.json` and `daemon/hub_*.json` secrets.
