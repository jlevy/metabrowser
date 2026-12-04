---
type: is
id: is-01m8z21dggyxv1pfh3x1n1vwr2
title: Refresh origin-backed revision lists when opened and show shared operation state
kind: bug
status: in_progress
priority: 2
version: 9
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T00:17:19.289Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8z718917xseqhk72184g3n8
  - is-01m8z9rp1vgehzde590jtczztp
hold: null
hold_until: null
created_at: 2026-12-03T22:57:40.879Z
updated_at: 2026-12-04T01:12:43.322Z
started_at: 2026-12-03T22:58:01.623Z
---
Entering the Files chooser's origin-backed Tags or Remotes list must request real asynchronous fresh origin data, deduplicate in-flight work, preserve cached rows and polling bounds, and use shared progress/failure UI with compact timestamp freshness instead of the normal ready-state explanatory paragraph. Preserve local/mirror ref/filter and typed failure/cancellation behavior; cover the exact production controller with focused browserless sessions and goldens. Separate from CLI 0.17.0 release verification.

## Notes

PR: https://github.com/jlevy/metabrowser/pull/1066 (unmerged).
Current complete generated PR head: 234a2eebb75ba15fe313a36520e07b005c4f2112.
Current source tree: dca252a1845dbc9057f2ef27cd283514b6a3baa1, exactly matching the hosted tested-tree.txt.
Final-head standard PR CI: https://github.com/jlevy/metabrowser/actions/runs/47239630880 (queued). It registered within the agreed ten-minute dispatch window without a close/reopen recovery or a new commit. Prior run https://github.com/jlevy/metabrowser/actions/runs/47237063783 failed on the now-corrected mirror address disclosure, reader-message wording, and two missed Markdown transcripts; it is not qualification evidence for this head.
Exact-tree full make verify: https://github.com/jlevy/metabrowser/actions/runs/47238576787 (running), diagnostic driver 401224dc8d35f49b3b46f88651ee7e042ff9b396. It generates the real fixtures and complete refs transcript set from candidate 7d3028e84b9407bb190df3091740c050332293c9 before verifying the resulting tree.
Generated artifact 15790835865: zip SHA256 0d463340e2cdcf25ff93ef7e2b8f477c53e65e5ce393fc0093165f6d9f46e391; all five member checksums verified. Seven generated files changed, limited to mirror address null, intended mirror origin metadata, and the plain failure message.
Review B: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181084274.
B1 tracked as mb-bsj5; B2 tracked as mb-26hp; review parent mb-s6ch.
Local evidence at this runtime head: five deterministic read-boundary/quiet-promotion tests pass; all 14 source-controller golden commands pass; exact parity checker passes (96 covered routes, 5 exempt, 20 kinds, 369 functional aspects); Ruff/Biome and changed production-route/quiet-test type checks pass.
The final privacy correction passes the strict served-mirror privacy test and all 39 reader-message tests; strict and legacy TypeScript pass. Before-fix replay confirms all four B1 cases fail on the asserted 10d50679 baseline route and the B2 assertion fails on its exact baseline JavaScript.
Independent exact-head Astra follow-up confirms B1/B2 resolved. Metabrowser validates all 8 published guide steps and all 18 reference occurrences as ready, with no authoring warnings.
Marked review B dispositions at the final head: https://github.com/jlevy/metabrowser/pull/1066#issuecomment-7397296112 . B1 and B2 are fixed and independently confirmed; the task and review parent remain open pending exact-head CI/full verification. No merge is authorized for this agent.
