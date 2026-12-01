---
type: is
id: is-01m8qbcybkcrsmxs5emtdgv36h
title: Stabilize the rendered pull-request typography probe under high host load
kind: bug
status: in_progress
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
hold: null
hold_until: null
created_at: 2026-11-30T23:07:20.302Z
updated_at: 2026-12-01T02:49:19.594Z
started_at: 2026-12-01T02:32:29.951Z
---
The same existing Chrome typography test failed on the merged release-notes baseline 0721877c1 and the combined preview while other suites were running. It timed out waiting for the rendered paragraph in different font/layout cases, before comparing fonts. The latest hosted main CI is green. Measure the local first-render delay and make setup observe readiness reliably while keeping the exact rendered text, font, and inline-code assertions intact.

## Notes

Recurred during the 2026-12-01 UTC native Setup pre-push gate. Only serif Changes fixtures hit the fifteen-second wait for the rendered paragraph; serif Docs and all sans cases continued. The exact b7b00651 Setup tree contains no diff renderer, fixture, or browser typography changes. Its complete ordinary make verify passed, and the isolated unchanged Chrome case passed again in 11.98 seconds. The branch retry runs serially.

Astra found that the production two-second limit automatically switches overdue first-screen rendered Markdown to Source and preserves it after the late answer. In a controlled Chrome reproduction the test fixture held the first Files demand 200 response until the real chooser showed Source selected. The old typography test then failed waiting 15,210 ms for the paragraph although the reply was released. The test-only fix selects available Rendered once after that fallback. The same controlled case passed all 26 original checks and the final fixture without the injection passed in 26.71 s. Test and production timing budgets are unchanged, and the existing browserless late-response contract stays in place. Raw evidence is retained outside scratch.
