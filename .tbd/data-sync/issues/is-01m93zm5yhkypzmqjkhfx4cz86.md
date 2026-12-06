---
type: is
id: is-01m93zm5yhkypzmqjkhfx4cz86
title: Keep cold filename results independent of pull request polling
kind: bug
status: closed
priority: 1
version: 22
spec_path: docs/project/specs/active/plan-2026-07-17-scalable-file-search.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/974
    at: 2026-12-05T20:54:19.630Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1108
    at: 2026-12-05T22:13:35.608Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1108#pullrequestreview-6206412712
    at: 2026-12-05T22:13:35.609Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47575235018/job/145848665438
    title: Exact candidate hosted CI verdict
    at: 2026-12-05T22:38:10.556Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1108#pullrequestreview-6206816257
    at: 2026-12-05T23:29:59.277Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47582435019/job/145871429171
    title: Exact Chrome regression head final hosted CI
    at: 2026-12-05T23:34:16.457Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01kxnx9waq2h69ey9kb0mcg5hq
hold: null
hold_until: null
review: null
created_at: 2026-12-05T20:51:42.160Z
updated_at: 2026-12-06T18:17:31.218Z
started_at: 2026-12-05T20:53:03.041Z
closed_at: 2026-12-06T18:17:31.218Z
close_reason: "Merged PR #1108 into main (Astra Reviews A & B approved, hosted CI green; optional paired live-browser latency measurement remains under mb-kfmd)"
resolution: null
duplicate_of: null
---
Held 0.17.0 wheel on an isolated public direct PR view with about 15,000 files. The stock catalog completed about 75 ms after trusted query input, but one actionable file row appeared only about 6.39 seconds after input, near the completed filename candidate batch. Warm plain-folder wiring returned in 29.6 ms in a separate one-sample pilot. The direct-PR warm follow-up refused on input handling and supplies no paired comparison. The held palette defers catalog refresh while the mixed search is searching, and PR lookup can recheck on 180/400/800/1600/3000 ms delays. Verify the precise boundary with provider events and make catalog-backed file refresh independent of the PR provider without restarting its polling or breaking selection, cancellation, or fallback. Keep performance inference distinct from single-path reproduction. Scope as focused stabilization, separate from the held release artifacts.

## Notes

Second isolated browser trace reproduced the mechanism: catalog complete 81.6ms after input, original mixed request remained at zero file candidates through PR polling and settled at 6210.0ms, exact 150ms coalescer then re-queried, local ranking published 22.7ms after that request, visible file row at 6387.2ms. Same-document warm input visible in 22.2ms. Keep first refusal and both raw receipts. V2 manifest 6b8ce6f122ebf2860a3d3827e297d88f2add8bc42755dd83235d86eb81eb3443. Astra design: refresh one provider on the current request, preserve PR progress/signal and selection identity, revision-order each batch and keep fallback eligibility and cancellation correct. Do not simply remove the guard and restart all providers.

Astra reviewed initial diff 5075d8b0. It confirms independent file-provider publication, but the old 150ms catalog debounce still imposes a ~232ms lower bound in the reproduced fixture. Detached provider callback errors also left the search promise unresolved. Both defects and the stale spec paragraph are in the focused fix round. Cold- and warm-browser timing remains unmeasured for the candidate.

The amended diff 4443bcba has no remaining Astra findings. With timers frozen, the regression opens the expected result before the original Pulls job settles. Follow-up also proves deterministic subscriber rejection and one current event order. Focused verification passed; local make verify is running on an external-backed APFS copy. The reviewed candidate has not yet produced new cold/warm browser timings.

After two lint-equivalent block formatting fixes, the exact staged candidate is c24e99d0. Full lint, browser types, parity and startup asset budget passed, and 21 focused API/search checks passed on the real isolated environment. First local suite image dropped below the existing 1 GiB cache reserve and caused setup refusals, so it was interrupted and retained under private evidence manifest 55db0f6f. Full verification is restarted with the same dependency locks and a 7.8 GiB external-backed APFS fixture volume. No push yet. Independent evidence-probe review requires exact selected rank and settled original PR, with the follow-up in progress.

Draft #1108 pins c0b50923ee69567fe97f70ee932ff15da5adca10 and independent Astra Review A approved all nine files. All five steps and their references were verified on the installed CLI after the corrected selection range. Locked audits, package/installed smoke and exact 733 installed files passed; candidate-versus-held archives differ only in four expected source files. Local parallel 11623 pass plus one unchanged fake-gh timeout (mb-fmzr), all 30 in its module pass on isolated rerun, serial 86 passed, local Chrome/goldens and hosted CI pending. Only the duplicate pre-push local gate was excluded for the draft. Fresh candidate-only local browser rehearsal passed exact admission but Chrome crashed before either input; no latency estimate. Durable rehearsal manifest b952b7cc.

