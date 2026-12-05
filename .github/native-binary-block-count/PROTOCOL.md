# Native Bytes block-count diagnostic

Status: prospective and diagnostic only. Prepared without launching a browser or
changing production files. A launch requires separate review of this frozen package. The
native engine gate and original CLI exp-152 verdict remain unchanged.

## Question and exact source

The completed historical Bytes records show increasing synchronous layout time as blocks
accumulate, even when each of the last three requests appends the same number of bytes.
The previous explicit-size containment trial did not remove that cost. This experiment
asks whether reducing the number of blocks reduces the work, while preserving the
rendered content and existing scrolling behavior. It does not assume that a long
synchronous wall interval is entirely CPU execution: host preemption can also
contribute.

`config.json` pins native candidate `c1cd199b06a7dad2db45e8362603910afee98839`, tree
`cee891f8ab4275ed21f0ce89e8dd057d29f981ea`, which includes CLI source
`64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3`. The reviewed resize guard from #1103 is
present in both arms. `input-blobs.json` in the preparation bundle records the exact
GitHub blob identities used to construct the overlay; `config.json` pins their bytes.

The hosted job creates a detached source worktree at that commit, installs its committed
locks, and builds the same WebKit driver once for both arms. Capture uses that exact
editable CLI source with offline dependency resolution. It is not an installed-wheel
qualification or a comparison with the published CLI. No Chrome process, Chrome download
or ambient Chrome identity is used; this within-WebKit mechanism test does not need a
Chrome comparator.

The stock binary corpus incorporates tracked Python and JavaScript source. Therefore
this candidate's deterministic corpus is fixed by the exact commit and stock generator,
not by an assumed digest from an older candidate. Its digest is retained before the
first observation and checked throughout the campaign. Both arms use those same bytes.

## Treatment and schedule

The sole differing product input is `LINES_PER_BLOCK` in `bytes-view.js`: A uses 128 and
B uses 256. `overlays.cjs` replaces that one constant with the value injected before
module evaluation. All formatting, text escaping, accent rules, fetch windows, preview
limits, line-height measurement and resize behavior are unchanged. Common diagnostic
instrumentation adds force-layout timestamps and post-timing readouts; it does not
choose a different rendering path. Tests execute the production block builder and
require identical ordered rendered lines under both groupings.

`schedule.json` fixes one A/B warm-up, then six independent fresh-process pairs in AB,
BA, AB, BA, AB, BA order. All fourteen captures use the stock `binary-32mib` case on one
standard, unpaid `macos-26` host, one server and one generated corpus. This balances
order and gives three observations per order; it does not establish power or population
equivalence. Warm-ups remain retained and are excluded from the six reported pair
effects. No retries, replacements, adaptive additions, early success stop or sample
reuse are allowed.

Each capture uses the same reviewed confirmed-foreground AppKit observer, one-second
settle and fresh nonpersistent WKWebView store. Actual active, key, visible, owned-PID
state must persist through measurement. Native and page clocks are never subtracted. The
native receipt validator and helper are copied from the reviewed foreground package,
changing only their experiment identifier. Engine version, OS, toolchain, viewport,
device scale, driver digest and all overlaid inputs are checked.

The temporary display lease and source/build/cache directories exist only on the
ephemeral hosted guest. Low-power mode refuses admission. One bounded quiet wait runs
after setup and corpus creation. Later load is recorded without excluding slow samples.
Capture checks the fixed corpus digest before every arm and all generated corpus digests
after the last arm.

## Retained observations and semantic checks

The stock probe's opening, six Load more operations, and five scroll positions retain
their original measured windows and values. Common markers distinguish the delay from
DOM observation to the existing layout call from time inside that call. Each stage
retains its accumulated block count and byte-progress readout, collected after the stock
frame endpoint. No DOM census or hashing is added inside a measured interval.

After all timed scrolling, the postcheck retains every block's line count, the final
subtree element/Text-node counts, literal DOM character count, canonical rendered-line
character and UTF-8 counts, and SHA-256. A block boundary is a rendered line break;
joining block texts with that separator produces a grouping-independent canonical
representation. Literal `textContent` length can differ because implicit block breaks
are not Text-node newline characters. The canonical lines and digest must agree within
every pair; a result must not silently compare different byte progress or wrapping.

First, middle and last blocks must have the expected measured line height, unchanged
content visibility, no added size containment, fitting text and exact selected text.
Pairwise total line count and scroll height must agree. B must approximately halve the
block population, allowing the existing partial final block of each fetched chunk.

A separate untimed engine `window.find` fixture uses the same block size and content
visibility in each arm. It records initial offscreen geometry and selection/host/target
rectangles immediately and after one, two and four frame/task checkpoints. It never
calls `scrollIntoView` after Find to manufacture a reveal. Find must select the exact
needle and reveal it by the first checkpoint and remain revealed. This is a bounded
engine capability check, not evidence for the app's native Find menu or every possible
cross-block query. Native-menu and broader selection behavior still require the normal
product tests before a fix could ship.

These postchecks allocate text and traverse the DOM after the stock timings. Therefore
the later footprint field is retained but is not a clean stock memory comparison.

## Refusals, analysis and next action

The campaign begins by writing the complete schedule, checkpoints each slot, retains a
completed driver receipt before footprint collection can fail, and never overwrites a
capture. A technical capture failure stays explicit; cleanup must complete before any
later independent slot. Identity, corpus, foreground, semantic or cleanup refusal stops
the host and leaves the remaining slots unrun. The workflow retains setup refusal and
available evidence even if no browser launched. The capture command has a fixed
25-minute bound and the job a 60-minute bound; a stopped run is not repaired with new
samples.

The primary descriptive result is each pair's B/A ratio for the final Load more's
`force_layout_ms`, plus its A and B durations. Report all six pairs and their orders,
every earlier stage, response/DOM/frame measures, each scroll position, content checks,
native receipts and host load. A zero duration is retained without a ratio. The median
ratio is emitted only when the complete fixed schedule, identity and semantic checks
pass. No p-value, equivalence conclusion or release threshold is introduced.

A repeatable decrease in force-layout duration across both orders, with unchanged
content and geometry and no cost merely shifted into response-to-DOM, next-frame or
scroll work, would justify a focused product patch and its normal behavioral tests. That
patch would still need the complete stock native gate on an exact final candidate. An
isolated decrease, ambiguous Find behavior, missing pairs, redistributed cost, or no
consistent reduction supports no product change. Existing measurements found a scroll
tradeoff for larger blocks; reducing block count is a hypothesis, not an established
optimization.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
