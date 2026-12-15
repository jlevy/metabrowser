---
type: is
id: is-01m9wnbj10rx9qm5frxv247yq2
title: Redesign pre-push hook so local pushes do not run a 30-40 minute full test suite
kind: task
status: open
priority: 1
version: 1
labels: []
dependencies: []
created_at: 2026-12-15T10:53:14.640Z
updated_at: 2026-12-15T10:53:14.640Z
---
lefthook.yml currently runs 'make lint-check test' (all 11,600+ parallel pytest cases, serial tier, all Chrome suites, and 82 goldens) on every git push, taking 30-40 minutes locally and stalling under multi-worktree contention. Redesign the local dev cycle and pre-push gate following tbd guidelines ci-and-gates-rules and release-engineering-rules: fast, high-signal local gates on commit/push (formatting, lint, type checks, parity/contract checks, and targeted or fast unit checks), while keeping full sharded CI + release gates authoritative on GitHub Actions and explicit 'make verify' for handoff/release.
