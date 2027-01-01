---
type: is
id: is-01mb5fm9gf756bc5cap9hjfkff
title: Verify the Render preview and connect metabrowser.dev
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-31-metabrowser-website-render-deploy.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
parent_id: is-01mb5f3zghtpbhrdvdz94vtpkc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T07:22:01.101Z
updated_at: 2027-01-01T10:43:39.195Z
started_at: 2027-01-01T10:10:10.473Z
closed_at: 2027-01-01T10:43:39.195Z
close_reason: "Verified live https://metabrowser.dev and https://www.metabrowser.dev (Google Trust Services TLS, 301 www->apex, immutable /assets/*, 206 MP4 byte ranges, noindex /docs/*.md) and linked https://metabrowser.dev in README.md via PR #1403."
resolution: null
duplicate_of: null
---
After the preview is accepted, check real cache headers, seeking, rollback, and domain readiness. Use the authoritative DNS provider to point the apex and www at Render when authorized. Preserve mail and verification records, verify HTTPS and share links, then link from the README.
