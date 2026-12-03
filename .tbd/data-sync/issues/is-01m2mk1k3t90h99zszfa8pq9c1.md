---
type: is
id: is-01m2mk1k3t90h99zszfa8pq9c1
title: "Phase 0C.2 review R5: detect omitted capability providers independently"
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md
labels:
  - phase:hosted-review-0c2
  - review
dependencies: []
parent_id: is-01m2kry0g3g8hbnhr896wvqeve
created_at: 2026-09-16T07:49:02.713Z
updated_at: 2026-12-03T08:07:51.283Z
closed_at: 2026-09-16T08:39:43.410Z
close_reason: "Fixed in b907bb2734929cd0858207ba5d73639aee168636 and formally disposed on PR #136: https://github.com/jlevy/metabrowser/pull/136#issuecomment-5694591401"
resolution: null
duplicate_of: null
---
The distribution gate compares installed registries only with capability providers that survived into the same wheel, so an omitted intended entry point and its contracts/profiles can pass self-consistently. Derive the expected provider set from independent project build metadata and reconcile the installed distribution against it. Add a negative fixture or artifact mutation proving a missing declared provider is named and rejected without hard-coding hosted-review IDs.

## Notes

Implemented a provider-neutral independent authority parsed from [project.entry-points."metabrowser.capabilities.v1"] in source pyproject.toml. Wheel entry-point names and targets, sdist project metadata, and installed discovery provider IDs are reconciled against it exactly; no hosted-review provider or contract IDs are hard-coded. The negative test removes one generically named expected provider and requires a named missing-provider failure. Validation: 10 focused distribution tests passed; Ruff format/check passed; BasedPyright reported 0 errors; git diff check passed; make build passed end to end.
