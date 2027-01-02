---
type: is
id: is-01mb952fytgqfdhzvfczxjbdmk
title: "Phase 5: Agents performance, caching, instant navigation, rendering polish, and speedometer refactoring"
kind: feature
status: in_progress
priority: 1
version: 16
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1413
    at: 2027-01-01T19:48:07.954Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1417
    at: 2027-01-01T20:27:52.545Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1423
    at: 2027-01-01T22:18:09.409Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1473
    at: 2027-01-02T08:54:24.703Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1476
    at: 2027-01-02T08:54:25.081Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1483
    at: 2027-01-02T09:50:43.609Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysc4mfcdyek4vgsexz8y9
child_order_hints:
  - is-01mb9533qkjmzwk62e3wsevpms
  - is-01mb9534b8ytemnmp8kasf9qwj
  - is-01mb9534xxgzqy9hpqkkpmak5v
  - is-01mb9535mms52wk4117s0rj754
  - is-01mb95367ynbr5r208sr957qvp
  - is-01mba8ep87973b6hksqajzt0xn
  - is-01mba8errcwcnexbve7zn2k1w6
  - is-01mbawenhdfj6hc8xjv259anme
hold: null
hold_until: null
created_at: 2027-01-01T17:34:29.849Z
updated_at: 2027-01-02T09:50:43.610Z
started_at: 2027-01-01T17:38:42.903Z
---
Follow-up cleanup, performance, caching, and UX refactoring phase based on live testing of Stack #1341 on a real 165k-file / 2,380-session / 1.59 GB ~/.gemini/antigravity home. Ensures instant navigation with client+server caching, eliminates GIL/event-loop starvation during background indexing, fixes WAL usage_facts read-opcode truncation, removes raw-Markdown FOUC on Conversation open, surfaces above-the-fold design-system progress spinners with measured counts, and aligns the Agents Token Speedometer with the MenuMeters-style Cloud Status API Speedometer.
