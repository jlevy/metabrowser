---
type: is
id: is-01maxf2v1qxzc6yk2pf86wk9x8
title: "Cut minor releases: metab CLI v0.19.0 and macOS app macos-v0.2.0"
kind: task
status: closed
priority: 1
version: 3
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-28T04:38:33.782Z
updated_at: 2026-12-28T06:09:05.728Z
started_at: 2026-12-28T04:38:46.186Z
closed_at: 2026-12-28T06:09:05.728Z
close_reason: "Published both minor releases end-to-end and verified locally: (1) CLI v0.19.0 (PR #1272, commit ccac8a0641ebb03dfc0d5e24c3a0bcecc60b7fff, PyPI wheel sha256 de91e3292fdf0a9eae666ece65a04f46300326b9860a590285f51d4114b693b1, sdist sha256 519aa4507de9e430a416ec89a2289fe2549212d00863c5d7b85d11094aa912a8, GitHub Latest release v0.19.0, isolated PyPI --help/--version/doctor smoke tests passed); (2) macOS app macos-v0.2.0 (PR #1273, commit 0ad67505acb24d498d3d1ada94d3a1bf0cb4cf24, MetabRequirement.isReleased=true against published metab 0.19.0, macos-release.yml run 52235316580 green, Metabrowser-0.2.0-arm64.dmg sha256 30adec777c67b46fdab773e255b84a6e2c5305a95a1ed6cad178da2e32839071, attested via actions/attest-build-provenance, make macos-check-release passed on draft and published with --latest=false); (3) PR #1274 fixed stale --doctor -> doctor probes in publish.yml and release-rehearsal.yml with a Click parser invariant test (main CI green); (4) installed published metab 0.19.0 and /Applications/Metabrowser.app 0.2.0 (7567 · 0ad6750)."
resolution: null
duplicate_of: null
---
End-to-end pre-release verification, changelog/notes assembly, PyPI publication for v0.19.0, GitHub releases, macOS app 0.2.0 release (with MetabRequirement.isReleased = true against published metab 0.19.0), and local reinstall.
