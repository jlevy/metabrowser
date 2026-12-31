---
type: is
id: is-01mb52ncjdrk7kj5sahstafnc3
title: "PR #1352 A2/D1: Offer-gated plugin asset loading and zero-overhead 4 KiB file-offer sniffing"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-c8a71cd6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4yhtarbjvkee0scd6tw7rp
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:35:25.515Z
updated_at: 2026-12-31T05:52:51.331Z
started_at: 2026-12-31T03:35:58.362Z
closed_at: 2026-12-31T05:52:51.331Z
close_reason: "Fixed in PR #1352 commits c3a344940 and c58f1542e (all 25/25 CI checks green including CI/ci-ok and macOS Xcode build)"
resolution: null
duplicate_of: null
---
Review A A2 (High) + Review D D1 (High): server.py:4836,6564-6567,6729-6743,6866-6875, plugin-sdk.js / view-composition.js, offer.py:265-314, git/content_routes.py:470-476, tests/test_plugin_extra_assets.py:175-176.
