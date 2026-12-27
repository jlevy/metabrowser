---
type: is
id: is-01mavx7vm1smc20yxb4w1ffzd0
title: "Flake: test_flaky_final_failure_reports_transient_fault_to_diagnostic_probe fails on IEEE-754 rounding in FaultInjector.advance"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-27T14:07:29.408Z
updated_at: 2026-12-27T14:07:29.408Z
---
In tests/fault_injector.py:355, FaultInjector.advance compares (now_mono - self._last_probe_monotonic >= PROBE_INTERVAL_S) where _monotonic starts at real time.monotonic(). In IEEE-754 float64, (x + 30.0) - x < 30.0 in ~5.9% of values around x=100..200, skipping network_cause.forget_probes() and failing tests/test_fault_injector.py:244. Fix: use self._elapsed_since_forget >= network_cause.PROBE_INTERVAL_S (which accumulates exact seconds since the last probe/forget) or initialize DualClock._monotonic at a clean base like 0.0/1000.0.
