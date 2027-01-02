---
type: is
id: is-01mbabems8mjxpysgzacg4xh1j
title: "PR #1441 C2: /api/plugin/softschema/describe blocks event loop on 1 MiB may_be_record_bytes and widens pure-Python YAML CPU DoS past 30s"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-d62e9e78@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T04:45:13.894Z
updated_at: 2027-01-02T05:24:56.874Z
started_at: 2027-01-02T04:45:24.349Z
closed_at: 2027-01-02T05:24:56.874Z
close_reason: "Fixed in commit dda7b8964d110e77ec8f0d02d4434a56bb25afd0 on PR #1441; verified by targeted SoftSchema/structured pytest (195 passed), tryscript golden (24/24), table-view-session.js, make lint-check, pre-push quality gate, and 24/24 green GitHub Actions CI checks."
resolution: null
duplicate_of: null
---
Security Review C (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6588087358), Medium. Location: src/metabrowser/builtin_plugins/softschema/routes.py:59-67, 567. Offload may_be_record_bytes off event loop, reject non-SoftSchema YAML files containing escape sequences before scan_collection_reader, and bound pure-Python ruamel.yaml /describe parses safely under 30s with recorded measurements.
