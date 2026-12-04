---
type: is
id: is-01m8zaqghjd1tmedzcn8xcjsk9
title: Clear the DOMPurify advisory before Metabrowser 0.17.0
kind: bug
status: in_progress
priority: 1
version: 11
refs:
  - kind: other
    url: https://github.com/advisories/GHSA-hrxw-jjj6-2g2j
    at: 2026-12-04T01:31:55.189Z
  - kind: other
    url: https://github.com/cure53/DOMPurify/releases/tag/3.5.0
    at: 2026-12-04T01:31:55.190Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47238576787
    at: 2026-12-04T01:34:52.224Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1067
    at: 2026-12-04T03:12:44.099Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47257236195
    at: 2026-12-04T03:12:44.100Z
  - kind: other
    url: https://github.com/cure53/DOMPurify/actions/runs/45028158733/attempts/1
    at: 2026-12-04T03:12:44.100Z
delegate: codex@spud10
labels:
  - release
  - security
dependencies:
  - type: blocks
    target: is-01m8ywz3kvj56k7ksdgak8jvnn
  - type: blocks
    target: is-01m8z33a5vqkj11nj61d6wnq1a
  - type: blocks
    target: is-01m8z21dggyxv1pfh3x1n1vwr2
  - type: blocks
    target: is-01m8zf9ezhpffbfqbya747g6rx
parent_id: is-01m8yztqrq5p96cqbd8e4pjz1v
deferred_until: 2026-12-06T14:32:05.000Z
hold: null
hold_until: null
created_at: 2026-12-04T01:29:33.489Z
updated_at: 2026-12-04T03:12:44.100Z
started_at: 2026-12-04T01:30:52.784Z
---
Live locked npm audit rejects DOMPurify 3.4.18 for GHSA-hrxw-jjj6-2g2j. The 0.17.0 candidate and both Files branches use the identical npm lock. Earliest fixed release 3.5.0 was published 2026-11-22T14:32:04.961Z and clears the required 14-day cool-off 2026-12-06T14:32:04.961Z. Prepare and independently review a minimal audited vendor-bundle upgrade, retain provenance and sanitization contracts, keep the global age rule and audit gate, then qualify the replacement release source and notes. No tag for the old candidate.

## Notes

The live locked audit and the complete repository gate on #1066 independently report GHSA-hrxw-jjj6-2g2j as high severity. The npm lock is byte-identical on the old 0.17.0 candidate, the merged Files layout branch, and #1066. The release tag and first native release remain held. Tests before npm audit passed on #1066; Python audit and distribution checks later in make verify did not run in that hosted gate.

Astra independently confirmed the earliest eligible release, package identity, unchanged license and optional dependency, and absence of lifecycle install scripts. npm published 3.5.0 at 2026-11-22T14:32:04.961Z. The verified upstream tag targets d05b24333a25f6f2e949493749523563f15230e2, whose dist/purify.es.mjs SHA-256 is 5e8c53cd086a012531fc754ee6a7ad7a02e8a06fc4dadd805b912e128c3f6c58. npm reports tarball SRI sha512-LYC0ZkE8P1V42JsRYTwMdme/2ET8SpOc5AA2eOFjP/IadvRd2fwiT4TVz5vkfy0XUx12aS2UaRkTnfVPNOv9vw==. Compare the registry module with signed tagged bytes and verify integrity before trusting the lock. Only metadata and hashes were checked during preparation. No new dependency was installed or run.

At eligibility use the existing locked npm workflow and select exact 3.5.0. Keep Mermaid at 12.3.0 and preserve its host-owned strict sanitizer options. Advance the immutable vendor graph and sanitizer module names and server prefix. The upstream Mermaid chunk input hash stays fixed. A single byte-preserving replacement of the sanitizer import basename in the previously verified transformed chunk predicts output SHA-256 dbdc1141e039583969c7fe117b2a692fcf631d3318603c22e11b07f5038b2b6d. Confirm this by normal generation. Remove the obsolete 3.4.18 graph since the generator replaces only its current destination. Update the asset-stamp check, manifest, notices, supply-chain review, and release fragment. Independently inspect the lock delta, asset hashes, wheel and source distribution for old files, Mermaid rendering and lazy loading, then run full verified npm and Python audits and make verify. Pin and approve a fresh exact release source and notes before tagging.

Pre-eligibility provenance completed: streamed npm tarball SHA-512 matched the registry SRI above, and the tarball's dist/purify.es.mjs SHA-256 exactly matched the same file from verified tag commit d05b24333a25f6f2e949493749523563f15230e2. npm metadata gitHead dbed59119d6761e4fc321a4173355f77b2ee29db differs from the tag; the actual shipped module bytes matched. These checks extracted no files to disk and ran no package code.
