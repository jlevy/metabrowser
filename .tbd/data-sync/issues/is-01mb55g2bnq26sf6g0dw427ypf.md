---
type: is
id: is-01mb55g2bnq26sf6g0dw427ypf
title: Configure GitHub O5 repository protections and O4 macos-release environment rules
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
labels: []
dependencies:
  - type: blocks
    target: is-01m9c2gk9mpzvqm4pj429c3e3r
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
review: null
created_at: 2026-12-31T04:24:56.948Z
updated_at: 2026-12-31T04:26:47.702Z
closed_at: 2026-12-31T04:25:59.965Z
close_reason: "Configured via gh api on 2026-12-30: immutable releases enabled, active tag ruleset #30952842 locking refs/tags/v* and refs/tags/macos-v* (deletion, non_fast_forward, update, no bypass), Actions sha_pinning_required=true, and macos-release environment set with jlevy required reviewer, prevent_self_review=false, can_admins_bypass=false, and custom tag policy macos-v* (policy #73430934)."
resolution: null
duplicate_of: null
---
Enable GitHub Immutable Releases, create active tag ruleset protecting refs/tags/v* and refs/tags/macos-v* from update/force-push/deletion, enable GitHub Actions SHA-pinning policy, and configure the macos-release environment with jlevy as required reviewer, prevent_self_review=false, can_admins_bypass=false, and custom deployment tag policy macos-v*.
