---
type: is
id: is-01m8r5pz39apc2mwep3x1wmt3w
title: Make the rolling prefetch lane test assert the scheduled work
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
created_at: 2026-12-01T06:47:11.714Z
updated_at: 2026-12-01T06:47:11.714Z
---
After prefetch stack #993/#994/#996 landed at 27725857e, main CI 46590343116 failed the free-threaded slow-store-list test. Astra found a known test ordering race: starting request 6 releases held request 1, but 5 can still be in independent worker preflight, so the test may see valid completion order 6,1,5 despite correct rolling progress. The assertion requires request 1 to finish last without establishing that ordering. Make the fixture test its actual fairness contract with event-based synchronization, retaining a failure if the lane blocks on the slow request. Leave production scheduling unchanged.
