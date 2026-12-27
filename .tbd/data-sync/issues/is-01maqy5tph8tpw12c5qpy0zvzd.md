---
type: is
id: is-01maqy5tph8tpw12c5qpy0zvzd
title: Tidy the provider store tests and wording after review
kind: task
status: closed
priority: 3
version: 6
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjc20vbekjgag0p1wmgm
hold: null
hold_until: null
review: null
created_at: 2026-12-26T01:06:53.776Z
updated_at: 2026-12-27T16:05:44.623Z
started_at: 2026-12-26T01:07:52.081Z
closed_at: 2026-12-27T16:05:44.623Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
From the second review of https://github.com/jlevy/metabrowser/pull/1236; none affects readers. (1) Ten new tests in tests/test_local_sqlite_wal.py and tests/test_github_provider_seed.py fail as root, because SQLite as root calls fchown on each -wal and -shm it opens and snapshot() in tests/provider_store_support.py compares status times: skip those cases as root, and except that call where the plan says a read writes nothing. (2) provider_seed._of_candidate and the plan justify giving up on a candidate with 'has no owner at work', but a stalled live writer is given up on too: correct the sentence. (3) No test notices the source being opened writable: carry from an earlier store whose files are mode 0400.

## Notes

2026-12-26: done in local commits 202935711, d421f2942 and 7fa55dd9b on work/cache-tidy, not pushed; independent review running. Its PR follows https://github.com/jlevy/metabrowser/pull/1237.
