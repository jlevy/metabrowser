---
type: is
id: is-01m8yp3gyk92h1qge8rv8zb9mb
title: Update Mermaid’s DOMPurify dependency for the npm audit advisory
kind: bug
status: closed
priority: 1
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1055
    at: 2026-12-03T19:51:23.189Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1056
    at: 2026-12-03T20:33:41.266Z
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T19:29:07.026Z
updated_at: 2026-12-03T20:45:01.193Z
started_at: 2026-12-03T19:29:20.747Z
closed_at: 2026-12-03T20:45:01.193Z
close_reason: "Merged through #1056 into main at 7d342d7. Each original reviewed PR is marked merged by GitHub. Exact standard CI passed and native development build 6942 was restarted with the merged managed CLI. Post-merge and full source-attested runs are tracked on #1056."
resolution: null
duplicate_of: null
---
GitHub main run 47184454168 lint job 144532415329 fails npm audit for GHSA-qm7q-q8h9-jg8q. The advisory lists 3.4.18 as the patched minimum; the package was published 2026-11-14 and clears the 14-day release cool-off. Update the existing dependency through the lock and rebuild any shipped Markdown/Mermaid assets, keeping the npm audit gate unchanged. Verify the shipped browser assets and the locked npm audit.

## Notes

Implemented locally at 1f48df47b45be8ca7c7f4496049e40ee65e28ee6 on codex/mermaid-dompurify-security. DOMPurify 3.4.18 is an exact root pin and Mermaid's deduplicated transitive selection; no other package changes version. The release-age settings and audit gate are unchanged.

The official dist/purify.es.mjs is copied byte-for-byte (SHA-256 1a06b721ad8b46d6174b21f22ea70290aaf3e5a81d65af3b7178113953f7c9b1). The vendor transform attests Mermaid's original shared chunk at 5c6a2e5a90b03d333426f42c383842c17d75d845dd2a97731dc83fe130d150fd and its rewritten output at e8a50d551512fc60eb570f5ccb7c698cf5662692ebe3d41b9b65ae2c4e9ab7fe. It replaces the reviewed 30647-byte embedded closure with the official default import at the existing sanitizer binding, preserving the z export and retained regenerator-runtime notice. A TypeScript symbol-resolution audit examined 599 symbols declared in the closure, finding no removed-binding consumers outside it other than the preserved sanitizer's six references. The whole graph has a new namespace, with the official module beside immutable chunks inside the frame CSP directory. The entry keeps its stamped URL and unstamped revalidation policy. Manifest and license origins are updated; the graph is 5918435 bytes, within the existing cap.

Verification: frozen make format and complete make lint-check passed; unchanged make audit reported npm zero vulnerabilities and uv no known vulnerabilities/adverse statuses across 70 packages. Focused vendor/cache/policy units passed (51 in 2.53s). Both real trusted/untrusted/isolated Mermaid and rendered-diff Chrome fixtures passed in the initial combined run; its only failure was the old test's whole-HTML DOMPurify-name absence assertion, corrected to actual eager script URLs and included in the green unit rerun. Plain Markdown's network check fetched no diagram or sanitizer assets. Diff does not itself call drawDiagrams today; its existing rendering fixture passed, while isolated production Markdown host tests cover the API GitHub text diagrams use. Both generated modules pass node --check. Startup is 225782 bytes, 9 bytes under the gate. Normal commit hooks completed; the existing staged-file argument splitting defect still limits the hook's Biome invocation, so the complete successful lint gate supplies its full coverage.

Worktree clean; no push, PR, merge, preview update, or restart. Full make verify was not run locally under the unmounted-scratch constraints; parent owns full/hosted verification and publication. Leave bead in progress pending that review and delivery.

Hosted follow-up for run 47190250592: reproduced tests/test_browser_v2.py::test_index_omits_duplicate_markdown_runtime failing at its whole-HTML DOMPurify-name assertion. Local commit b866ca4ae27d118b31b70bd704c3a9fd67cff16a consolidates that redundant test under tests/test_index_cdn_origins.py::test_duplicate_markdown_libraries_are_not_eager_scripts. The adjacent plugin-source checks still reject DOMPurify and marked.parse duplicate renderers. Only the stale test and its unused import were removed; runtime is unchanged. Full test_browser_v2.py plus test_index_cdn_origins.py passed 49 tests in 1.86s after normal hooks. Worktree clean; parent owns pushing the ongoing PR #1055.

Integrated exact upstream 43fe51cd3d7e64fea172a1a760e39c785f18c21b into prior security head aad01fad78a8c6d1d74cfbcdd10bc9aea747e3bd. Tested local merge is 8288431cf9eeafef2f9403483db8d24509f7e2cd with those two parents. The sole conflict was SUPPLY-CHAIN-SECURITY.md; one accurate section now covers both KPress host protection of dompurifyConfig and the completed attested vendored replacement, removing the formerly pending description. The direct DOMPurify 3.4.18 root pin remains; against the new base the npm lock differs only in that root pin. Upstream diagram host/session/configuration golden and vidtk gitlink 979fc769fe90d797fc030949b12f69df2ddb0963 are unchanged.

Verification on the merged tree: npm ci installed the exact lock and reported zero vulnerabilities; make audit passed npm and uv (70 packages). Focused pytest across real trusted/untrusted/isolated diagram Chrome, vendor/cache, browser-v2, full docs discipline and supply-chain tests passed 107 tests in 25.45s. Both existing diagram host/configuration and isolated-frame goldens passed through make test-goldens. Pinned Markdown formatting, git diff --check, and normal merge commit hooks passed. Worktree clean; no push, PR mutation, app action or restart. Parent owns publication only after checking the completed current main run.
