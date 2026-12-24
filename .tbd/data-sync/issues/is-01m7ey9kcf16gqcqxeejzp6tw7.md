---
type: is
id: is-01m7ey9kcf16gqcqxeejzp6tw7
title: CLI accepts options it then ignores
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/done/plan-2026-11-14-documentation-from-first-principles.md
labels: []
dependencies: []
parent_id: is-01m7ey9fq9v53mp3c974mg2d89
review: null
created_at: 2026-11-15T06:28:41.998Z
updated_at: 2026-12-24T01:52:19.186Z
closed_at: 2026-12-24T01:52:19.186Z
close_reason: "Resolved by subcommand CLI redesign (PRs #1169, #1170 -> main c812c28); each subcommand declares only its valid options and text-only commands reject --json"
resolution: null
duplicate_of: null
---
--log-level is accepted with --diff and ignored; --zone and --project are accepted without --gcp and ignored; --ssh-options is ignored with --gcp. Refuse or apply them.
