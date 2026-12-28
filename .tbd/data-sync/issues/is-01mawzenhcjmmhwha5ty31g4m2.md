---
type: is
id: is-01mawzenhcjmmhwha5ty31g4m2
title: "Flake: test_local_sqlite_wal.py replacement subprocess can exceed 1.5s _READ_RETRY_BUDGET_S on CI"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-28T00:05:24.138Z
updated_at: 2026-12-28T00:05:24.138Z
---
Observed on pull request #1266 CI run 52191257589 (unit 3.13, 3/5): tests/test_local_sqlite_wal.py::test_a_database_replaced_as_a_connection_to_it_is_first_used_is_not_read_with_the_new_ones_log[a read-read as one with the new one's log] failed with ReadRaceError ('the database stayed busy or kept changing: database changed while opening Case 3') after 2.52s. The test's monkeypatched first-use hook spawns a fresh Python subprocess (_another_takes_the_name) and waits for 'there\n' inside the first attempt of _run_retried(); when subprocess startup + 90-row WAL write takes longer than _READ_RETRY_BUDGET_S (1.5s) under xdist CPU load, time.monotonic() >= retry_deadline triggers before the retry even runs. Structural fix: start or pre-stage the helper subprocess before entering _run_retried(), or pass/patch a generous deadline for the subprocess-spawning hook.
