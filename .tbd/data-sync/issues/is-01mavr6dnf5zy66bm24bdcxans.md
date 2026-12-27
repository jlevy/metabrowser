---
type: is
id: is-01mavr6dnf5zy66bm24bdcxans
title: Snapshot ServedPulls.git_dir on PullView to eliminate pull_answer off-loop race
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-27T12:39:19.470Z
updated_at: 2026-12-27T12:39:19.470Z
---
Pre-existing race on main exposed by test_golden_a_checkouts_pull_requests in admitted-git (2.43.7, 2/2): sidekick.py:pull_refresh_handler captures view = pull_view(host, ...) on the event loop right after start_refresh schedules _pull_job, then runs await asyncio.to_thread(pull_answer, view). Because PullView does not snapshot host.pulls.git_dir (or published), yielding to the event loop lets _pull_job attach an already-cached store (served.bind) before the worker thread reaches pull_route.py:636 and :666, causing the 202 response envelope to report comparison/comparison_route instead of no_store — and risking a torn read between lines 636 and 666. Structural fix: snapshot git_dir (and audit sibling mutable fields on ServedPulls read inside pull_answer/other off-loop envelope builders) on PullView before entering asyncio.to_thread.
