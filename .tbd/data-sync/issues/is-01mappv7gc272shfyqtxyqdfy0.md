---
type: is
id: is-01mappv7gc272shfyqtxyqdfy0
title: Cache schema mismatch and seamless refetch recovery workflows
kind: epic
status: open
priority: 1
version: 91
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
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
  - is-01masdyy48n9sfsvgnm3f87rz5
  - is-01masf1hd06dvjcb47tpcsg85a
  - is-01masfxn8dff62bkny6ap8w33x
  - is-01masfxnqq7bhv6df0qkc594f6
  - is-01masgpfebs4hecb5dcy2evymx
  - is-01masm5f42emd22j6e6rqfyanf
  - is-01masmanwve3jv6hv8q3n3wk1r
  - is-01masmyhk8ge97bx4xwbh72d47
  - is-01masq4kcjahgx210h0vacfxrh
  - is-01masqm09gx6hfr9eycc62n1w9
  - is-01masqm0nda764nx8j0dwyg7vp
  - is-01masqm10wwrpgxkx3hrmezd8q
  - is-01masrchx59db2sbhss5gxpz5m
  - is-01mavs48h8xn56a5mxmd6gyge5
  - is-01mavxb2tn242zkmg79j8z65a4
  - is-01mavxb3h8t46680b1phtr9rrq
  - is-01mahg5jdjevkfs5a8v9s985s6
created_at: 2026-12-25T13:39:31.979Z
updated_at: 2026-12-27T15:41:42.468Z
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

Upgrade check, 2026-12-26: saved data survives 19312d51b and v0.18.0 to 05df6ab6b with real builds, 20 kill trials, and the pre-Issues build beside the new one. Its two faults are mb-uuta and mb-hb77.

My stack, on top of the offline work stack (both in GitHub stack 1245, whose lower part ends at https://github.com/jlevy/metabrowser/pull/1244). In order:
1. https://github.com/jlevy/metabrowser/pull/1251: mb-uuta, mb-hb77, mb-t9vc
2. https://github.com/jlevy/metabrowser/pull/1254: what https://github.com/jlevy/metabrowser/pull/1239 did on main, on that stack's shared poller; mb-ybwq
3. https://github.com/jlevy/metabrowser/pull/1255: mb-3llw, mb-bjsp, mb-c6vy, mb-q43d, mb-eq1c, mb-2ry6, mb-u5nu
4. https://github.com/jlevy/metabrowser/pull/1256: mb-4esl, mb-x286, mb-9d6t
5. https://github.com/jlevy/metabrowser/pull/1257: mb-52ra

The offline work stack was brought up to date with main (8737b7963) by its own session on 2026-12-27, new top 9606544ae. Layers 1 to 5 were rebased onto it the same day; tips before that are local backup/l1-round3 to l5-round3. That stack now holds https://github.com/jlevy/metabrowser/pull/1239 in its own form, so layer 2 is only what differs: six of its tests fail on that stack alone. In layer 3 the check for Work offline in the Issues routes was dropped, as mb-ggdp does it below, and the rail keeps an unread Development section although main now leaves empty ones out. Still open in that stack: mb-wg79.

Record of the work before the stack: https://github.com/jlevy/metabrowser/pull/1246 (closed 2026-12-26, all of it is in layer 1) and local work/* branches. mb-xums and mb-ejjm are paused (local work/refresh-3).
Reviews through the tbd workflow (mb-vsbi), done 2026-12-26: a senior review of every layer, a correctness review of all but layer 2, one assessment of the whole stack, and a follow-up of layers 4 and 5. No Blocker or High. Every finding is fixed or has a bead; the dispositions are on the pull requests. All five are marked ready for review.

STATE 2026-12-27 13:20 UTC: the offline work stack is merged into main (0da69c9df), and this stack sits directly on main. Another session moved the five branches there at 12:53 UTC; heads 1 2c2cbee55, 2 dd1d0d534, 3 663ea7afc, 4 ca01002d3, 5 7c6ce34c1, the same files as my own rebase. CI is green on pull requests 1251, 1254, 1255, 1256; 1257 failed only on the known flake mb-lokp (status_scan_at in cli-github-pulls) and needs a new push to run again. A second review round is on 1251 (C1-C3), 1254 (B1-B6) and 1255 (C1-C7), none of it fixed or claimed yet. The three High findings on 1254 were read against main: main has the same code paths, so this stack did not bring them. Open question to the owner: which session fixes the findings, so that two do not push to the same branches. The descriptions still name the offline work stack as their base (1251 C3).
