---
type: is
id: is-01masjhzbzf5zeygpcjn4jhzdt
title: Each visit to the pull request list sends two list refreshes
kind: bug
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-26T16:22:17.727Z
updated_at: 2026-12-26T16:22:17.727Z
---
Seen in Chromium on 71b88c372 (top of the offline work stack) and on the fixes stack above it: every visit to a repository's pull request list posts pulls-refresh twice. Found by the whole-stack review of pull request 1257; not caused by the fixes stack.
