---
type: is
id: is-01mappv7gc272shfyqtxyqdfy0
title: Cache schema mismatch and seamless refetch recovery workflows
kind: epic
status: open
priority: 1
version: 11
labels: []
dependencies: []
child_order_hints:
  - is-01mappvesrn8fk0h4ajhcs7nb4
  - is-01mappvhtynwrbzqhjn1kw2nwr
  - is-01mappvjc20vbekjgag0p1wmgm
  - is-01mappvjykq0yf1sgjxap80h0n
  - is-01maq0tn90kcf82yk23n6j4qmm
  - is-01maq0tpcqsezwckv3kzcyvyvr
  - is-01maq0tqhb983w5axv8b3p7y71
  - is-01maq7cchh2kjdgqjwqh8etms6
  - is-01maq9t4gnrqefnx1xsce58xn4
created_at: 2026-12-25T13:39:31.979Z
updated_at: 2026-12-25T19:10:59.093Z
---
Track immediate UI honesty/layout fixes and the systematic specification and implementation of cache format mismatch isolation and seamless automatic refetch across Metabrowser.

## Notes

Root cause observed 2026-12-25 in live event log events-20261225T132345Z-p4947-000.jsonl: concurrent newer build wrote catalog schema 9 into shared cache while this branch reads up to schema 8, producing newer_cache across repo_metadata, contributors, pull_list, pull_record, and pull_files. Immediate UI fix implemented on mb-qh1j (Stack #1230 layer 3). Remaining: design spec (mb-3wyd), seamless refetch + multi-version cache isolation (mb-9oao), and full loading-honesty audit (mb-bpx2).
