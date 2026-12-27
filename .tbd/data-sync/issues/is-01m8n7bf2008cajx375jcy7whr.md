---
type: is
id: is-01m8n7bf2008cajx375jcy7whr
title: "Inventory provider selection surface: one default constant, --inventory-provider, config.yml, typed errors, doctor"
kind: feature
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/982
    at: 2026-11-30T08:21:12.159Z
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m7kp7rgntx2bzfsp2836gyw9
parent_id: is-01m7p4c19n2bybj7mna4qgwean
hold: null
hold_until: null
review: null
created_at: 2026-11-30T03:18:08.704Z
updated_at: 2026-12-27T15:40:37.385Z
started_at: 2026-11-30T04:44:32.005Z
closed_at: 2026-12-27T15:40:37.385Z
close_reason: "Superseded with closed parent epic mb-r75q (#498-#520 / stack #682 closed unmerged in favor of #1003 and plan-2026-12-01-swappable-inventory-backend-on-fdu.md)."
resolution: null
duplicate_of: null
---
Fdu swap stack 4d, groundwork for shipping fdu default-off (mb-urh5). selection.py with DEFAULT_PROVIDER_CHOICE; precedence --inventory-provider > METABROWSER_INVENTORY_PROVIDER > inventory_provider in config.yml > default; typed error for unknown/unavailable provider (today a raw traceback); provider in metab --doctor and a startup line; requested vs served in /api/index/meta and /api/capabilities; rework test_each_shipped_provider_has_the_one_golden_that_pins_its_name so an optional provider is not forced to have a golden; derive bench INVENTORY_PROVIDERS from InventoryProvider. Only 'python' is selectable in this PR.
