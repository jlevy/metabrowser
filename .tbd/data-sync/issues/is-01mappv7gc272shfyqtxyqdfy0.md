---
type: is
id: is-01mappv7gc272shfyqtxyqdfy0
title: Cache schema mismatch and seamless refetch recovery workflows
kind: epic
status: open
priority: 1
version: 64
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
  - is-01marhna8v6m9y0eb8bvy86qh6
  - is-01marhnaw3x8grna5j5hyzmrv8
  - is-01marhnbfs20nv44ftwygxxwe5
  - is-01marrarkvfxtsj409aw9ek5yr
  - is-01marras7rmvhxz6fr1k0qrabd
  - is-01marsx2kzcbrtf1ajftnasfd9
  - is-01marsx355mdeb0kxcgee292aw
  - is-01marsx3sbmg27cmp9sn4dh5c6
  - is-01marsx4d12vvsw17d10wn7f55
  - is-01mas1s4s3p91znmny67v83v6j
  - is-01mas1s5darfgh224vss9ed4qr
  - is-01mas1s610gjpb0qbg9w3d9dyc
  - is-01mas1s6n9yxt8180vv3kv3m43
  - is-01mas897k39c7tk3hbnyv6w4wp
  - is-01mas92rz3rmxm97wk3s802htr
  - is-01mas92vr1k0kn9kw6p1zhbjy7
  - is-01masbbcynmpzexzk3vhjj81g6
  - is-01masbbddeva80p6p2tht0njyk
  - is-01masbbdwdjw4jydybvpavdzcq
  - is-01masbbed7gkvtr2533anapwjz
  - is-01mascjcgvvp7z5qdhg2rb9rx3
  - is-01masd8140gpth3kdcetpm48b9
  - is-01masdwbt7nsryzz9pmf6gqyhe
created_at: 2026-12-25T13:39:31.979Z
updated_at: 2026-12-26T15:00:35.271Z
---
Track immediate UI honesty/layout fixes and the systematic specification and implementation of cache format mismatch isolation and seamless automatic refetch across Metabrowser.

## Notes

Status, 2026-12-26.

Merged to main:
- Stack: https://github.com/jlevy/metabrowser/pull/1228 (mb-svt7), https://github.com/jlevy/metabrowser/pull/1229 (mb-1wly), https://github.com/jlevy/metabrowser/pull/1231 (mb-qh1j)
- https://github.com/jlevy/metabrowser/pull/1233 (mb-bpx2, mb-4yq3, mb-erj9, mb-oy3b), https://github.com/jlevy/metabrowser/pull/1234 (mb-ozr1), https://github.com/jlevy/metabrowser/pull/1235 (mb-e3uu)
- https://github.com/jlevy/metabrowser/pull/1236 (mb-al2p, mb-ktdy, mb-3wyd: each saved-data format in a store of its own, with carry-over)

- https://github.com/jlevy/metabrowser/pull/1237 (mb-re7w, mb-fonb, mb-1bv2, mb-alfm, mb-qker, part of mb-daji), merged as 05df6ab6b on top of the GitHub Issues stack
- https://github.com/jlevy/metabrowser/pull/1239 (mb-jphr, mb-mt16, mb-euc2, mb-v1ei), merged as b9ddfc5f0

Waiting on the owner: whether saved data of a format unused for 30 days is deleted (mb-kju1, T4 and T5); mb-g4x2 and mb-tqjx are held for that answer. Decisions to review: mb-h6kq, mb-kju1, mb-alfm.

In progress, 2026-12-26:
- work/refresh-3 (local): mb-xums, mb-ejjm, found in the review of 1239
- work/cache-tidy-2 (local): mb-9d6t, mb-x286, mb-4esl; second review found one must-fix; lands after the two page branches below
- work/pool-close-2 (local, on cache-tidy-2): mb-52ra
- https://github.com/jlevy/metabrowser/pull/1246, draft, in review: mb-uuta, mb-hb77
- work/issues-refresh (local): mb-3llw, mb-bjsp, mb-c6vy, mb-q43d

Upgrade check, 2026-12-26: saved data survives 19312d51b and v0.18.0 to 05df6ab6b with real builds, 20 kill trials, and the pre-Issues build beside the new one. Its two faults are mb-uuta and mb-hb77.

Plan from the owner, 2026-12-26: this work becomes a formal stack on top of the offline work stack (GitHub stack 1245, top https://github.com/jlevy/metabrowser/pull/1244). Layers, bottom to top:
1. claude/fixes-1-filtered-pulls: mb-uuta, mb-hb77, mb-t9vc; draft https://github.com/jlevy/metabrowser/pull/1251, linked in stack 1245
2. claude/fixes-2-refresh-retry: what https://github.com/jlevy/metabrowser/pull/1239 did on main, rebuilt on that stack's shared poller; mb-ybwq
3. claude/fixes-3-issues-pages: mb-3llw, mb-bjsp, mb-c6vy, mb-q43d
4. claude/fixes-4-saved-data-in-use: mb-9d6t, mb-x286, mb-4esl
5. claude/fixes-5-pool-close: mb-52ra
The earlier branches stay as the record: https://github.com/jlevy/metabrowser/pull/1246 and local work/issues-refresh, work/cache-tidy-2, work/pool-close-2. The offline stack's own branches are not touched. It lacks 1239, so bringing it up to date with main meets 40 conflicts in plugin-sdk-views.js; layer 2 works out that resolution.
