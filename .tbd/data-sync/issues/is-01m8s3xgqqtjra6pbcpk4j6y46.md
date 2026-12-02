---
type: is
id: is-01m8s3xgqqtjra6pbcpk4j6y46
title: Preserve macOS Git shutdown ownership when Apple tool lookup fails
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
created_at: 2026-12-01T15:35:03.670Z
updated_at: 2026-12-01T15:35:03.670Z
---
A controlled Apple Git shim test forced the bounded xcrun lookup to return no tool. The launch recorded only /usr/bin/git. The shim execed the selected developer Git, and both stop passes skipped the now-unrecognized unregistered group. The Git leader and its helpers remained alive. Capture the lookup result in any natural Apple fixture recurrence. Evaluate a durable ownership identity that can survive shim handover even when discovery fails, while preserving the normal Git path and the unrelated-child guard. This is distinct from the confirmed live descendants after successful killpg in mb-dhfy.
