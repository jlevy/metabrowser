---
type: is
id: is-01mba6nxz5ecke9w7kdpg4c5zs
title: "Decision: /raw Content-Encoding passthrough under --untrusted and ?raw=1 / &download=1 query flags"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels:
  - decision
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:49.796Z
updated_at: 2027-01-02T03:21:49.796Z
---
Tentative choice implemented in Phase 1: generalize /raw passthrough to codecs declaring an HTTP Content-Encoding token (gzip, zstd) when advertised in Accept-Encoding, matching existing gzip behavior; expose unmodified on-disk bytes via ?raw=1 and attachment download via &download=1. Alternative: disable passthrough under --untrusted (forcing server-side decompression bounds on every /raw read) or spell the flag ?compressed=1. Accountable decider: Joshua Levy. Review after Phase 1.
