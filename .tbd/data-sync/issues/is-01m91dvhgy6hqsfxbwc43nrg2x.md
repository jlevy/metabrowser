---
type: is
id: is-01m91dvhgy6hqsfxbwc43nrg2x
title: Investigate local checkout-fixture timeouts in make verify
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
created_at: 2026-12-04T21:02:40.157Z
updated_at: 2026-12-04T21:02:40.157Z
---
On the authorized external test volume, checkout CLI fixtures exceeded the 55-second per-test cap during both full local parallel runs. The six-worker retry passed 4,415 cases before pytest-xdist failed while replacing crashed workers. Agents-focused checks pass. Keep the local infrastructure failure tracked separately from the hosted qualification of the Agents stack.
