---
type: is
id: is-01m8qbcybkcrsmxs5emtdgv36h
title: Stabilize the rendered pull-request typography probe under high host load
kind: bug
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
labels: []
dependencies: []
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
created_at: 2026-11-30T23:07:20.302Z
updated_at: 2026-11-30T23:07:20.302Z
---
The same existing Chrome typography test failed on the merged release-notes baseline 0721877c1 and the combined preview while other suites were running. It timed out waiting for the rendered paragraph in different font/layout cases, before comparing fonts. The latest hosted main CI is green. Measure the local first-render delay and make setup observe readiness reliably while keeping the exact rendered text, font, and inline-code assertions intact.
