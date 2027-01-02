---
type: is
id: is-01m8cs8jdw8yh0hvdy6449jm9j
title: Refresh the post-load navigation and fetch performance campaign
kind: epic
status: in_progress
priority: 1
version: 37
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/894
    at: 2026-11-26T21:19:38.723Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/898
    at: 2026-11-26T22:21:54.202Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/901
    at: 2026-11-26T22:37:15.072Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/902
    at: 2026-11-26T22:56:11.033Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/904
    at: 2026-11-26T23:36:58.001Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/905
    at: 2026-11-26T23:36:58.002Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/907
    at: 2026-11-26T23:36:58.002Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/908
    at: 2026-11-26T23:58:24.418Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/920
    at: 2026-11-27T11:50:17.650Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1462
    at: 2027-01-02T05:34:28.972Z
delegate: null
labels:
  - linear
  - Improvement
dependencies: []
child_order_hints:
  - is-01m8cs9cy23e067jm0gtwpeh1n
  - is-01m8cs9g4mahf3x8f980tvt8e3
  - is-01m8ctwg96cn7j3rxqnyprcp7y
  - is-01m8cvxqhfa8z6x9yxm1dye9dt
  - is-01m8cygycfcqc68hze2j13qhc7
  - is-01m8cyh1zdrz2knf2tt6sfvm95
  - is-01m8cyh7rgz56gygw2gnj10c1g
  - is-01m8d17ap9aw4wkjyqhd5pzqc0
  - is-01m8d2s6wk4z8ctfsh3w8q793e
  - is-01m8d3253fqnbq74axkcc43p4k
  - is-01m8d3zanve7vz9fwprcdcjt8g
  - is-01m8d76ayt2crenpbxb52x2143
  - is-01m8d7f3cak33dgkwfge44gvb5
  - is-01m8d7qe087mjkep5t4t8mxtgg
  - is-01m8d8063m8y25s44y4c20d673
  - is-01m8d879b5wgca2sq719p8b0y3
  - is-01m8d8j2d2f12rya3xwqfq5tsp
  - is-01m8e6h0hx38mtqghzs275jbw9
  - is-01m8edaswj95zwmwj9hz59ntg6
  - is-01m93n3d1r399f5mwhzrm5tmqx
  - is-01m8svzfs36pjqxkk7h3bwd0t3
  - is-01mba8ekbr92ftyadj3ap6kqze
hold: null
hold_until: null
created_at: 2026-11-26T20:37:58.326Z
updated_at: 2027-01-02T05:34:29.002Z
started_at: 2026-11-26T20:38:34.641Z
extensions:
  linear:
    id: 83946ca1-f902-4d2b-8df2-2988e9b02f48
    linked_at: 2026-11-26T20:56:08.806Z
---

## Notes

The reviewed performance stack #899 merged at 4313286 and is deployed. The post-merge WebKit harness fix #920 passed Linux and macOS main CI at 63c60489. Matched quiet-host post-load acceptance, remaining live PR timing, and follow-up experiments remain open under this effort.
