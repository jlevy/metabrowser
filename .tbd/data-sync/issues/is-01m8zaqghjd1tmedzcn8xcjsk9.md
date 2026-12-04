---
type: is
id: is-01m8zaqghjd1tmedzcn8xcjsk9
title: Clear the DOMPurify advisory before Metabrowser 0.17.0
kind: bug
status: in_progress
priority: 1
version: 5
refs:
  - kind: other
    url: https://github.com/advisories/GHSA-hrxw-jjj6-2g2j
    at: 2026-12-04T01:31:55.189Z
  - kind: other
    url: https://github.com/cure53/DOMPurify/releases/tag/3.5.0
    at: 2026-12-04T01:31:55.190Z
delegate: codex@spud10
labels:
  - release
  - security
dependencies:
  - type: blocks
    target: is-01m8ywz3kvj56k7ksdgak8jvnn
  - type: blocks
    target: is-01m8z33a5vqkj11nj61d6wnq1a
parent_id: is-01m8yztqrq5p96cqbd8e4pjz1v
hold: null
hold_until: null
created_at: 2026-12-04T01:29:33.489Z
updated_at: 2026-12-04T01:33:01.086Z
started_at: 2026-12-04T01:30:52.784Z
---
Live locked npm audit rejects DOMPurify 3.4.18 for GHSA-hrxw-jjj6-2g2j. The 0.17.0 candidate and both Files branches use the identical npm lock. Earliest fixed release 3.5.0 was published 2026-11-22T14:32:04.961Z and clears the required 14-day cool-off 2026-12-06T14:32:04.961Z. Prepare and independently review a minimal audited vendor-bundle upgrade, retain provenance and sanitization contracts, keep the global age rule and audit gate, then qualify the replacement release source and notes. No tag for the old candidate.
