---
type: is
id: is-01m7wysap12x9d1xp4zz3m4sds
title: Event log and observability
kind: epic
status: open
priority: 2
version: 18
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/618
    at: 2026-11-20T19:14:56.029Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/620
    at: 2026-11-20T19:14:56.030Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/629
    at: 2026-11-20T19:14:56.030Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/633
    at: 2026-11-20T19:14:56.030Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/634
    at: 2026-11-20T19:14:56.031Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1242
    at: 2026-12-27T23:33:38.338Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1262
    at: 2026-12-27T23:33:40.639Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1260
    at: 2026-12-27T23:33:41.706Z
labels:
  - linear
  - Feature
dependencies: []
child_order_hints:
  - is-01m7vsaw74j5kjh877686npatq
  - is-01m7vsaz137bzapm5p4jbjp04d
  - is-01m7vcsybx3csjxfbe7jans41w
  - is-01m7vcsytb7waf0fmz06bhjxwb
  - is-01m7h0xjthfz5t19t0sydzgvpj
  - is-01m7ts09te3ty0ca6tbbsybgrj
  - is-01maw1zne9v89rmdtf37w2raka
  - is-01maw26h88axpm1845p3k0nen1
  - is-01maw3ymth3fesjvn8ma0z07e2
  - is-01maw3zj95hgk9btv14k05v21v
created_at: 2026-11-20T17:06:39.418Z
updated_at: 2026-12-27T23:33:41.707Z
extensions:
  linear:
    id: 24bfdddd-9196-48e4-b996-08dc29d126cb
    linked_at: 2026-11-20T19:16:49.153Z
---
Metabrowser keeps a structured JSON event log of requests, background jobs and subprocesses (#618), names the cause of every failed GitHub call (#620), reports slow requests, freezes and late waits from the page (#629), and browses its own log in Metabrowser (#633, #634). Plan: docs/project/specs/active/plan-2026-11-19-structured-event-log.md.

What remains: the reporter's late paths and the requests in flight before it installs (mb-fqy1, mb-nhf2), the Timeline's name, client and cause chips (mb-7uqr), measuring open-to-first-row for the log views and skipping the generic JSONL envelope for hook-backed kinds (mb-9n0x), and the event-loop lag sampler (mb-x3x1).
