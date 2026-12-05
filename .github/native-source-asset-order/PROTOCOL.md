# Native Source Asset Ordering Diagnostic

Status: prospective, hosted only, not launched. This diagnostic tests whether ordered
classic-script loading delays three assets already delivered to WebKit. It makes no
release qualification claim and leaves the native engine gate and CLI exp-152 hold
unchanged.

## Source and Dependency Proof

The source parent remains `1116f6eeebb71566c0bd0a66b51c52957f29517b`, tree
`a6123a510b6ca99ed4aaa533989163562d7e8c3e`. The complete manifest pins the existing
Source phase overlay and the successful recovery's server-payload receipt. Completed run
[47488914324](https://github.com/jlevy/metabrowser/actions/runs/47488914324), artifact
15919744205, admitted its complete schedule. Its archive and all retained members were
authenticated before staging this prospective experiment. The preceding refused run
remains refused. No earlier sample is part of this experiment's comparisons.

The three single-script bundles are `view-composition`, `sdk-views`, and `view-header`.
Their exact production files are `static/view-composition.js`,
`static/plugin-sdk-views.js`, and `static/view-header.js` beneath `src/metabrowser`. The
header installs its factory. The compositor installs its independent factory and SDK
capability methods. The SDK views require the already-eager core SDK and their own first
IIFE's line-anchor definition. None requires either other bundle to evaluate. The shared
`loadViewComposition` Promise-all handshake still waits for all three before creating
the preview lifecycle. The loader's declared-global assertions, in-flight deduplication
and retry handling remain unchanged.

`dependency.test.mjs` evaluates each exact module alone and all six permutations. It
also executes the exact loader and the production `loadViewComposition` function in both
modes, withholding each readiness event in every order. Readiness must remain unresolved
until the last asset succeeds. A missing declared SDK global must reject. These are
browserless dependency proofs, not performance measurements or a substitute for WebKit
receipts.

## Treatment and Fixed Schedule

Both arms use the same instrumented application, server, fixture, WebKit package,
foreground activation, nonpersistent store, viewport, initial settling and original
stock capture. Chrome is unused. Each capture starts a fresh WebKit process. The
existing compositor request point precedes the file API request in both arms. The
contract requires the completed reference's macOS build and WebKit framework version,
with the framework identity checked in every page record. The workflow pins the same
Python patch version and disables uv network access during capture. The driver is built
once and reused by both arms.

- **baseline:** every dynamic classic script retains `async=false`.
- **bypass:** only the three exact bundle URLs above receive `async=true`, immediately
  before their existing insertion. The selector requires the published bundle to have
  exactly one classic-script entry with the expected same-origin path. All other scripts
  retain `async=false`.

There is no preload, eager SDK registration, request-point move, warm page or additional
wait before the stopwatch. The app still fetches and executes all its normal assets. The
sole product behavior treatment is removal of these scripts from the document's ordered
dynamic-script queue. Observer calls and allocation are common to both arms.

`contract.mjs` fixes two warm-ups, baseline then bypass, followed by six within-host
pairs alternating baseline/bypass and bypass/baseline. Each arm occupies each position
three times. All fourteen planned slots remain explicit. Both warm-ups must pass
payload, native, semantic and readiness admission before any measured pair starts. Their
timings never contribute to medians. There are no replacements, retries,
measurement-dependent ordering or early statistical stopping.

## Receipts and Admission

The independent untimed loopback request from the successful recovery is reused. It
checks the stock fixture's content hash, records the actual server response's body
length and SHA256, and records the canonical parsed JSON hash. The metadata-dependent
body length is measured once on this host rather than copied from another host. Every
page must agree with that receipt in URL, body counts, content and canonical JSON. The
observed mounted Source text must independently agree with the full payload.

The unchanged task and Source phase validators enforce matching page time origins,
unique file request, fetch/JSON/preview/mount/layout order, stock frame boundaries, the
complete MessageChannel, timer and microtask lanes, and unambiguous asset resource and
execution identities. The original stock opening, response-to-DOM, forced layout, frame,
scroll and footprint records remain retained. All initial navigation timing origins
remain unchanged. Page hashing and DOM identity inspection occur after timed work.

The additional bounded observer records every loader script's insertion order, exact
URL, effective async flag, load-callback entry and the point immediately before promise
resolution. It also retains matching Resource Timing rows for predecessor analysis. No
heartbeat, repeated polling or extra task lane is introduced. Target assets require one
insertion, one resource, both loader callback markers, and completed readiness before
the compositor's continuation. Script insertion must follow the existing composition
request. Non-target scripts must remain ordered in both arms.

Unfinished or ambiguous predecessor resources remain visible; they do not prove a
particular predecessor caused a delay. Target ambiguity, unknown arm, changed payload,
missing native activity, missing lane, overflow or mismatched readiness refuses the
sample. The exact foreground receipt contract still requires a visible, active, owned
key window, stable identity and no observed activation-away or key-loss notification.
The hosted display lease, GUI ownership, power and initial bounded quiet-load check are
inherited unchanged. Later load is retained rather than used to remove slow rows.

The inherited stock cleanup and wrapper retain raw records and explicitly report
unattempted slots. A capture refusal leaves its measured pair incomplete. A failed
warm-up suppresses all comparisons. Global payload or extra-roster ambiguity also
suppresses all comparisons. The existing capture and total-command bounds remain in
force; unconditional workflow retention runs after failure as well as success.

## Interpretation

The summary reports both arms and the bypass-minus-baseline difference for every
complete pair, then descriptive arm medians and the median paired difference. It retains
every ordinary stock metric separately. A complete execution is not a causal finding. An
incomplete execution is inconclusive, even where complete pairs can be shown
descriptively. There is no significance test, equivalence claim or new release
threshold.

- A repeatable response-to-entry reduction with unchanged required assets, request point
  and readiness would support an effect of cross-bundle ordering. Inspect predecessor
  resources and callbacks before naming a specific blocking asset.
- If asset execution advances but the file continuation or whole opening does not, the
  change explains only asset waiting. It does not establish a useful Source fix.
- If asset entry, file continuation and both post-rAF task lanes remain delayed, this
  counterfactual does not support an asset-order fix. Rendering, WebKit task or IPC
  dispatch, and host contention remain candidates.
- A changed initial opening with equivalent Source DOM and unchanged scrolling is a
  reason to consider a focused, separately tested product change. It would still require
  ordinary review and the full unmodified native gate.

Resource Timing does not identify the native network process's delivery boundary.
Response-to-entry includes compilation, task dispatch and ordered-script waiting;
top-level entry-to-exit excludes parsing and compilation. MessageChannel is not a paint
fence. The treatment can alter scheduling or contention as well as remove an ordered
predecessor, so a favorable result alone cannot prove which predecessor was responsible.
No large generic asset is promoted into the shell's eager tier.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
