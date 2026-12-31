---
type: is
id: is-01mb52az80g54agqevddjvm2bq
title: "Spec: macOS first-run CLI setup, five-tab Settings redesign, and bidirectional compatibility"
kind: epic
status: closed
priority: 2
version: 18
spec_path: docs/project/specs/active/plan-2026-12-30-macos-first-run-and-settings-redesign.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1359
    at: 2026-12-31T05:51:45.644Z
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01mb52bh82d13bck2gtzaz7aws
  - is-01mb52bk4qx2sh62msnbmcwe1w
  - is-01mb52by50p0maafrdmcrnj7jx
  - is-01mb52bzcakq6x0975zfvmtk4p
  - is-01mb52c7bc6hj4sy4kcnzntpy7
  - is-01mb52cpf2ngsywbmerexkey9q
  - is-01mb5axgqkthn145pcaas5bbfc
  - is-01mb5axknevrgjpyzq1e736ggv
  - is-01mb5axn6jcy2qwbedz5k4vwqk
  - is-01mb5axpq7dw4pw8ahet1v18hp
  - is-01mb5btfeftqvvf92mwjk30kyn
  - is-01mb5btkpnsmvafmy5zw4a9zgn
  - is-01mb5ehp3kw1ahxph5qmwteq8e
  - is-01mb5er6m7eb36n6rnfafm6f9n
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:29:44.190Z
updated_at: 2026-12-31T07:20:45.415Z
started_at: 2026-12-31T03:30:43.882Z
closed_at: 2026-12-31T07:20:45.415Z
close_reason: "Merged PR #1359 into main as 89a19a6d28cced2f913ea1d120924081821c8c52 with 17/17 CI checks green (including ci-ok and macOS app/macOS 26); all child beads closed and /Applications/Metabrowser.app replaced with build 7877."
resolution: null
duplicate_of: null
---
Streamline macOS first-run CLI setup with a non-modal startup onboarding prompt, redesign Settings into five focused tabs (CLI Setup, General, Folders, Plugins, Check Setup) with copyable uv/metab/agent instructions, add symmetric CLI-to-app MINIMUM_MACOS_APP_VERSION compatibility checks, and align README and user docs.
