---
type: is
id: is-01m8mcjfpze4n36vm9xhx0vg5n
title: Fit initial Values and Tree expansion within context row budgets
kind: feature
status: closed
priority: 2
version: 11
delegate: codex@spud10.local
labels:
  - design-system
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
child_order_hints:
  - is-01m8mdgp0hr73n1xvv9d3xst55
  - is-01m8mdgpwf9zn2fq8jf1j6t8v3
  - is-01m8mdmevyrxz4hz59tdsd6c39
  - is-01m8mpqxx52asbpkeqnpxmf5zq
  - is-01m8mpr32att9bk45881nqe6vp
  - is-01m8mpra245c0fzhaxcgcmk8ed
hold: null
hold_until: null
created_at: 2026-11-29T19:30:07.186Z
updated_at: 2026-11-29T23:09:01.852Z
started_at: 2026-11-29T19:32:49.093Z
closed_at: 2026-11-29T23:09:01.851Z
close_reason: "Merged base expansion planner #964 at 33209208a2b52c44d8df51de333c8d8c7482eddd after Astra Review C and exact full make verify, primary CI and native CI. The dependent frontmatter follow-up covers 16 data rows and More, tabs, Diagnostics and copy placement."
resolution: null
duplicate_of: null
---
Make the shared structured renderers accept reusable initial logical-row and depth policies. Use 32 rows standalone and 16 for Markdown frontmatter and structured fences, with default depth three. Allocate shallow complete projected pages deterministically, count representation overhead, preserve manual cumulative paging and virtualized wide Trees, and avoid automatic extra reads.

## Notes

Implemented in independent main-based PR https://github.com/jlevy/metabrowser/pull/964 at 9a8936a38ba26a66ddfbfbf6ba2651b8a1890d11. Five-step guided review is ready and pinned. Hosted CI and macOS passed. Local focused regressions, affected goldens, design/served Chrome, 80 serial tests, locked audits, and distribution/installed-wheel checks passed. Local full parallel tier passed 11,210 tests before existing parity timeout mb-8kpf and external-volume watcher failure mb-vk94. Remaining Chrome and goldens are running; Files-tab Chrome has a failure pending detailed report. Review-fix children mb-31j0, mb-4hgu and mb-jzqs are closed. Parent will coordinate independent review and combined regression with disclosure-motion PR #963; no merge authorized for this workroom.
