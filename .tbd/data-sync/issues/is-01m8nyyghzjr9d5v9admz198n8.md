---
type: is
id: is-01m8nyyghzjr9d5v9admz198n8
title: Fix a macOS Git process group that survives shutdown during helper startup
kind: bug
status: closed
priority: 1
version: 21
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
  - kind: issue
    url: https://github.com/jlevy/metabrowser/issues/1008
    title: Cloud handoff includes the reviewed shutdown patch
    at: 2026-12-02T02:12:03.498Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1010
    at: 2026-12-02T03:21:05.393Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46798216074
    title: Twenty paired Darwin shutdown workload timings
    at: 2026-12-02T03:27:44.994Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
review: null
created_at: 2026-11-30T10:10:30.020Z
updated_at: 2026-12-02T03:28:55.714Z
started_at: 2026-11-30T10:11:45.282Z
closed_at: 2026-12-02T03:28:55.713Z
close_reason: "Landed the reviewed shutdown ownership fix in PR #1010 after exact CI. The full 0.16 release performance comparison remains tracked in mb-a04b."
resolution: null
duplicate_of: null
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

2026-12-01 production candidate on codex/mb-dhfy-guardian-fix at 38d5abe8f2bf80f1475218ad12baef4109b34f82. macOS acquisition Git and gh now register a lifeline before spawning. A guardian in a sibling process group pins the private session through leader reaping and sweeps the work group until ESRCH or a bounded failure. Streaming exits use Darwin NOTE_EXIT independently of pipe EOF. A stale inherited FD reproduced accidental lifeline-writer inheritance on c3aa7a284. The final commit rejects the collision before exec with EBADF. Valid fetch lock descriptors still pass through.

Exact final macOS CPython 3.14.7 focused run: 117 passed, four legacy child-list registry cases skipped on Darwin. Includes real post-reap cancellation and hard exit, lock release, unrelated sibling survival, normal streaming with inherited pipes, timeout/cancellation and late abandonment with paused output, target exec errors, and the FD collision. CPython 3.13.7 passed the same inherited-pipe streaming driver. Ordinary commit hooks and strict production Pyright passed. The final py3-none-any wheel built, installed, reported its matching CLI version, exposed the route inventory and contained both guardian modules. Focused proof: /Volumes/spud-ext2/agent-evidence/mb-dhfy-guardian-fix-38d5abe8f. Wheel and scenario proof: /Volumes/spud-ext2/agent-evidence/mb-dhfy-production-review.

Six alternating busy-host pairs on c3aa7a284 measured a median paired increase of 17.54 ms for a local acquisition fetch and 166.62 ms for a sequence of three real GitHub API reads. Outliers varied with host load. The later change only rejects invalid inherited FD numbers; those timings belong to c3aa7a284. Repeat both scenarios on a quiet host to characterize user-visible cost. Full make verify for 38d5abe8f is queued, Linux/hosted verification and merge are pending. Keep this issue in progress.

The final documentation-only follow-up 86b29b59aa7c5e59332e6fc19b2f11383291527a updates the two CLI entry points to describe ownership correctly. AST comparison confirmed executable statements were unchanged. The exact installed wheel passed dependency checks and a real HTTP server stdin-close smoke (HTTP 200, exit 0). Independent technical clearance includes both lifecycle findings and the stale descriptor collision. Exact full verification, the per-request scenario timing repeat, and normal draft publication are queued.

Cloud production commit 3f6a251d796825ab27f4002c9eb9073cf5eeb023 matches the independently reviewed 11 file blobs. Draft PR #1010 excludes the timing workflow and passes all three Metabrowser guided-review route checks. Two Astra reviews cleared correctness and accepted the measured per-launch trade-off for this code, subject to the whole-release hard budgets. Hosted macOS run 46798216074 showed 20 paired samples with +42.07 ms median fresh fetch, +16.22 ms refetch, and +67.18 ms three sequential live gh reads (1.056x). PR CI 46801916503 is the exact hosted gate. Performance review: https://github.com/jlevy/metabrowser/pull/1010#pullrequestreview-6144275489
