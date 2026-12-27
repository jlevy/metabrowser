---
type: is
id: is-01m8nq7332y21ncwk9yvwy8b89
title: "Prove provider neutrality: live-observation and discovery-time conformance, typed watch vocabulary, and a CI lane under a perturbed provider"
kind: feature
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/984
    at: 2026-11-30T12:11:57.087Z
labels: []
dependencies: []
parent_id: is-01m7p4c19n2bybj7mna4qgwean
review: null
created_at: 2026-11-30T07:55:22.594Z
updated_at: 2026-12-27T15:40:37.416Z
closed_at: 2026-12-27T15:40:37.416Z
close_reason: "Superseded with closed parent epic mb-r75q (#498-#520 / stack #682 closed unmerged in favor of #1003 and plan-2026-12-01-swappable-inventory-backend-on-fdu.md)."
resolution: null
duplicate_of: null
---
Fdu swap stack 4f. From the 2026-11-30 swap-safety review: conformance never runs a provider's own observer (every case watch_mode=off; the e2e suite drives coordinator.refresh via Python's _emit_for_path), does not pin discovery-time rules (total_files None = pending; scope of 'unknown' presence), and the host compares watch strings (events_route api_capabilities watch_mode in {native,polling}, watch_state == running) though the contract forbids it (mb-mjfu). Add those cases, the typed watch vocabulary, and a CI lane that runs the product inventory suites with the perturbed/renamed provider selected so any host dependence on Python specifics fails CI.
