---
type: is
id: is-01m8skph5xngnkcrrm5z4q9xqd
title: Conformance asserts semantics and bounds
kind: task
status: closed
priority: 2
version: 16
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1009
    at: 2026-12-04T09:20:17.471Z
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpg75k6ade0gc547my2e0
  - type: blocks
    target: is-01m8skpgnx13qyh0ccy4ezbm85
  - type: blocks
    target: is-01m1mva0attgkp1h6b4h0d8ymd
parent_id: is-01m8skpf742kp874gwbn3yf6qf
child_order_hints:
  - is-01m9045f59q255ja6c5kbr5r9c
hold: null
hold_until: null
review: null
created_at: 2026-12-01T20:10:51.965Z
updated_at: 2026-12-04T09:20:19.577Z
started_at: 2026-12-01T23:10:54.328Z
closed_at: 2026-12-04T09:20:19.577Z
close_reason: "Reviewed, fixed, verified and merged in #1009"
resolution: null
duplicate_of: null
---
Plan step 0.2. Python-exact values move to tests/test_python_inventory_provider.py; tests/test_inventory_provider_contract.py asserts meaning and bounds for every factory (#508's idea, rebuilt), and its registration check runs in both directions, which registers the age-band case that was never registered (from f3b17e199). Comes before 0.3 and 0.6, so each rule they change lands once, as a semantic case. Needs nothing from fdu and no other step.

Review B10 on #1003 (2026-12-02): the golden-name half moved to plan step 1.5, the first step a second provider can fail: provider selection from METABROWSER_INVENTORY_PROVIDER in the harness, registry, and goldens; the [PROVIDER] patterns; one pin golden per installed provider; and test_ci_selects_every_provider_but_the_default (f3b17e199 alone, not the five records commits beneath it on claude/mb-groundwork-2-test-provider).
