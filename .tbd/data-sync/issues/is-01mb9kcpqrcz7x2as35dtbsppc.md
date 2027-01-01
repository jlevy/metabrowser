---
type: is
id: is-01mb9kcpqrcz7x2as35dtbsppc
title: Auto-schedule bounded recovery canary probe when host enters offline or degraded state
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
parent_id: is-01mb9kc18h4y42dmy02w3wzfzr
created_at: 2027-01-01T21:44:44.522Z
updated_at: 2027-01-01T21:44:44.522Z
---
ConnectivityCoordinator.schedule_canary_probes() (connectivity.py:868-902) is only invoked manually or on macOS NWPathMonitor online transitions, never automatically when record_failure() sets next_probe_at. On idle /view/ pages with no Pulls polling, a transient blip stays stuck red indefinitely. Auto-schedule a single bounded canary timer at next_probe_at so transient blips self-heal automatically.
