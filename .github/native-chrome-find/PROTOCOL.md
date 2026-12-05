# Chrome native Find behavior pilot

Status: prospective hosted diagnostic; no launch or product change authorized by this
package. This is platform correctness evidence, not a timing comparison, release gate,
or authorization to repeat the full Bytes screen.

## Question and fixed scope

Does the exact pinned Chrome's native Find toolbar reveal the unique offscreen text
across two accent spans in one small fixture using `content-visibility: auto` and the
proposed block shape? The earlier successful WebKit pilot exercised production
`PageFind.search` and `WKWebView.find` in all six fixture cases. Its separate Chrome
Accessibility check established eligibility only. The prior synthetic `window.find`
refusal is preserved and is not relabeled as native user Find behavior.

`run.mjs` fixes one fresh Chrome profile, one fixture document, one preparation of
`auto256-accent`, and one controlled zero-to-one native Find transition. The document,
passive Range guard, payload, and clock injection are byte-identical to the admitted
WebKit behavior pilot. The fixture adds sentinel-absence reporting and delayed observer
arming; its rendered bytes and geometry stay identical. `reuse.json` records this
explicit derivation and pins the unchanged files and authenticated run. `fixture.js`
defines the line, block, and accent geometry and the unchanged twelve periodic clock
fetches. Only the single named case runs here. There are no timing pairs, retries,
alternative fixtures, or product installations.

Both the stock Chrome capture and this proof use a headed browser. This proof adds
explicit foreground activation and native Find-toolbar interaction. These conditions are
suitable for platform behavior validation and must not be pooled with layout timings.
`run.mjs` retains its actual launch flags. The approved immutable snapshot helper
additionally opens its existing blank readiness probes before and after the single Find
document; those are identity checks, not additional Find cases.

## Exact process and native action

`approved-host.json` fixes the signed Chrome code identity, runtime revision, macOS, and
toolchain. The unchanged `native-chrome-pin` helper copies the verified installed
application into a read-only APFS image. Its qualified Darwin sideband recovery is
preserved exactly. Missing or changed source bytes refuse; there is no browser update,
download fallback, or alternative version. The actual Find process must report that
runtime, the launched PID through CDP, and actual positive `lsof` mappings of the exact
snapshot executable and framework. Their observed and canonical paths must match; their
device, inode, change time, and size must equal the immutable snapshot's file stamps.
Missing mappings, another copy, and ambiguous duplicate basenames refuse. Unrelated
mapped paths are not retained. Start and end identities must agree.

`ChromeFind.swift` calls `AXIsProcessTrusted()` without requesting a prompt. An
untrusted result stops before Chrome preparation. The helper never changes TCC, system
preferences, another application, or the clipboard. It accepts only the owned Chrome
PID, exact snapshot executable, and fixed query. It requests activation of that process
and verifies the actual foreground PID and active state.

The helper posts native Command-F to the owned PID, verifies the focused native Find
text field and its native ancestry, then types an absent sentinel followed by the query.
Every observed prefix retains that sentinel. The exact wrong query must report
`No results`; the helper then pauses while the page proves the target is still offscreen
with zero scroll and arms without changing the DOM. After acknowledgment, the helper
rechecks the zero state, posts native Command-Left and Forward Delete, and reads back
the full query and `Result 1 of 1`. Thus no matching prefix can supply a stale positive
label or an earlier reveal. The virtual keycodes are the macOS `kVK_LeftArrow` and
`kVK_ForwardDelete` constants, with the Command modifier applied only to the former.

The retained ancestry must connect the actual focused field through the native Find
subtree to the focused, non-minimized browser window. That subtree is strictly below the
window, contains no web area, and contains three distinct identities for field, result,
and close button. Every recorded descendant must connect to that subtree by its actual
parent IDs; the complete field-to-window chain must contain no web area. The same
control identities must persist across the zero-to-one transition. The exact Chromium
revision and source blobs establishing these labels are in `ui-source-pins.json`. An
unknown locale, tree shape, unavailable Accessibility API, unobserved key delivery,
focus loss, or exceeded bound is an explicit inability or refusal. No DOM Find,
extension, CDP input, or JavaScript selection substitutes for the native action.

The documented
[PID-targeted event API](https://developer.apple.com/documentation/coregraphics/cgevent/posttopid(_:))
delivers the event to the specified process. The
[Unicode event API](https://developer.apple.com/documentation/coregraphics/cgevent/keyboardsetunicodestring(stringlength:unicodestring:))
can be ignored by an application framework, which is why successful injection alone is
insufficient: exact native field and result readback are mandatory. This is an automated
native-toolbar action, not a claim of a physical keyboard event.

## Independent page evidence

The initial receipt must show the target offscreen, scroll position zero, and a blank
collapsed selection that does not preselect the target. From the initial receipt onward,
the fixture does not set scroll position, mutate its DOM or CSS, focus the target, or
programmatically reveal it. It observes scrolls during sentinel entry too; any such
event prevents arming. The zero receipt must retain blank collapsed selection, no target
Range measurement, and only non-intersecting offscreen block receipts. Arming writes
only observer state and a clock receipt. A trusted positive scroll event and fresh
passive IntersectionObserver evidence that the target's known line lies inside the
viewport must already exist before the target Range is measured. The final Range must
then be inside the host viewport. `passive-reveal.js` enforces that order during
capture; `validate.mjs` independently replays it. A native match without that scroll and
reveal is a failure.

Chrome native Find highlighting need not be a DOM Selection. Selection remains in every
raw receipt; acceptance depends on the native toolbar's exact unique result and the
independently observed target text and reveal. This distinction is explicit and does not
change the old screen's contract.

Every page receipt must retain the injected document token, the one sampled time origin,
unchanged Document and Performance object identities, the persistent mark, one exact
navigation, and the same monotonic timing axis. Fresh `timeOrigin` getters are
diagnostic and may differ. All clock fetches require their exact body, route, unique
ResourceTiming entry, and ordered before/start/response/end/after relative timestamps.
No arbitrary clock tolerance or navigation reset is accepted.

## Retention and decision

The hosted workflow grants read-only contents permission and pins actions by full
commit. It compiles only the diagnostic helpers on the ephemeral runner, creates the
approved virtual display, and uses task-specific caches. AX calls, tree traversal,
native waits, process startup, output, and the total pilot have fixed bounds in the
runner and helper. Cleanup signals only the owned process group; failed cleanup,
snapshot verification, or detach refuses admission.

All partial page records, native UI attempts, stderr, compile output, server request
receipts, snapshot identities, exit statuses, and the final refusal are uploaded on
failure. `retain.mjs` replays `admission.mjs`, so a runner success cannot override
failed end-of-run identity or cleanup. The archive records the hosted run and attempt
and hashes every member. External artifact authentication remains required before
interpreting it.

A positive result supports only native Chrome Find on this exact small fixture and block
shape. It removes the particular platform-behavior uncertainty; it does not validate the
actual full product's complete Find, paging, or scrolling surfaces, and does not clear
any performance hold. An inability supplies a bounded setup diagnosis without another
full screen. A valid native match without reveal warrants a focused platform
investigation before changing the proposed block size. No result authorizes a product
merge or changes release thresholds.

The earlier paired WebKit Bytes results remain evidence for preparing a focused fix. A
subsequent timed layout study must be separately frozen with the stable document
identity contract, exact payload semantics, and a clearly labeled same-engine text and
Range invariant; it must not describe `window.find` as native user Find.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
