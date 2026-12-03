---
type: is
id: is-01m8pcdv26gh67f9rxq2dkg7k6
title: "Upstream fdu: observe a root around directories it cannot read"
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
created_at: 2026-11-30T14:06:03.845Z
updated_at: 2026-12-03T08:07:51.283Z
---
fdu 0.6.0's observed open fails outright (FilesystemError, errno None) when any directory under the root is unreadable, in scope or pruned; the Metabrowser adapter then reopens unobserved, so no live change anywhere in the root is delivered. Metabrowser's Python provider now (mb-k5o7, layer 4h) watches every readable directory around unreadable ones and reports each as a permission issue. fdu needs the same: install watches around refused directories and report them, rather than failing the open. Related to F3 (degrade observation) in mb-xd56, but F3 only covers degrading, not observing around the refusal. Gates the fdu expected difference for test_provider_observes_live_changes_beside_an_unreadable_directory.
