---
type: is
id: is-01mappv7gc272shfyqtxyqdfy0
title: Cache schema mismatch and seamless refetch recovery workflows
kind: epic
status: open
priority: 1
version: 34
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
  - is-01maqh82nj1r0kczb2aynv12tg
  - is-01maqh83332axdt6g4awkq96w7
  - is-01maqh83gq64dgrenmkx90dy4p
  - is-01maqh83ydbmq9gynda1ce3j44
  - is-01maqhh60xxjmf5gzd7c78n978
  - is-01maqnmb8n8vcwz9fhgsk36kvn
  - is-01maqxby8wyybzf0jrek88dnds
  - is-01maqxbynb659gdyazsghnx7h7
  - is-01maqxbz21d8qqcgpkj081j2zc
  - is-01maqyr2zkth83hkqdkjag47r7
  - is-01mar2m0ny20yv7bq47a4tdpnw
  - is-01mar2m1bkkscyjhfads8vea23
  - is-01mar2m1yy4k8myr4navq69qkg
  - is-01marck97e648sf4bw56ak4x79
  - is-01marck9v202z003j429cw9xr2
  - is-01marckafvttfy295a5zs2dm9q
  - is-01marckb3bg46d0xc1jfe3gmxh
  - is-01marckbnksb1s8c5vtb72gwn1
  - is-01marckc712ycjk3qfpge4y0ej
  - is-01marfj8h3knyen1a3hhpq10dj
  - is-01marfj967da4p1wz8r8f8m062
created_at: 2026-12-25T13:39:31.979Z
updated_at: 2026-12-26T06:10:47.623Z
---
Track immediate UI honesty/layout fixes and the systematic specification and implementation of cache format mismatch isolation and seamless automatic refetch across Metabrowser.

## Notes

Root cause observed 2026-12-25 in live event log events-20261225T132345Z-p4947-000.jsonl: concurrent newer build wrote catalog schema 9 into shared cache while this branch reads up to schema 8, producing newer_cache across repo_metadata, contributors, pull_list, pull_record, and pull_files. Immediate UI fix implemented on mb-qh1j (Stack #1230 layer 3). Remaining: design spec (mb-3wyd), seamless refetch + multi-version cache isolation (mb-9oao), and full loading-honesty audit (mb-bpx2).


Status, 2026-12-25 20:30 UTC.

Merged to main, CI green at b58ec20d4:
- https://github.com/jlevy/metabrowser/pull/1228 (mb-svt7), https://github.com/jlevy/metabrowser/pull/1229 (mb-1wly), https://github.com/jlevy/metabrowser/pull/1231 (mb-qh1j, one Reset saved data for every view)
- https://github.com/jlevy/metabrowser/pull/1233 (mb-bpx2, mb-4yq3, mb-erj9, mb-oy3b: loading placeholders only while work is in flight)
- https://github.com/jlevy/metabrowser/pull/1234 (mb-ozr1: test race that turned main red)

Not merged:
- https://github.com/jlevy/metabrowser/pull/1235 (mb-e3uu): on hold for a technical ruling; see that bead.
- Cache isolation Phase 1 and the carry-over of older saved data (mb-al2p, mb-ktdy): draft https://github.com/jlevy/metabrowser/pull/1236 holds the committed half; see those beads.

Not started: mb-tqjx, mb-g4x2, mb-f6f6, mb-6f7f, mb-mt16, mb-yy3a, mb-bt1x, mb-2pyo.
Decisions for the maintainer: mb-h6kq, mb-kju1.
Lesson: three wrong conclusions in mb-e3uu came from test stubs that answer unlike the server. Claims about behaviour now have to say whether they were seen in a rig, against the real server, or in a real browser.
