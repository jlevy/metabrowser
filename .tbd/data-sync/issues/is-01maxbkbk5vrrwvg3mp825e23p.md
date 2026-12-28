---
type: is
id: is-01maxbkbk5vrrwvg3mp825e23p
title: Fix timing race in test_checkout_store.py:1419 (cold_offline races ensure_open under 3.14t load)
kind: bug
status: closed
priority: 1
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1271
    at: 2026-12-28T03:50:41.278Z
delegate: antigravity-c07cc78f@spud10.local
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
review: null
created_at: 2026-12-28T03:37:40.708Z
updated_at: 2026-12-28T04:12:31.927Z
started_at: 2026-12-28T03:38:10.605Z
closed_at: 2026-12-28T04:12:31.927Z
close_reason: "Merged PR #1271 fixing CheckoutStore cold_offline 0.05s sleep race on Python 3.14t."
resolution: null
duplicate_of: null
---
Observed on main CI run 52193827582 (unit (3.14t, 1/2)): tests/test_checkout_store.py:1419 in test_r7_sleep_wake_clears_checkout_store_backoff_and_offline_adopts_cached_read_only failed with AssertionError: 'acquiring' == 'absent'. In cold_offline(), store.start() spawns _start_serving(), which runs await self.ensure_open() (blocking _read_origin and _cached on worker threads) before _opened = True transitions state() from 'acquiring' to 'absent'. A bare await asyncio.sleep(0.05) races ensure_open() under load. Synchronize deterministically on ensure_open(), _start_serving() startup, and coordinator.drain(), and audit sibling asyncio.sleep assumptions in tests/test_checkout_store.py.
