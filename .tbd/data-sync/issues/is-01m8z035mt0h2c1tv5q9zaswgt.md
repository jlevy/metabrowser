---
type: is
id: is-01m8z035mt0h2c1tv5q9zaswgt
title: CLI-first installation and GitHub onboarding
kind: epic
status: closed
priority: 2
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1059
    at: 2026-12-03T22:30:55.965Z
delegate: codex@spud10
labels:
  - linear
dependencies: []
child_order_hints:
  - is-01m8z03jwjafsvnfsqakgeyrac
hold: null
hold_until: null
review: null
created_at: 2026-12-03T22:23:41.208Z
updated_at: 2026-12-03T22:54:25.979Z
started_at: 2026-12-03T22:24:07.073Z
closed_at: 2026-12-03T22:54:25.979Z
close_reason: "Merged as PR #1059 after independent review and passing Linux/native hosted gates; exact head, merge, guide verification, and local validation limits recorded in notes."
resolution: null
duplicate_of: null
extensions:
  linear:
    id: b6524a8d-5567-4ec2-a55a-4cbb6cd4fd16
    linked_at: 2026-12-03T22:24:48.453Z
---
Review the complete onboarding path against actual CLI, GitHub provider, agent, and macOS setup behavior. Make focused documentation and self-documenting help corrections; keep local/public Git independent of optional GitHub features. Follow-up to the completed documentation reorganization mb-l3js.

## Notes

Completed by merged PR https://github.com/jlevy/metabrowser/pull/1059, merge 28090b08d9a6b988037e3814d331798a95670e8e. Final reviewed source 12dc4a3b4039bc1df6cc768f5404d445cbe2b902 passed CI 47219747772 and macOS 47219747701. Independent Astra review finding corrected and review recorded as 6179885663; parent checked published guide through production parser and merged. Runtime behavior and current 0.16.0 native CLI minimum unchanged. Task mb-k7ej records full validation and local scratch limitations. No remaining onboarding implementation work in this effort.
