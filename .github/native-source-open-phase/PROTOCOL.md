# Native Source Open Phase Diagnostic

**Status:** Prepared overlay only. No browser run or release qualification.

This overlay attributes the stock `source-minified-2mib` case in both Chrome and
WKWebView. Its inputs are the three exact files at
`49b0b47c0d0f731591f7716def6d434553210395` listed in [manifest.json](manifest.json). The
prospective native merge changes native release metadata, not these runtime files; any
target must still pass the byte checks in [verify.cjs](verify.cjs).
[prepare.cjs](prepare.cjs) reads that Git object and writes only the `original/`,
`source/`, patch and manifest artifacts in this directory.

## Scope and Interpretation

The overlay retains the stock corpus, `resp.json()` read, renderer, warm-up, alternating
engine pairs, metrics and verdict thresholds. The same patched source and probe run in
both engines. It adds timestamp hooks, then exports bounded phase receipts and existing
profiler spans after the stock timing and cadence readings finish. Instrumented times
remain diagnostic: overhead and scheduling perturbation are possible, and neither the
native gate nor the CLI exp-152 hold is cleared by this work.

The fixture is a single ASCII line made from repeated vendored Highlight.js text, named
`minified-2mib.txt`. It is rendered as text and is too large for syntax highlighting.
The stock corpus SHA-256 is
`d67bc592959a08c003c61d2667c1e12b90d9fa6f41bd5124119a0aff36006fda`. Source escapes it
before assigning HTML. The DOM observer can see the connected, transparent stage before
the font wait and visible commit.

## Receipts

The optional `source_open_diagnostic` property is added beside each successful stock
probe record's `result`. Existing metrics read `result` unchanged. The collector only
activates for the exact fixture URL and the stock `source` probe. It records timestamps
in the existing page clock; its bounded arrays and overflow flags are defined in
[recorder.js](recorder.js). No payload text, response headers or credentials are stored.

| Boundary | What the interval includes |
| --- | --- |
| `file.fetch.start` to `file.headers.resumed` | Request and fetch continuation scheduling |
| `file.json.start` to `file.json.resumed` | The unchanged native JSON body read and its continuation; not an isolated JSON parser timer |
| `renderFile.enter` to `composition.resumed`, then `kind.assets.resumed` | Remaining compositor and plugin asset waits |
| `source.format.start` to `source.format.end` | Normalization, HTML escaping and Source markup construction |
| `source.escape.start` to `source.escape.end` | Existing `escapeHtml` evaluation for the single Source block |
| `source.innerHTML.start` to `source.innerHTML.end` | Existing wrapper expression, concatenation and the HTML setter; not a pure parser timer |
| `source.innerHTML.end` to `source.anchors.end` | Line counting and anchor setup |
| `probe.mutation.match` to `probe.dom.await.resumed` | Observer-to-await continuation delay |
| `probe.forceLayout.start` to `probe.forceLayout.end` | The stock synchronous forced-layout call |
| `fonts.start` to `fonts.resumed` | Computed-style sampling, existing face load or timeout, and continuation scheduling |
| `stage.commit.start` to `stage.commit.end` | Moving the staged nodes into the real preview |
| First `probe.raf.enter` and `probe.postRafTask.enter` | Separate frame wait from the subsequent rendering/task delay |

Later rAF/task markers belong to stock scrolling; use the first pair for opening. Spans
overlap and must not be added together as independent work. Existing profiler samples
and label totals are retained for the named navigation, Source and highlighting spans.
Missing profiles and overflow are explicit limitations. A stock probe failure still
rejects normally; this overlay does not change driver failure handling or promise
settlement, so a failed probe can lack the completed receipt.

The stock request selector still chooses its last `/api/file` substring match. After the
open frame clock stops, the overlay saves that selected entry. At final export it also
retains broad and exact-path matches. `selected_is_unique_exact_request` must be true
before attributing the response-relative metric to this fixture; otherwise report
ambiguous request attribution without replacing the stock selection or result. Final
resource entries can include later requests, so ambiguity can be conservative.

## Static Verification and Application

Run `node --test overlay.test.cjs`, `node prepare.cjs`, then `node verify.cjs` from this
directory. These perform no browser, server, install or build work. The tests exercise
the actual collector in a VM, refuse changed patch anchors, parse each patched script,
and prove that adding receipts leaves the retained stock summary unchanged.

`node check-types.cjs /path/to/checkout` checks the prepared sources through the
target's existing strict and legacy TypeScript projects, overriding only source reads in
memory. It first verifies the target's three original file hashes and emits no files.

Before an owner applies the patch to an isolated checkout, run
`node verify.cjs /path/to/checkout`, then `git apply --check /path/to/overlay.patch` in
that checkout. Apply only after those checks and the launch workflow's independent
review. Retain the manifest and patch hashes beside any future raw samples. This
directory contains no launcher or authorization to run the experiment.

## If HTML Parsing Dominates

An independently measured candidate could create the fixed Source wrapper and gutter,
then append normalized content using `document.createTextNode` and the existing
`MetabrowserSourceAppend.textPieces` boundary helper. Text nodes need no HTML entity
expansion or reparsing, keep real text in the DOM, and preserve native find, selection,
copy and print. The helper protects grapheme boundaries and keeps each node bounded. Its
asset must be loaded explicitly before use; moving that dependency into initial Source
is itself part of the measured candidate cost.

That candidate must preserve the complete text, line endings, gutter and anchors,
highlighting eligibility, partial-file controls and append behavior. It must not wrap
the long line, virtualize it or use raw unescaped text as HTML. Existing Source append,
line-anchor and copy tests provide the functional checks; both engines need the same
opening and growth cases afterward. Implement this only if the phase receipts locate the
cost in escaping or the HTML setter. A font, asset or scheduler delay would call for a
different correction.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
