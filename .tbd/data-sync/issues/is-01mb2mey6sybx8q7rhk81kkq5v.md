---
type: is
id: is-01mb2mey6sybx8q7rhk81kkq5v
title: "[bug] Flake: test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn core_preview None on 3.14t"
kind: bug
status: open
priority: 2
version: 1
labels:
  - flake
dependencies: []
created_at: 2026-12-30T04:48:45.271Z
updated_at: 2026-12-30T04:48:45.271Z
---
On main push CI run 52679646966 (PR #1310 merge, commit ddb30c0e37cb13662f8e264c4b91ce679af4a14a), unit (3.14t, 1/2) (job 163030564868) failed at tests/test_github_checkout.py:1078 with TypeError: 'NoneType' object is not subscriptable on still_visible['core_preview']['pull']['body'] == expected['body'] (passed on 3.13 and 3.14). Investigate why core_preview cleared before release_parts was set under free-threaded 3.14t load.
