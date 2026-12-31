---
type: is
id: is-01mb5er6m7eb36n6rnfafm6f9n
title: Summarize Places looked PATH entries and simplify uv install note in CLI Setup
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-macos-first-run-and-settings-redesign.md
labels: []
dependencies: []
parent_id: is-01mb52az80g54agqevddjvm2bq
review: null
created_at: 2026-12-31T07:06:40.646Z
updated_at: 2026-12-31T07:06:41.591Z
closed_at: 2026-12-31T07:06:41.591Z
close_reason: "Added PlacesLookedSummary in SetupGuide.swift keeping all standard/found candidates and collapsing long missing login-shell PATH entries into '… and the rest of your $PATH (N more locations not found)', and replaced the Homebrew uv line with 'For more about uv and install options, visit: docs.astral.sh/uv' in SetupGuideView and CLISetupPane (55/55 macOS tests passed)."
resolution: null
duplicate_of: null
---
User live-review feedback: collapse long missing login-shell PATH runs in Settings > CLI Setup Places looked into a concise trailing summary line, and replace the Homebrew uv note with a clean docs.astral.sh/uv link.
