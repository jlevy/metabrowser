---
type: is
id: is-01mbabetan5mskkw5aq74mpmx7
title: "PR #1441 C3: Missing S_ISREG and stat-fingerprint checks in _read_prefix and offer._read"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-d62e9e78@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T04:45:19.570Z
updated_at: 2027-01-02T05:24:56.889Z
started_at: 2027-01-02T04:45:24.396Z
closed_at: 2027-01-02T05:24:56.889Z
close_reason: "Fixed in commit dda7b8964d110e77ec8f0d02d4434a56bb25afd0 on PR #1441; verified by targeted SoftSchema/structured pytest (195 passed), tryscript golden (24/24), table-view-session.js, make lint-check, pre-push quality gate, and 24/24 green GitHub Actions CI checks."
resolution: null
duplicate_of: null
---
Security Review C (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6588087358), Low. Location: src/metabrowser/builtin_plugins/softschema/indexer.py:552-555, 1185, 1212 and offer.py:149-153. Enforce stat.S_ISREG on opened fds in offer._read and _read_prefix and check _stat_fingerprint(status) in _read_prefix.
