---
type: is
id: is-01m8zaqghjd1tmedzcn8xcjsk9
title: Clear the DOMPurify advisory before Metabrowser 0.17.0
kind: bug
status: closed
priority: 1
version: 16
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
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1067#pullrequestreview-6182554559
    at: 2026-12-04T03:16:14.564Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1067#pullrequestreview-6182555560
    at: 2026-12-04T03:16:14.565Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47257415963
    at: 2026-12-04T03:16:14.565Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/966b2f4ee4bb3a49e19ce1c7d3e135160b540321
    at: 2026-12-04T03:52:02.666Z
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
review: null
created_at: 2026-12-04T01:29:33.489Z
updated_at: 2026-12-04T03:52:02.667Z
started_at: 2026-12-04T01:30:52.784Z
closed_at: 2026-12-04T03:52:02.315Z
close_reason: "Audited exact version and merged #1067 with passing normal CI and full verification"
resolution: null
duplicate_of: null
---
Live locked npm audit rejects DOMPurify 3.4.18 for GHSA-hrxw-jjj6-2g2j. The 0.17.0 candidate and both Files branches use the identical npm lock. Earliest fixed release 3.5.0 was published 2026-11-22T14:32:04.961Z and clears the required 14-day cool-off 2026-12-06T14:32:04.961Z. Prepare and independently review a minimal audited vendor-bundle upgrade, retain provenance and sanitization contracts, keep the global age rule and audit gate, then qualify the replacement release source and notes. No tag for the old candidate.

## Notes

Owner authorized an exception to the dependency age requirement for DOMPurify 3.5.0 conditional on our supply-chain audit. Both the coordinator and Astra verified npm signing key SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U and both registry signatures. The exact tarball SHA-256 is faa5f2bfe2814384b83d6edb4ed66812fbfdb2a654b4d59edd4b12304058ec20 and its SHA-512 matches the new lock. The maintainer-signed tag object 01389707726a405533b186c89d06ff7fb57fe9a8 points to d05b24333a25f6f2e949493749523563f15230e2. npm gitHead dbed59119d6761e4fc321a4173355f77b2ee29db is the release commit on another upstream branch. Both signed commits have exact tree 5a2f6cc8ce1097dd96f1dc1a85dae210cccbd13b.

Shipped ESM SHA-256 5e8c53cd086a012531fc754ee6a7ad7a02e8a06fc4dadd805b912e128c3f6c58. The npm file matches both signed commits and upstream release bytes. Sigstore verification enforced the GitHub Actions OIDC issuer, tagged sign-release workflow identity, and certificate/transparency logs. Astra also verified the SLSA attestation for exact upstream commit, tag and GitHub-hosted runner, run 45028158733, including successful clean-build dist comparison. No new runtime machine I/O or install hooks were found. npm prepare remains unchanged and disabled by the project policy.

Remediation PR https://github.com/jlevy/metabrowser/pull/1067, head 75a63287b2024828818de0389764cafcf135e746, Git tree c3a35b3fa249680dd7daf384b70863a9c145a9ea. The generated graph has two changed byte payloads: official DOMPurify and the import filename. The old graph is excluded. Exact-head Astra integration https://github.com/jlevy/metabrowser/pull/1067#pullrequestreview-6182554559 and upstream/security https://github.com/jlevy/metabrowser/pull/1067#pullrequestreview-6182555560 reviews found no unresolved findings. Guide validated through real Metabrowser, three steps and six anchors. Local locked npm audit reported zero vulnerabilities. The unchanged age policy accepted the lock in npm ci dry-run. The vendor check, 42 focused tests, and real Chrome Mermaid smoke passed. Normal hooks passed.

Hosted PR CI 47257236195, full make verify 47257415963. The combined validation tree bb187a5d0fe50cfb6980d75890aad96c4333d7c2, commit af2091667fa169ca7526c20cf70e81647bc97eef, also has independent parallel full make verify 47257640270. Its exact checked tree can qualify #1066 after the sanitizer merge once the normal PR CI has actually tested the new main and all gates are green.

Landed in main at 966b2f4ee4bb3a49e19ce1c7d3e135160b540321 via #1067. Exact-host CI 47257236195, full-gate 47257415963 (artifact 15806442589, ZIP SHA-256 e8bc65f7ee080879f1c1a6378714a84a02a97801c82cd5c93cd1bec61125152b), and combined full-gate 47257640270 (artifact 15807540926, ZIP SHA-256 261d09bece1009fcff0b3fe926d078f418ba65861b09e393db8495bb3b453c52) passed. Both gate archives checked out and verified the expected byte-identical Git trees. The approved age exception is limited to lock resolution for exactly this release. The audit and global policy are unchanged.
