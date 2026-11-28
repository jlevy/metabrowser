---
type: is
id: is-01m8j4rxpkhdry2rfa5tes5ywj
title: Fix intermittent full Pulls catalog scan in delta prefetch golden
kind: bug
status: closed
priority: 1
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/943
    at: 2026-11-28T22:44:06.522Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hmakgyx3k77mn13v0yj6ek
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-28T22:35:20.658Z
updated_at: 2026-11-28T23:50:15.160Z
started_at: 2026-11-28T22:35:35.314Z
closed_at: 2026-11-28T23:50:15.159Z
close_reason: "PR #943 merged as 47fbe6826966417e12b8f7bc2b6c50847a80cb38. Main CI 46200014431 succeeded, including exact admitted Git 2.56.1."
resolution: null
duplicate_of: null
---
Main CI 46196842509, admitted Git 2.56.1 job 141139931550, saw a full open catalog pass where the golden expected a delta after its clock advance. Diagnose production cache/clock behavior or fixture timing, preserve the golden contract, and clear main before the final CLI safety merge.
