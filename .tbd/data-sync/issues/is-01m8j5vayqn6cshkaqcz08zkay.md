---
type: is
id: is-01m8j5vayqn6cshkaqcz08zkay
title: Diagnose intermittent catalog checkpoint loss in admitted-Git prefetch golden
kind: bug
status: open
priority: 1
version: 3
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46196842509/job/141139931550
    at: 2026-11-28T22:54:32.140Z
labels: []
dependencies: []
created_at: 2026-11-28T22:54:08.342Z
updated_at: 2026-11-28T23:01:14.761Z
---
Existing upstream main 1ae2a3f28 CI job 141139931550 recorded an OPEN catalog fetch where the budgeted-prefetch golden required UPDATED after advancing the clock. Catalog queries are serialized and the test already canonicalizes the independent status scan. Keep the assertion. Verify the matching persisted checkpoint after the first refresh and capture the complete delta transcript. A transient SQLite busy read is plausible, since the catalog reader collapses SQLite errors and missing rows, but is unconfirmed.

## Notes

2026-11-28, local Git 2.56.1 on macOS: the same isolated offline prefetch golden passed in 16.34 seconds with the test cache reserve set to 32 MB. The Linux CI observation has not been reproduced locally.