Exact c0b50923 hosted CI finished with 20 success and one expected skip, ci-ok 145848665438. Local serial 86 passed. Local Chrome stopped partway through after the old external-backed 1.9 GiB volume ran out of space. This is not a benchmark result. Local goldens restarted on the larger external-backed volume. The second excluded candidate startup observer, manifest 780bf30f, fixes the first attempt’s evidence gap by retaining bounded Chrome stderr and joining crash incidents. Four offline tests passed. Live retry is pending ordinary Chrome and golden completion. No measured candidate latency yet.

All 171 local goldens, 1266 commands, passed on larger external-backed APFS, and rehearsal’s nine changed files byte-match c0b50923. One fresh excluded local control passed exact admission, then trapped before input. All 3327 Chrome stderr bytes now retained: repeated sandbox initialization failures (Operation not permitted), helper crash/restarts and fatal GPU unavailable. Server returned 0, dedicated profile removed, executable/bundle unchanged. Specific inherited rule not isolated. Zero timings, no repeated fixture run in that environment. Evidence manifest 35e448fc.

Separate no-browser /usr/bin/true Seatbelt control confirms host sandbox-exec nesting refusal. Same inner profile forbids networking. Direct application succeeded and nested application failed EPERM from both a permissive allow-default outer policy and the original loopback outer policy. This controls for specific network restrictions in the API test but does not observe Chrome’s exact syscall. Manifest a57b115b. Next only an about:blank-only control on an independently isolated eligible host.

Exact Chrome version maps to public Chromium 79460ebe. GPU source policies use sandbox_init_with_parameters. Trivial no-network C probe of the same Apple API succeeded directly, and reproduced the precise Chrome sandbox initialization permission error inside either a default outer profile or the frozen loopback outer profile. Manifest a28adfab. The diagnostic failure is explained without loading any product code; protected independent host isolation is needed before another live cell.

Browserless isolated ranking 923c1a72 ran exact CPU-side wheel providers with completed memory catalogs, four warmups and 24 same-host alternate-order pairs per size. Matching result hashes across arms. Median held/candidate 9.3/8.5 ms at 15K generated paths and 54.7/54.5 ms at 100K. High load, one host, no catalog delivery or browser first-row coverage. This further localizes the observed multi-second pause outside the ranking component at representative 15K scale; independent UI timing remains open.

Equivalent focused Chrome fixture fails held parent: rows empty while one original lookup pending and un-aborted. Candidate full title-prefix Chrome module 2 passed and opened the expected file with real keyboard input while that request remained pending. Test-only head 472d82bf pushed; previous product/installed-wheel validation remains attached to c0b50923. Normal commit hooks and Astra Review B passed, all five guided steps ready with all references. Exact hosted run 47582435019 and full external-backed local make verify active. Excluded only duplicate quality hook while full local already running. No release timing claim.

Focused exact normal Chrome red/green evidence archived as ff4d0ad8 with matching final fixture byte hashes and original Chrome start records. Pytest output is retained as exact tool-result excerpts, no raw pytest file existed. Installed CLI guide evidence fc4fa73e verifies all five steps against test-only head 472d82bf. Separate full verify passed the lint, startup budget and parity stage and is running parallel tests; hosted CI remains pending.

Exact 472d82bf test-only PR head finished hosted CI with 20 successful jobs and one expected skip; ci-ok 145871429171 green. Local full gate still running on external APFS with standard lint and startup budget already passed. Product latency, draft state and release holds remain unchanged.

Exact local full verification reported two unit failures in unchanged files, a parity worker watchdog and a delimited cursor assertion. Both selected cases passed together in isolation at 472d82bf. Exact hosted CI 47582435019 remains green. The frozen one-host sparse synthetic V1 refused all cells because of fixture omissions; V2 with exact wheel scheduler and local warm no-op observed all four with clean teardown. Held rows appeared at 1299.4 and 1271.0 ms after original Pulls reply. Candidate one opened before original reply (201.7 ms row, 219.4 ms open). Candidate two row appeared at 1572.0 ms after the fixture published at 1556.8 ms; no population or qualification inference. All evidence preserved, full protected confirmation remains pending.
