---
type: is
id: is-01mb55f2xrsnyvvgp5qe1ab5en
title: "Notarized macOS app publishing (macos-v0.3.0): signing hardening, GitHub/Apple setup, and CI release"
kind: epic
status: open
priority: 1
version: 19
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1357
    at: 2026-12-31T05:28:21.118Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1370
    at: 2026-12-31T17:42:16.959Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1376
    at: 2026-12-31T17:42:18.390Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1377
    at: 2026-12-31T17:42:19.615Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1378
    at: 2026-12-31T17:42:20.708Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1381
    at: 2026-12-31T17:42:21.702Z
labels:
  - linear
  - Improvement
dependencies: []
child_order_hints:
  - is-01mb55g2bnq26sf6g0dw427ypf
  - is-01mb55g444zp693wm2ydg21rxh
  - is-01mb55g6fv8mndwbxvsyjv6ytc
  - is-01mb55g8m7me9kv10e0zkwq9ew
  - is-01mb55ga8hj3200yjawed2rbxf
  - is-01m9c2gk9mpzvqm4pj429c3e3r
  - is-01m7k2x14rvw39nm958bfcwv67
  - is-01m7k5rvkfvf6ps5pn7g5d6rt0
  - is-01mb6j620za979vgh1kc0y9nsd
created_at: 2026-12-31T04:24:24.736Z
updated_at: 2026-12-31T17:52:51.879Z
extensions:
  linear:
    id: fd50deb7-86af-4ff0-95f5-061200f3b372
    linked_at: 2026-12-31T04:27:05.107Z
---
End-to-end notarized macOS app distribution for macos-v0.3.0 under docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md. Covers GitHub O5 repository protections and O4 macos-release environment rules, macOS release script hardening (ephemeral CI keychain auto-lock race, login-keychain doctor lookup, ONLINE=1 API-key preflight, DMG zlib-level measurement), owner O1-O4 Apple Developer setup and untagged local signing rehearsal, flipping MACOS_RELEASE_SIGNING_MODE=notarized for macos-v0.3.0, and post-release CI/cask follow-ups (mb-eoez, mb-epgm, O6 Homebrew tap).
