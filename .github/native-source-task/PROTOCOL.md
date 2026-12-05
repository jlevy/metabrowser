# Native source task and asset diagnostic

Status: prospective, diagnostic only, not launched. The preceding authenticated
foreground experiment changed actual AppKit activity in all six pairs without removing
the approximately one-second task gaps. This experiment separates bare fetch/task
behavior, long-line mounting and the application. It does not change any release gate.

## Frozen conditions and schedule

The source parent is `1116f6eeebb71566c0bd0a66b51c52957f29517b`, tree
`a6123a510b6ca99ed4aaa533989163562d7e8c3e`. The manifest pins the complete overlay and
inherited server, asset loader and ordinary WebKit measurement driver. The AppKit helper
changes only its experiment identifier. All conditions require confirmed actual active,
key, visible, owned foreground state and the existing bounded notification receipts.
Every capture has a fresh WebKit process and nonpersistent store, the same one-second
pre-navigation settle, viewport and existing occlusion configuration. Chrome is unused.

`contract.mjs` fixes one warm-up for each condition, then six three-condition blocks.
Orders are bare/mount/app, mount/app/bare, app/bare/mount, repeated twice. Each
condition occupies each position twice. This balances position, not every possible
predecessor or successor. No ordering, retries, sample replacements or stopping rules
depend on measurements. All planned slots remain explicit when incomplete.

- **bare** loads one otherwise empty static HTML page from the existing server and
  fetches `/api/file?path=minified-2mib.txt` without mounting the text.
- **mount** performs the same request and JSON read, then appends the complete content
  as one Text node in a plain, horizontally scrollable preformatted line and reads root
  and preformatted-element geometry. This is an intentionally minimal rendering control,
  not the app's renderer.
- **app** follows the original minified Source path and retains the original stock
  opening, layout, frame, scroll and footprint metrics. Only additive markers and
  bounded diagnostic task callbacks change the measured page.

The static control page uses the existing same-origin static mount: no proxy, alternate
server, API route, decode path or cache warm-up is introduced. The fixture remains the
stock 2 MiB single-line corpus generated from the pinned vendor source. The server
corpus hash, page content hash, character and UTF-8 lengths, exact selected API request,
and original 2,282,096-byte Resource Timing body counts must agree. The full parsed
JSON's canonical hash must match across all admitted conditions. The prior experiment
did not retain JSON response bytes, so this proves current semantic-payload equality and
the original wire count, not an independently known prior wire digest. Hashing and
serialization happen only after the timed page work.

## Task and asset receipts

Two bounded task probes run per page: an early rAF and the post-result rAF. Each records
rAF callback-entry time and independent Promise microtask, MessageChannel task and
zero-delay timer callbacks using the same page's `performance.now()` clock. These are
callback-entry times, not the timestamp argument supplied by the browser to a rAF
callback. The app's post-result probe observes the existing stock timer callback; it
does not replace or add another post-layout timer. Later stock scrolling calls do not
rearm the diagnostic probe. The native and page clocks remain separate.

There are no repeating heartbeats. Both channels are allocated before the marked rAF
callbacks, closed on delivery, and the entire receipt has a bounded event cap. After
timed work, a ten-second completion bound refuses missing callbacks. Export records all
raw timestamps, exact request identities, resource sizes and overflow state.

For `view-composition.js`, `plugin-sdk-views.js` and `view-header.js`, the app retains
Resource Timing rows, top-level execution entry/exit, and the asset loader's existing
loaded event. Entry and exit record the executing script's full `currentScript.src`; the
loader event records its full asset URL. Admission requires one same-origin script
resource per asset and exact agreement among these URLs. Duplicate resource instances,
including an ambiguous prefetch/script pair, remain in the raw receipt and refuse
attribution. The three assets are requested in parallel; JavaScript evaluation is
serialized. The response-to-entry interval includes possible parse, compilation and
queue delay; entry-to-exit measures synchronous top-level execution. Neither is the full
asynchronous compositor-load span already present in the stock profiler.

The existing initial `beginPreviewNavigation` call and the delayed loading-placeholder
callback receive start/end markers. The callback's null-placeholder early return also
gets an end marker. No disposal, placeholder HTML, pending-state rule or callback delay
changes. These markers identify whether synchronous placeholder/navigation work overlaps
the file continuation delay; they are not a change to preview behavior.

## Admission and interpretation

Page receipts require a finite positive document time origin. For the app, both
observers must report the same origin, selected request and stock opening/layout/frame
clock boundaries. The original phase validator remains in use. Fetch, JSON continuation,
preview, mount, layout and post-rAF markers must follow their actual source order.
Exactly one initial preview start/end pair and its retained-preview flag determine
whether a placeholder timer was scheduled; any observed callback must be paired and
finish before the JSON continuation clears it.

The app independently checks the mounted code element's own Text-node content against
the payload. Controls retain initial and final DOM receipts. The bare body must remain
empty; the mount must contain one preformatted element with one complete Text node, the
expected text digest, and positive client width with greater scroll width. The static
HTML ends at its closing tag to avoid parser-inserted trailing body whitespace. DOM
inspection and digest calculation happen after timed work.

Native receipt validation is extracted unchanged from the reviewed foreground contract,
apart from the new experiment ID. Missing activity fields, typed deactivation, key loss,
another application's activation during measurement, changed identity, overflow, hidden
pages, wrong viewport or missing diagnostic lanes refuse a capture. The real page record
and stock metrics remain retained. There is no exclusion for slow performance or high
observed load. The existing display, GUI ownership, power and bounded quiet-load
admission precede the fixed schedule; later load is recorded per capture.

The wrapper retains every completed record and explicitly reports missing slots. It uses
the existing stock capture bound, cleanup, and 25-minute total command bound. Every
block and condition is displayed, with medians restricted to complete blocks and the
number of such blocks reported. A global fixture, payload or extra-roster identity
ambiguity suppresses every comparable block and median while retaining raw rows and
their individual phase results. Incomplete data remain inconclusive. No p-value,
equivalence claim, release-performance acceptance or threshold adjustment is planned.

Expected discriminators:

- A long timer lane with a fast MessageChannel and microtask lane suggests
  timer-specific scheduling rather than continuous main-thread execution.
- Both task lanes delayed on the bare no-DOM page show that app assets and large-content
  layout are unnecessary for that delay on this host.
- Delays introduced by the minimal mount implicate rendering or its task scheduling; a
  negative minimal control cannot rule out app-specific DOM, CSS or compositor cost.
- Delays confined to the app direct attention to its exact execution spans, resource-to-
  execution gaps and synchronous placeholder work. Overlap is evidence of a candidate,
  not proof of causation by one asset.

MessageChannel is not a paint fence. Resource Timing is not a native network-process
trace. A fast microtask only shows execution before returning to the event loop; it does
not establish CPU availability throughout the gap. Different page startup ages, the
minimal control's deliberately different DOM/CSS, and variable hosted load remain
limits. The original native engine gate and CLI exp-152 hold remain unchanged.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
