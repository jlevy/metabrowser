---
type: is
id: is-01m91e6gn5fm6ct2sx3z0f44h4
title: Rebase the Agents stack after the CLI release
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
created_at: 2026-12-04T21:08:39.714Z
updated_at: 2026-12-04T21:08:39.714Z
---
The final exact #1091 hosted run passed all 19 executed jobs, but ci-ok detected a merge conflict against main after #1096. The merge touches docs/design-system.md, the GitHub pull page, and the plugins CLI transcript. Resolve at the owning layers while retaining the formal stack and current working copies.
