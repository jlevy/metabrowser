---
type: is
id: is-01m76qxjhwjw45ac6542k3f2wn
title: "Binary view: WebKit's forced layout after each content-visibility chunk"
kind: task
status: in_progress
priority: 2
version: 32
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1103
    at: 2026-12-05T04:37:26.725Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478939822
    at: 2026-12-05T04:37:26.726Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478270178
    at: 2026-12-05T04:37:26.726Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47489879026/artifacts/15920517883
    title: Paired WebKit Bytes block grouping evidence
    at: 2026-12-05T07:02:51.193Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47495282240
    at: 2026-12-05T07:45:28.873Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47497414356
    at: 2026-12-05T08:07:44.767Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47500694998
    at: 2026-12-05T08:48:26.733Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47500694998/artifacts/15924228119
    at: 2026-12-05T08:48:26.735Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47504031732
    at: 2026-12-05T09:27:22.993Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47504031732/artifacts/15925702476
    at: 2026-12-05T09:27:22.994Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47510217416
    title: Independently reviewed one-shot pinned Chrome AX discovery
    at: 2026-12-05T10:37:51.708Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47510217416/artifacts/15929061011
    title: Authenticated Chrome AX discovery with unassociated Find window
    at: 2026-12-05T10:59:18.778Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47515346898
    title: Reviewed stock accented Bytes one-fixture layout attribution run
    at: 2026-12-05T11:38:05.893Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47515346898/artifacts/15931417329
    title: Authenticated accented Bytes layout report and preserved raw pairs
    at: 2026-12-05T11:58:32.536Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47551073216
    title: Exact stock 128-line WebKit append phase diagnostic
    at: 2026-12-05T18:01:08.228Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47551073216/artifacts/15946152024
    title: Authenticated stock-128 WebKit append phase evidence; six paired controls
    at: 2026-12-05T18:25:41.306Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-11-12T02:03:21.019Z
updated_at: 2026-12-05T22:51:38.128Z
started_at: 2026-12-05T03:46:02.886Z
---
From the WebKit gate: after each chunk of content-visibility blocks, WebKit's forced layout takes 70-525 ms against Chrome's under 10 ms (open 1.86-1.99x, Load more 1.39-2.46x, accented 2.1-2.7x). No small fix found yet. Also: the binary view re-renders all loaded chunks 150 ms after the first, because the first ResizeObserver callback sees lastWidth 0.

## Notes

Exact focused patch on codex/binary-resize-metrics-guard preserves loaded DOM unless measured columns or line height change. Production mount/ResizeObserver regressions fail on original and pass corrected; independent Astra review approved. Full hosted project check is running at https://github.com/jlevy/metabrowser/actions/runs/47476227784. This only removes redundant resize rebuilds; the large native-vs-Chrome forced layout gap remains open on this bead.

2026-12-04 binary layout A/B run 47478939822 retained all 128 schedule slots. Chrome changed from 158.0.8127.89 to 158.0.8127.108 on every host and all four shards stopped. Verified four ZIPs and 209 stated members. There are 51 captures, including four with identity drift, and 77 not run. In the one fully observed WebKit 32 MiB cell, the explicit block size and size containment arm still spent 471–527 ms in the last synchronous layout versus 472–700 ms in the stock arm. Neither the partial diagnostic nor the Find probe established a releasable change. The separate resize guard in #1103 keeps the existing geometry and avoids rebuilding for equivalent widths. This bead stays open for actual WebKit layout cost.

Pinned WebKit 32 MiB diagnostic 47489879026 completed all 14 captures and six AB/BA pairs on exact source with the resize guard. Forced final layout medians 614→402 ms, paired median 0.640× and all six faster; equal 731,639 canonical lines and 13,169,689-pixel scroll geometry; blocks 5,721→2,863. No aggregate next-frame or scrolling tradeoff. A 137 ms adverse opening force sample and +95 ms median pre-layout change at 24 MiB remain in evidence. Product candidate patch staged only, with Node lifecycle and formatter checks passed. Before public PR or merge, qualify all three stock Bytes fixtures in Chrome and WebKit and preserve file Find, selection, accents, rewrap, and geometry. No native or CLI gate disposition yet.

Independently reviewed 84-capture cross-engine diagnostic staged and running as 47495282240. Exact Darwin cleanup recovery restored; per-stage chunk origin, fixture, byte offset and receipt timeline required, with response-to-DOM work screened. Collector binds all three archives to one run, attempt, and SHA before comparisons. A first run with positive WebKit results alone is not a product decision.

All three exact fixture archives from 47495282240 authenticated (41 members each), each refused the first WebKit warm-up because the observer requested the unstamped Bytes module URL. No measured arm started; this is a diagnostic-observer error. Recovery will require executing import.meta.url to match the exact stamped route from the installed wheel, then verify the fresh response digest and retain all byte-range and timing checks.

Recovery 47497414356 launched after independent review of exact tree 857ce2925d62424f1c204b0f53f5dbd2b8d3d438, 15 focused tests, and an external same-wheel runtime smoke. Actual production discovery and ASGI asset response agreed on the stamped URL and exact 21,604-byte Bytes overlay. Stock schedule, wheel, comparison rubric and outcomes unchanged. Await authenticated same-attempt trio.

