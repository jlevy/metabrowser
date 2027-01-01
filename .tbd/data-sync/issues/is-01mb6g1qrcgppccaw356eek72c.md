---
type: is
id: is-01mb6g1qrcgppccaw356eek72c
title: Stage the reviewed movie set and verify the Render preview before cutover
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-31-metabrowser-website-render-deploy.md
labels: []
dependencies: []
parent_id: is-01mb5f3zghtpbhrdvdz94vtpkc
created_at: 2026-12-31T16:48:36.104Z
updated_at: 2027-01-01T00:29:43.696Z
---
Keep release staging and the real Render host checks separate from the local website build. Publish the approved MP4s via the existing demo publication flow, pin sizes and digests, and feed WEBSITE_MEDIA from verified downloads. On the preview confirm the two start paths, current Mac release, remote GitHub footage, muted playback, cache headers, 206 responses, /docs/ deep links, public claims and rollback. Leave the Namecheap cutover to mb-j5id.
