---
type: is
id: is-01m96hzfhfv7067zs8747cfp7q
title: Defer JSONL file projection until a view needs it
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
labels: []
dependencies: []
parent_id: is-01m93vzqzt68kxhh13tfkr5vva
created_at: 2026-12-06T20:50:55.653Z
updated_at: 2026-12-06T20:50:55.653Z
---
The generic file request precedes Session and eagerly parses JSONL even when the default view declares metadata support. Measured one real 2.8 MB rollout producing a 4.7 MB file response before its 141 KB bounded Conversation response. A synthetic 32 MiB rollout produced 106 MB of uncompressed JSON before browser decoding. Split metadata discovery from projection while preserving Log, Raw, Charts, fallback, validation tags, and CLI parity.
