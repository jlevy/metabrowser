---
type: is
id: is-01m8nmtq2exzwggf7cp2w1vm8v
title: "PR #978 A1: Clarify timestamp and copy guarantees"
kind: task
status: closed
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nkvxqgrq37t8tx5cn5tcv0
hold: null
hold_until: null
created_at: 2026-11-30T07:13:39.916Z
updated_at: 2026-11-30T07:21:46.049Z
started_at: 2026-11-30T07:13:41.020Z
closed_at: 2026-11-30T07:21:46.024Z
close_reason: "PR #978 now documents exact Source, decoded Copy value, and equivalent standalone row copy. Three explicit-key regression cases and the exact-head Astra security review confirmed the behavior."
resolution: null
duplicate_of: null
---
Source keeps the authored token. Copy value returns the displayed text. Copy row may emit equivalent standalone YAML when the original field syntax depends on its surroundings. Verify semantic timestamp round-trip for the fallback.
