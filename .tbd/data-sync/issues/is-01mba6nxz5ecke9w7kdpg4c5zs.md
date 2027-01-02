---
type: is
id: is-01mba6nxz5ecke9w7kdpg4c5zs
title: "Decision: /raw Content-Encoding passthrough under --untrusted and ?raw=1 / &download=1 query flags"
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels:
  - decision
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:49.796Z
updated_at: 2027-01-02T08:04:56.680Z
---
Tentative choice implemented in Phase 1: generalize /raw passthrough to codecs declaring an HTTP Content-Encoding token (gzip, zstd) when advertised in Accept-Encoding, matching existing gzip behavior; expose unmodified on-disk bytes via ?raw=1 and attachment download via &download=1. Alternative: disable passthrough under --untrusted (forcing server-side decompression bounds on every /raw read) or spell the flag ?compressed=1. Accountable decider: Joshua Levy. Review after Phase 1.

## Notes

Tightened security default approved in PR #1463 review round 1 (A5 + C2): disable /raw Content-Encoding: zstd passthrough (RFC 9659 8 MiB browser window cap) and disable /raw Content-Encoding passthrough (gzip) under --untrusted so untrusted files always go through server-side decompression bounds and validation. Keep gzip passthrough only in trusted mode (and only within ARTIFACT_MAX_COMPRESSED_BYTES) when accepted, and keep ?raw=1&download=1 returning exact unmodified on-disk bytes exempted from outer TimedGZipMiddleware (A8).
