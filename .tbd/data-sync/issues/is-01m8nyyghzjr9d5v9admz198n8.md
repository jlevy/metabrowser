---
type: is
id: is-01m8nyyghzjr9d5v9admz198n8
title: Fix a macOS Git process group that survives shutdown during helper startup
kind: bug
status: in_progress
priority: 1
version: 14
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T10:11:45.609Z
  - kind: other
    url: https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_fork.c#L895-L949
    at: 2026-12-01T18:05:34.306Z
  - kind: other
    url: https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_proc.c#L4058-L4116
    at: 2026-12-01T18:05:34.309Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-30T10:10:30.020Z
updated_at: 2026-12-01T18:25:18.909Z
started_at: 2026-11-30T10:11:45.282Z
---
On the docs-only CLI 0.15.0 prep commit 6fee314a5, the parallel macOS pre-push suite reported one failure in test_git_process_group.py::test_a_stop_knows_git_launched_by_a_relative_path while 11,337 other tests passed. The exact isolated test passed in 0.77 s, and exact current product 996b8c10b passed full hosted verification. The retained helper PID proves launch reached the helper, while the timeout records no information about owned-group recognition, signal delivery, or remaining process state. Capture those phases before altering process ownership or timing.

## Notes

The exact isolated test passed in 0.77 s. All 20 diagnostic cases passed with first-pass ownership match, SIGKILL and immediate group disappearance. The full local pre-push retry at four workers then passed parallel, serial, 100 Chrome tests and 168 goldens, pushing release draft 6fee314a5. Root cause of the single earlier failure remains unclassified. Preserve exact ownership and timing until recurrence provides a recorded survivor and signal trace.

2026-11-30: Setup verification under parallel load saw the relative-path and unrelated-name shutdown tests time out. Both exact tests passed on the Setup candidate and an unchanged-code comparator; the full 26-test process-group file also passed in xdist on both. The setup branch changes neither Git process code nor these tests. Capture executable matching and signal PGIDs on recurrence before changing timeout behavior.

Native Setup exact b7b00651 normal push again saw the unrelated-program test fail at the owned-group disappearance check, before the unrelated process survival check. Isolated exact check passed in 2.70 s. Astra confirmed retained helper.pid and the failed assertion cannot distinguish matching, signal delivery, or delayed group exit because cleanup destroys process state. Next change should capture both stop passes, executable match and actual killpg result, plus bounded owned/unrelated process state before cleanup. Keep the intentionally unregistered spawn condition, production ownership logic, time bounds, and both assertions.

2026-12-01 traced shutdown failure at aa2069e82: both stop passes matched and confirmed the unreaped Git leader and both killpg(SIGKILL) calls succeeded. Five seconds later the Git leader had exited with SIGKILL, but the /bin/sh and sleep descendants were alive and still in the original group. This occurrence rules out missing ownership, missing signals, and zombie-only cleanup. The observed sequence is consistent with a fork crossing the kernel group-membership snapshots. Evaluate a bounded Darwin remedy that preserves group identity, and add a controlled regression before changing the production stop path.

Per-job private-session guardian feasibility. A bounded Darwin STOP-only prototype mitigates one modeled late leader fork. Its counterexamples leave a peer fork alive, or leave the leader stopped if identity becomes unreadable after STOP. Keep the prototype out of production. Astra reviewed a guardian in a separate group in the same private session, so the session ID pins the work group identity after the Git leader is reaped. A standalone macOS smoke reached a reaped SIGKILLed leader, live sibling-group guardian, still-reserved session ID, and objectively absent work group in 8.182 ms for one fixture. This was a feasibility observation, not a performance result. Validate guardian readiness/EOF, no extra waitable tool children or inherited handles, repeated late-helper cleanup, a durable group-absence predicate, and comparative overhead before proposing integration.

Single-bootstrap launch probe: five alternating pairs on a busy Mac. An isolated bootstrap forks a detached private-session guardian, then execs the original local command. Git --version showed a 63.3 ms median paired increase and one much larger outlier. gh --version showed mixed pair directions and high dispersion, so no speed change is established. The same design's focused delayed-helper proof passed on CPython 3.14.7 and 3.14.7t with GIL disabled. Keep it as an experiment. A production decision needs quiet paired measurements across Git and gh call classes plus stable exec-error and descriptor-lifetime contracts.

Expanded guardian falsification. The original experiment incorrectly tied cleanup to a diagnostics reader. A closed reader reproduced EPIPE and left the tool alive. The corrected experiment treats diagnostics as best effort and passed that case on both 3.14.7 builds. The private-session tests distinguished a zombie-only group (EPERM) from true absence (ESRCH), reaped the intermediate before tool exec, and killed a descendant born after the original leader was reaped. The fetch lock became available and a sibling survived. Five busy-host alternating Python launch pairs showed median paired increases of 74.1 ms startup and 79.9 ms end to end. These results justify the ownership design and rule out assuming zero launch cost. Retain the release hold until actual hard-exit, Git and gh behavior, cleanup ownership, and a cost-acceptable integration are independently verified.
