---
type: is
id: is-01m7ey9rh2d248vz5qe8yteasa
title: Agent-log detection hard-codes agent names apart from the manifest
kind: bug
status: closed
priority: 3
version: 5
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
labels: []
dependencies: []
parent_id: is-01m7wysc4mfcdyek4vgsexz8y9
review: null
created_at: 2026-11-15T06:28:47.265Z
updated_at: 2026-12-30T20:58:43.204Z
closed_at: 2026-12-30T20:58:43.204Z
close_reason: "Already resolved: file_kinds._detect_jsonl derives agent adapters from the registry populated by agents/manifest.toml and agents/adapters.py"
resolution: null
duplicate_of: null
---
file_kinds._detect_jsonl hard-codes claude, gemini, and pi separately from the agent_log manifest and _BUILTIN_ADAPTERS, so Codex logs open as unknown-jsonl without charts. Derive detection from one list.
