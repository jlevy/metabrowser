---
type: is
id: is-01m9045ej0f9cwp4v6g69taxzw
title: Review and land the README demo and Vidtk integration (#1065)
kind: task
status: in_progress
priority: 1
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1065
    at: 2026-12-04T08:54:21.239Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
child_order_hints:
  - is-01m904cb07g2130wxhdmhkzyt2
hold: null
hold_until: null
created_at: 2026-12-04T08:54:04.607Z
updated_at: 2026-12-04T08:59:12.759Z
started_at: 2026-12-04T08:54:20.859Z
---
Complete senior and supply-chain review of the pinned Vidtk integration, resolve findings, verify exact-head CI, then merge before qualifying CLI 0.17.0.

## Notes

Review A at pullrequestreview-6186160209 found one medium and one low issue. An isolated project setting is unsupported on the pinned npm, which otherwise already installed the exact audited Vidtk lock. Remove the unknown setting, verify fixed clean install in CI and reconcile current docs. Dedicated security review is underway.
