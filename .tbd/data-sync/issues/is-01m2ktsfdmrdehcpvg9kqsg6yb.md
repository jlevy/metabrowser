---
type: is
id: is-01m2ktsfdmrdehcpvg9kqsg6yb
title: "Hosted releases R3 implementation: route, views, Source, and assets"
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md
labels:
  - hosted-releases
dependencies:
  - type: blocks
    target: is-01m2ktsmf38rkaje935qzed4fp
parent_id: is-01m2kts81pnq5hh0xsb9465d22
created_at: 2026-09-16T00:45:10.963Z
updated_at: 2026-12-03T08:07:51.283Z
closed_at: 2026-11-14T18:46:17.410Z
close_reason: "Obsolete as written: the R3 implementation composes views through ResourceKindSpec and AddressSpaceSpec, which do not exist on main; a thin-mirror re-plan under mb-7srn would file new beads."
resolution: canceled
duplicate_of: null
---
Implement Release R3 direct view: hosted_releases/routes.py release_resource, release_asset_resource, and hosted_resource_shell expose honest route-backed models; hosted-releases-view.js prepareReleaseView, mountReleaseView, and disposeReleaseView compose validated metadata, untrusted Markdown notes, tag revision, and assets through ResourceKindSpec and AddressSpaceSpec. Register assets/scripts/loading tiers, add hosted-releases-session production-JavaScript golden, CLI parity, hostile-content tests, lifecycle/disposal tests, map rows, and distribution checks.
