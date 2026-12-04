---
type: is
id: is-01m8z21dggyxv1pfh3x1n1vwr2
title: Refresh origin-backed revision lists when opened and show shared operation state
kind: bug
status: closed
priority: 2
version: 15
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T00:17:19.289Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47239630880
    at: 2026-12-04T01:38:29.471Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47238576787
    at: 2026-12-04T01:38:29.472Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/65ea80cf3373a70337046cc2d6d02d1064650d2f
    at: 2026-12-04T04:04:43.610Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8z718917xseqhk72184g3n8
  - is-01m8z9rp1vgehzde590jtczztp
  - is-01m8zbj32frvkkkwcxp4r651t9
  - is-01m8zf9ezhpffbfqbya747g6rx
hold: null
hold_until: null
review: null
created_at: 2026-12-03T22:57:40.879Z
updated_at: 2026-12-04T04:04:45.837Z
started_at: 2026-12-03T22:58:01.623Z
closed_at: 2026-12-04T04:04:45.837Z
close_reason: "Merged #1066 at verified exact tree after all tbd review and pre-merge CI gates passed"
resolution: null
duplicate_of: null
---
Entering the Files chooser's origin-backed Tags or Remotes list must request real asynchronous fresh origin data, deduplicate in-flight work, preserve cached rows and polling bounds, and use shared progress/failure UI with compact timestamp freshness instead of the normal ready-state explanatory paragraph. Preserve local/mirror ref/filter and typed failure/cancellation behavior; cover the exact production controller with focused browserless sessions and goldens. Separate from CLI 0.17.0 release verification.

## Notes

PR https://github.com/jlevy/metabrowser/pull/1066 remains open and unmerged.
Final reviewed head 234a2eebb75ba15fe313a36520e07b005c4f2112; Git tree dca252a1845dbc9057f2ef27cd283514b6a3baa1. Source and guide pins are intact; working tree is clean.
Independent blockers:
1. CI teardown cancellation, mb-yge9: https://github.com/jlevy/metabrowser/actions/runs/47239630880 attempts 1 and 2. Every scenario passed (57 golden files/440 commands and 35 serial tests per attempt); both logs finished at runner Cleaning up orphan processes, then the configured 5m cap cancelled the job. ci-ok correctly failed. Matching green main 47235013476 ran the identical process-group test blob and took longer in tests, yet finished cleanup. One focused retry was accepted (HTTP 201); no third retry, cap change, or workflow change was made.
2. Locked DOMPurify advisory, mb-eb0l (owned by coordinator): exact-tree full make verify https://github.com/jlevy/metabrowser/actions/runs/47238576787 actually failed at 01:31:24 UTC in devtools/npm_audit.sh on DOMPurify <3.5.0, high severity GHSA-hrxw-jjj6-2g2j. Locked version is 3.4.18. Coordinator confirmed first patched 3.5.0 publication 2026-11-22T14:32:04.961Z, so the strict 14-day floor opens 2026-12-06T14:32:04.961Z. No dependency change or exception was made.
Before the actual audit failure, full lint/parity passed; parallel tests: 11501 passed, 84 skipped, 1 xfailed; serial: 85 passed, 1 skipped; Chrome: 104 passed; all 171 golden files/1266 commands passed. Python audit and the subsequent build target were not reached. Full-gate attestation says prepare=success, verify=failure; there is no post-success verified-tree snapshot or passing make verify claim.
Full-gate artifact 15791924508 ZIP SHA256 ce2f26d9fcdd8dc5540f7f2fb4270e1bcf28cf499cd94e6b6c3da676b5a1d47d verified; all listed member checksum entries pass. Its tested-tree.txt equals the final PR tree. Generated artifact 15790835865 ZIP SHA256 0d463340e2cdcf25ff93ef7e2b8f477c53e65e5ce393fc0093165f6d9f46e391 also verified.
Review B dispositions: https://github.com/jlevy/metabrowser/pull/1066#issuecomment-7397296112 . B1 mb-bsj5 and B2 mb-26hp are fixed in 51229f01 and closed, retained at final head. Four B1 regressions fail on the exact old route and pass now; B2 old-JS replay fails and current/controller + real quiet-promotion route test pass. Independent Astra final follow-up found no new issues; Metabrowser validated 8 guide steps and 18 references ready with no authoring warnings.
Focused privacy test and 39 reader-message tests pass; all 14 source-controller golden commands, strict/legacy TypeScript, Ruff/Biome, changed-route types, and full parity checks pass. Checkout origin recording is unchanged; all 14 recorded mirror listings omit addresses.
Final main/PR attempt ZIP logs, raw comparison logs, actual full audit log, artifact copies/checksums, and final statuses are retained in .bench/origin-refresh/. final-evidence.json indexes IDs, hashes, stages, and blocker evidence.
Feature mb-89r8, review parent mb-s6ch, and CI investigation mb-yge9 remain open with both blockers recorded. Sanitizer release readiness remains with the coordinator. No merge, tag, publication, further retry, or source repin was performed.
