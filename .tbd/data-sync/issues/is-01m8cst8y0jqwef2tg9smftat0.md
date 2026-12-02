---
type: is
id: is-01m8cst8y0jqwef2tg9smftat0
title: Show SoftSchema tables on cached Git repository folders
kind: feature
status: closed
priority: 2
version: 10
spec_path: docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/937
    at: 2026-11-28T19:24:00.022Z
  - kind: pr
    url: https://github.com/jlevy/softschema/pull/81
    at: 2026-11-28T19:24:00.027Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwjx1z7rpzb8emdknjxk1
hold: null
hold_until: null
created_at: 2026-11-26T20:47:38.424Z
updated_at: 2026-11-30T21:07:15.194Z
started_at: 2026-11-26T21:47:27.100Z
closed_at: 2026-11-30T21:07:15.194Z
close_reason: "Merged as Metabrowser #937 after exact-head hosted CI, local make verify, and working-tree and pinned-collection acceptance."
resolution: null
duplicate_of: null
---
The current folder Table preview uses filesystem-only plugin hooks. On a cached Git pin, the original Universe repository opens People with Overview and Treemap but has no SoftSchema Table. Add source-aware candidate, schema, and record reads using the pinned repository inventory and object APIs. Scope projections by source and pin and verify the cached GitHub Universe People table opens with 577 records and linked details without unpacking a checkout.

## Notes

Phase 5 requires the additive upstream reader contract and one subject-bound directory handle shared by offer, collection index, table and record routes. A fresh cached-pin check confirmed unsupported_for_subject. An isolated local preview of the same revision showed 18 tables and opened its 41-row strategy table. This proves data discovery against the revision; the native cached-pin acceptance still requires the full integration.

Bounded Git reader and shared table projection checkpoint 6f4a515d64bfb9ede7b69daece5afb39d50646d3. Thirteen focused tests passed against the local upstream SoftSchema reader source, including an actual bare Git store, Unicode source wire identities, sibling schema, cross-folder backlink, a missing blob on a second commit, captured lease invalidation and no unchanged-payload rereads. Existing filesystem table and Git scaling routes remain green. The production dependency lock remains unchanged; pinned folder offer and route dispatch are in progress.

Pinned folder dispatch checkpoint 6b404a2ebdb66d8bba730a1fcfc16680a7326edd. A bounded offer now locates the selected collection root before scanning; a root-wide scan previously spent its byte budget on an unrelated subtree before reaching the selected folder. A public regression places an oversized unrelated subtree ahead of a nested collection. A cached-repository integration check reported 18 tables, 41 rows in the largest table, and a working canonical raw source link; no private paths are retained here. The same scoped folder, table and source routes passed a public ASGI test and all 12 collection CLI transcript assertions. Table uses the local reader implementation from https://github.com/jlevy/softschema/pull/81 (60e1202828ff1d0fa6537633297457a1d09e9eae, hosted checks passed). The production dependency lock is unchanged; packaging requires the published reader and a lock update.

## Readiness and Local Reconciliation — November 28, 2026

The cached Git revision feature remains outside the stable Metabrowser 0.14.0 release
scope. It is still open; the owner’s original cached-repository acceptance is pending.

Local reconciliation commit: 649ecc9a82caf736a88d54b1a92e0da468a93c9e on
codex/pinned-softschema-main-reconcile. Its parents are the original draft #937 head
92228e8fbd471c55c2bae76c0b16db4705c99b26 and main at reconciliation time,
e591dc1b8bfcc1c9e8f4e5d6344daf8ed987bc81. This commit is local only and has not been
pushed. The one conflict was in docs/project/architecture/arch-views-models-routes.md;
the resolution retains local-or-pinned folder support and main’s embedded Values
wording. Normal pre-commit hooks passed, the worktree was clean, and pyproject.toml
and uv.lock were unchanged. Recheck against newer main before updating the draft.

Focused diagnostic evidence: 42 pytest tests passed across test_views_models_routes,
test_docs_discipline, test_softschema_pinned_reader and test_softschema_table_source;
all 13 cli-api-softschema-collection transcript assertions passed. These used the
reviewed SoftSchema #81 source overlay at
60e1202828ff1d0fa6537633297457a1d09e9eae. They do not prove an installed released
package works, and full make verify remains outstanding for the final locked build.

Remaining cross-repository gates:

- Prepare and authorize the upstream reader release. At this survey SoftSchema #81
  had all 19 checks green and current-head senior, security, correctness and
  performance review summaries; both published registries remained at 0.10.0 and
  there was no release-preparation PR. Recommend a 0.11.0 minor release for the public
  reader boundary and cache snapshot version change; that version is a proposal.
  Complete the upstream merge/release workflow and verify matching PyPI/npm artifacts.
- Update Metabrowser’s exact SoftSchema pin and regenerate uv.lock from the published
  release, following the first-party artifact review. The draft still pins 0.10.0,
  which lacks the reader API. Its lint, unit, golden and aggregate CI failures follow
  from this missing dependency. Retain the original remote draft until its update is
  authorized; the local reconciliation is available for that continuation.
- Complete dedicated security and performance reviews for #937, including bounded
  Git blob/path reads and index/cancellation lifetimes. The existing senior and
  correctness production review predates only a golden-only followup, but final
  integration and dependency changes still need review. Run full make verify and
  require successful current-head CI before declaring the draft ready.
- Verify the owner’s actual cached Universe People folder displays all 577 records,
  opens linked record details and canonical source links, and remains on the pinned
  repository without unpacking a checkout. Use the released, locked installed build
  and confirm the UI as well as routes. The earlier 18-table/41-row strategy-table
  probe and source-overlay tests do not satisfy this specific acceptance case.

No upstream release, GitHub PR branch, or stable release scope was changed by this
reconciliation and bookkeeping. The feature should ship in a subsequent minor release
once these gates are met.
