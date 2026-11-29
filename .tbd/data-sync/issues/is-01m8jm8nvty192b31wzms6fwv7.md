---
type: is
id: is-01m8jm8nvty192b31wzms6fwv7
title: Distinguish canceled Pulls catalog reads in the link-card Chrome test
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/956
    at: 2026-11-29T03:15:23.949Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T03:06:05.551Z
updated_at: 2026-11-29T03:15:23.950Z
started_at: 2026-11-29T03:08:28.284Z
---
Native preflight mb-gxxe reproduced net::ERR_ABORTED for the pull-list API after the served-document link-card test completed its behavioral checks. Identify the request initiator and cancellation reason, preserve card and network failure coverage, and keep the native preflight finding independent of the CLI release gate unless runtime behavior is implicated.

## Notes

Independent macOS captures on native preflight 54e699663 reproduced the blanket Network.loadingFailed assertion twice. The Pulls panel poll requested GET /api/plugin/github/pulls?state=open&limit=100 with If-None-Match. The server returned 304 with the matching ETag; the fetch fulfilled with status 304 and its AbortSignal was not aborted. CDP then reported canceled=true, net::ERR_ABORTED for the same request ID. The card's separate exact-number q=8 fetch returned 200 and completed. Local test-only commit 92ae7fc04e489feafc3cadbaafd56a96de09c89e under codex/link-card-conditional-304-fixture on b0c894fe. The final two macOS Chrome scenarios passed 157/17 checks in 34.71 seconds; V8 coverage recorded exactly one use of the exception on the checkout and zero failed network callbacks on the plain folder. Nine replay combinations retained all unrelated/cardless/missing-ETag failures and HTTP 500. Biome plus all three browser type checks passed. Pending disposition for the isolated commit, independent of the current CLI release.
