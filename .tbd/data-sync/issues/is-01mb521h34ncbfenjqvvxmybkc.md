---
type: is
id: is-01mb521h34ncbfenjqvvxmybkc
title: "PR #1353 A1: Cover home.py::write_private_file_atomic flock in ~/.config NFS DirLock plan"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-5b14454c@spud10.local
labels: []
dependencies: []
parent_id: is-01mb51b5d80taf95rc8w6nfa3a
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:24:34.786Z
updated_at: 2026-12-31T03:41:33.231Z
started_at: 2026-12-31T03:26:34.499Z
closed_at: 2026-12-31T03:41:33.231Z
close_reason: "Fixed in commit 45faa0960ed95ca09ab1bd3ee8e9bf7c8bdcc91e on PR #1353; verified locally (make format, make lint-check, 56 pytest tests) and on CI run 52895009223 (ci-ok green)."
resolution: null
duplicate_of: null
---
Severity: High. PR #1353 Review A (https://github.com/jlevy/metabrowser/pull/1353#pullrequestreview-6569737225). Locations: docs/project/architecture/arch-sqlite.md:381-383,408-412; docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md:41-42,141-142,228-232,292-296. Both recent_targets.py and user_settings.py (which uses cache/locks.py::application_cache_lock) publish files via home.py::write_private_file_atomic, which takes directory and per-temp-file flock in _hold_temporary/_remove_if_unlocked.
