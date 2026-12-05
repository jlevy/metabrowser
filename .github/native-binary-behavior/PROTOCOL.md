# Native Bytes Clock and Find Behavior Pilot

Status: prospective, hosted only, diagnostic only. One WebKit document is scheduled;
there are no performance pairs, retries, replacements, or release decisions. Both failed
Bytes campaigns remain refused. The original native gate, 84-capture block-count screen,
and exp-152 hold are unchanged.

## Questions and Scope

The recovery campaign found two different observer problems. Fresh WebKit
`performance.timeOrigin` readings differed by several milliseconds within an apparently
unchanged page. Chrome `window.find` selected the synthetic target but did not reveal
it. These observations do not establish a product regression or validate native Find.

The clock probe records one document-start UUID, the actual document and Performance
object identities, one sampled origin, and one persistent Performance mark. Every
receipt must retain them. Fresh origin readings remain raw diagnostics. They are not
subtracted from relative timestamps or admitted using an invented drift tolerance. Each
of the fixed fetches must have one exact same-origin Resource Timing entry between its
before/after monotonic samples. Navigation callbacks, URL, visibility, and page exit
events independently reject document replacement or interruption.

The native host compiles the unmodified production `PageFind.swift` from the source
commit in `provenance.json`. Its `search` method calls public `WKWebView.find` with the
production direction, case, wrap, and selection behavior. The host uses a fresh,
nonpersistent standard WKWebView. It does not build or install Metabrowser, and does not
claim to reproduce its whole shell or stock performance workload.

## Fixed Functional Fixture

`fixture.js` defines the complete roster and dimensions. Every case has equal line
content apart from its unique search marker, with the target at the same logical line.
The cases cover visible blocks as a positive control and automatic content visibility
with either block size, first for plain text and then for a marker split across accent
spans. The style uses the same relevant block visibility and intrinsic-height mechanism
as Bytes. This small fixture is not a replacement for the three product payloads.

Before native Find, an IntersectionObserver supplies the containing block's geometry;
the probe does not synchronously measure the target Range. Every target, including the
visible-block controls, must start below the scroll container with a blank collapsed
selection. After the native completion callback, the probe records selection and passive
receipts at fixed frame checkpoints. Re-observing the block requests a fresh
intersection receipt without synchronously measuring its text.

A target Range geometry read is permitted only after a browser-emitted trusted scroll
event, positive container movement, and a subsequent passive receipt at that same scroll
position. The receipt must put the target's logical line, calculated from the block's
unchanged position and fixed line height, inside the visible container and viewport.
Until then, Range geometry and reveal remain unverified. The final Range rectangle must
confirm full visibility without changing the recorded scroll position. A fabricated
visible rectangle with no scroll is refused. Event trust identifies a browser-emitted
event; it is not a claim of physical keyboard or mouse input.

Native match success, the unique selected text within the fixture, full target reveal at
the last checkpoint, an unchanged DOM, and active visible native ownership are all
required. Native before/after labels and finite timestamps must preserve the sequential
case order, and the final page must still name the last case. There is no
probe-initiated scroll, automatic reveal fallback, text replacement, CSS change, or
retry after Find. The next case is constructed only after the prior case's observations
finish.

The separate fixed clock-fetch sequence runs on this same page. It imposes small known
observer work, and no durations are used to compare product performance. Server receipts
retain each delivered resource's exact bytes and digest. The validator rejects
duplicate, missing, reordered, or mismatched fetch receipts and impossible relative
chronology.

## Chrome Boundary

The executable calls `AXIsProcessTrusted()` without options before opening the WebKit
window. This is an eligibility observation, never a permission prompt or a TCC change.
Chrome is not launched. An unavailable permission is retained as useful refusal
evidence; an available permission also leaves Chrome Find unverified because a
trustworthy native menu, query, match, and viewport adapter is not implemented here. No
scripting API is substituted for that user action, and no extension or browser flag
changes its conditions.

The exact pinned Chrome source explains why the APIs must be distinguished:
[`LocalDOMWindow::find`](https://github.com/chromium/chromium/blob/1de57fa19722fa6d6841d4f596c394d015580656/third_party/blink/renderer/core/frame/local_dom_window.cc#L1656)
uses the Editor selection path, which attempts `RevealSelection`.
[`TextFinder`](https://github.com/chromium/chromium/blob/1de57fa19722fa6d6841d4f596c394d015580656/third_party/blink/renderer/core/editing/finder/text_finder.cc#L899)
has a distinct asynchronous activation, layout, and scroll path for browser Find. The
earlier scripting failure remains a real observed refusal; it is not relabeled a
successful native search.

## Host, Retention, and Decision

The workflow runs once on an ephemeral hosted Apple silicon Mac with the same pinned
macOS, Xcode, and WebKit versions as the refused campaign. The approved temporary
display helper and foreground observer are reused; their only observer change is the
experiment identifier. The host retains active/key/visible/PID receipts and refuses
exposure loss. Only the hosted display is temporarily adjusted. Task caches and
compilation output use runner scratch. No user machine is accessed. GitHub has read-only
contents permission; no product artifact, package, or dependency installation is needed.

Every setup failure, compiler result, partial native record, Accessibility observation,
server receipt, and validation failure is retained. A successful result means only that
the small WebKit fixture exercised the production Find API and that the new clock
identity contract survived this one page. Chrome Find, full Bytes behavior, the
candidate timing effect, and release qualification remain unresolved. A failure must be
diagnosed from the preserved record before another prospective run. There is no
automatic launch of the 84-capture screen.

The clock interpretation is supported by upstream
[`Performance.cpp`](https://github.com/WebKit/WebKit/blob/main/Source/WebCore/page/Performance.cpp#L152)
and
[`GenericTimeMixin`](https://github.com/WebKit/WebKit/blob/main/Source/WTF/wtf/GenericTimeMixin.h#L118):
the getter converts the fixed monotonic origin to wall time using fresh clock samples.
This source mechanism supports the diagnosis; it does not identify the exact compiled
WebKit source revision from a bundle version alone.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