All three recovery archives authenticated (50, 43, 43 members), no measured pairs. Exact stamped-module observer worked in both 32 MiB WK warm-ups. Chrome 32 MiB in stock-arm warm-up matched text but window.find did not reveal selection; actual Chrome Find has a different code path. Both exact 8 MiB WK histories showed 3–4ms movement across repeated timeOrigin getter calls in one document with ordered relative clocks. Upstream source recomputes approximate WallTime on every getter and retains monotonic origin for durations. Next separately scoped behavior pilot only pins one document identity and samples real platform Find if eligibility is supported; no weakening or rerunning original 84.

Isolated WK behavior pilot 47500694998 completed with 23 authenticated members. Real exact PageFind.search passed six offscreen target cases (128/256 lines, plain and accented and control); twelve fetches reconciled one document-local monotonic clock. One 256 accented case had scroll offset change at native callback before passive evidence; target Range was gated until the next frame, then proved reveal. Chrome Accessibility eligibility true without changing TCC; actual Chrome Find untested. This runtime behavior proof does not claim performance qualification or a fix to the earlier observer-clock refusals.

One-fixture native Chrome Find proof 47504031732 authenticated 39 members. Exact adapter compiled; native AX refusal found the Find field belongs to another native window under the current exact contract. Snapshot verify/end and detach passed. No qualified Chrome Find row and no conclusion about genuine user Find. Stop before broader benchmarking. Investigate binding find UI to actual owned page and preserve both release holds.

Authenticated stock-128 WebKit append diagnostic 47551073216, exact head 53b7d0584b4fafb2ed44a5657fa7f92d9ef84e77, attempt 1, completed successfully. Artifact 15946152024 SHA256 2a7247c07cede121d4b017addb212a009150f78de5d05ab72c6781959fcb455d: all 99 members verified and frozen analyzer full verdict reproduced. All 14 captures, including six measured AB/BA pairs, passed source, corpus, semantic, geometry, visibility, clock and cleanup guards. Final 4 MiB append B phase medians: response-to-apply 5ms; blocksHtml 138.5ms; insertAdjacentHTML 150ms; other apply 41.5ms; full apply 339ms; forced layout 515.5ms; response-to-layout 859ms. Every measured B capture proved ResizeObserver armed, four callbacks, one early geometry-unchanged rebreak of 1-3ms at 1 MiB, no rebuild and no final-append overlap or pending timer. These observations rule out a late resize rebuild for this fixture/run, while formatting, insertion and forced layout remain substantial. The observer-disabled/enabled final response-to-layout medians were 890.5/859ms, paired median -24ms (4/6 faster); forced-layout medians 508.5/515.5ms, paired -2.5ms (3/6 faster). Six pairs on one host do not establish observer equivalence or population benefit; elapsed spans include scheduling/preemption and are not CPU self time. Keep 128. The original 84-slot screen remains inconclusive, Find is unmeasured here, and both release holds remain unchanged. No product change selected; this bead remains open.

2026-12-05 candidate next intervention removes a whole-run HTML join whose only production caller uses the lines and builds existing 128-line blocks. In-memory differential retained exact markup across 96 combinations. The observed forced-layout delay remains a separate question. No product intervention was measured. Receipt under .bench/cli-0170-final-user-review/native/bytes-layout-next.

Private Bytes candidate is installed and replayed offline. Authenticated 8 MiB fixture produces byte-identical production HTML in both arms. Both existing Node contracts, 594 formatter comparisons, and installed asset bytes/stamps passed. Offline manifest df11c36d19457bb85a3cb8926d829381428f20edbfb51805202340e4fcc430f6. Live WebKit behavior and latency remain unmeasured. Existing holds and capacity 128 preserved.

Initial untimed WebKit admission staged and independently replayed seven historical records and 18 adverse cases. Review found detached DOM could satisfy the post-scroll rehash and unobserved WebContent could be omitted from failure cleanup. V2 being revised separately before any foreground pair. No live native run.

Bytes admission V2 requires connected mounted nodes after scrolling and refuses clean shutdown if WebContent ownership cannot be established. Independently replayed all eleven manifest members, seven prior records, 18 adverse inputs, and new live-DOM and failure-output/unknown-PID checks. Manifest c51b141da28ba3e5236198bbabdb4ddf37690da3e0f1fe0122909f41a9de451e. Static/contract evidence only; the first future foreground pair still must prove the original relative formatter import and ownership.

Bytes V4 ec459409 closes excess DOM node, uncorroborated physical width, and control-only isolation gaps. Historical seven B traces still replay, and live-only width admission requires fresh mounted evidence. Offline 17-file manifest; eligible foreground control cell and fresh executable approval pending, no measured run or changed release hold.

Astra independently reproduced the V4 offline receipt 13452e72 and verified all 17 pinned members. One foreground control is admissible on the pinned hosted Mac, pending exact dispatch feasibility. Local Mac build 25F84 is ineligible. Neither a candidate timing nor a release verdict follows from this review.

Reviewed V4 host preflight ad4f980a confirms reference GitHub macos-26-arm64 image 20261130.0538.1, 25G332, Xcode 26.6/17F113, and both original nonexpired artifacts. The local host version is ineligible. No existing workflow has a V4 control-only input path. Reproduced the exact stock 8 MiB fixture without a running app. Private transport and actual runner confirmation remain before the single live control.

Follow-up inspected project workflow and planning docs and found no documented approved private hosted transport for the V4 Bytes input and evidence. Public artifact flow is not interchangeable, and the sister-app reference is not authorization. The eligible runner image and immutable public inputs remain available; control remains unlaunched.
