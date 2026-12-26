---
type: is
id: is-01mas92wmg3fa7e97q5dfr0z5h
title: Unify .btn rounded corners with design system and group Work Offline beside status indicator in Cloud Status popover
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
created_at: 2026-12-26T13:36:46.223Z
updated_at: 2026-12-26T13:37:04.227Z
started_at: 2026-12-26T13:37:04.227Z
---
Audit and fix button corner-radius inconsistency: #1210 unified clickable badges, filter toggles (Work offline), View on GitHub, stack triggers, and live pills to --radius-pill while leaving static badges at --radius-chrome (0) and branch refs at --radius-tag (3px), but left .btn itself at --radius-chrome (0), producing square Check now / Open full logs / Retry buttons right beside rounded pill controls. Also move Work offline directly adjacent to the status badge in .network-status-header-top so the status indicator and its offline toggle read as one unit.
