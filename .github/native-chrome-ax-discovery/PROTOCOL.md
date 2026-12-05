# Chrome Find Window Discovery

Status: prospective hosted discovery only. This package does not authorize launch,
retry, product changes, native Find validation, or performance qualification. It leaves
the frozen Find proof, its refusal, and the full Bytes screen unchanged.

## Question and Scope

The preceding Chrome pilot stopped after Command-F because the focused Find field's
parent chain encountered an `AXWindow` different from the application's
`AXFocusedWindow`. It typed no query. The failed chain was not retained, so the evidence
could not distinguish an attached Find child window from another native window.
`reuse.json` identifies that authenticated run and pins the reused inputs.

This discovery has one owned Chrome profile, one navigation to the same reviewed
synthetic accent fixture, and one native Command-F key pair. It reads Accessibility
relationships before the key pair and after a fixed settling interval. No query is
typed, no native Find result is requested, and no target Range geometry is read. The
fixture and passive observers are unchanged from the frozen proof. Their query arming
function is never called. The document must retain zero scroll, offscreen target,
unchanged DOM, and the original document token and clock.

## Owned Process and Page

The unchanged snapshot helper verifies the approved signed Chrome source and mounts its
copy read-only. The actual discovery process must have the exact runtime and two actual
executable/framework mappings, with canonical paths and file stamps matching the
immutable snapshot. Start and end identities, process cleanup, and snapshot detach must
pass. The helper's blank readiness probes are identity checks, not discovery repeats.

Before native inspection, CDP must show exactly one page target with the exact loopback
fixture URL and a normal browser window. Its target, main frame, and browser-window
identity must match the loaded fixture. After the first AX snapshot, the native helper
waits without posting any event. The parent verifies the complete AX recipient scope and
rereads CDP, requiring the same exact page and window with no intervening navigation.
Only then does it authorize the single key pair. Swift rereads the actual focused and
main window, focused element, window roster, exact page URL, ownership, and reciprocal
path edges. It rechecks the recipient roots last, immediately before the event. Any
missing, changed, or ambiguous pre-event scope aborts without Cmd-F. A pre-existing
focused Find field also refuses the action. These are sampled identity checks, not an
atomic lock on the window system.

The identities must remain stable after inspection too. The browser-window number is
retained as a CDP fact; it is never assumed equal to an Accessibility or AppKit window
identifier.

`ChromeAX.swift` checks the owned executable, PID, regular activation policy, actual
foreground PID, and active state. It may activate only that owned process. It uses
`AXIsProcessTrusted()` without a permission prompt and never changes TCC, system
preferences, clipboard, or another application. The only generated keyboard events are
the fixed Command-F down/up pair targeted to that PID.

## Actual Accessibility References

The native adapter retains the application's focused window, main window, focused
element, and bounded window roster. For encountered owned elements it retains actual
parent, window, and top-level references, roles, and bounded child references. Each read
includes its API status; absent and unsupported attributes remain explicit.

Opaque IDs come from `CFEqual` comparisons within the one helper process, not guessed
window numbers or titles. A web area's URL is reduced to an exact-owned-URL comparison;
its content children are never enumerated. Native names are reduced to `Find` comparison
enums and field emptiness/length. Raw titles, descriptions, subroles, query values, and
other URLs are not exported. CDP retains the benign owned URL only when equal and
otherwise records a mismatch. Chrome and native stdout/stderr retain only stream counts
and digests, apart from the parsed redacted native receipt. Application menus are not
enumerated. Foreign references are identified by PID and not traversed.

Unknown or unreadable roles stop traversal before child reads. Every candidate web area
must have a readable URL comparison, and every traversed container must have a complete
readable child list. The sole exception is explicit `attributeUnsupported` for the
listed known leaf roles: Apple's AX contract requires `AXChildren` on elements that have
subelements. Other errors, malformed lists, unvisited children, and bounds cannot prove
uniqueness or authorize an event. Missing roles on the Find path also refuse a positive
finding. AX messaging timeouts apply to each object before reads, not only to the
application object. Every partial graph is atomically retained. The bounds and leaf
roles live in `ChromeAX.swift` and `validate.mjs`.

An explicit attachment finding requires:

- A unique observed `AXWebArea` URL equal to the sole CDP page's exact URL in both
  snapshots, with the same web-area and browser-window identities.
- Reciprocal actual parent/child links from that web area to a non-minimized native
  window in the owned application's window roster, agreeing with its `AXWindow`
  reference.
- After Command-F, a focused empty native Find field with reciprocal actual parent/child
  links to that exact page window. This chain may contain an intermediate native window,
  but may contain no web area or foreign PID. Its first window must agree with the
  field's `AXWindow` reference.

Matching PID, title, approximate geometry, focus, or numeric window IDs alone cannot
establish attachment. A truncated graph cannot establish the finding. If the platform
does not expose the required links, the retained result is **unassociated**. Discovery
does not invent an attachment or relax the existing Find proof.

## Retention and Decision

The workflow is hosted-only, grants read-only contents permission, and pins actions by
full SHA. Its temporary display, build outputs, browser profile, and caches stay on the
ephemeral runner. It compiles the diagnostic helpers before browser preparation. Failure
or inability preserves redacted native partial graphs, stream digests, API errors, page
and CDP identities, server receipts, snapshot identities, and cleanup outcomes. The
final artifact includes member hashes and exact hosted run/attempt/head; cleanup failure
has an explicit terminal status even when interrupted. External artifact authentication
is required before interpretation.

A completed workflow may report either explicit attachment or unassociated windows. Both
are discovery results. Neither exercises native query matching or proves Find scrolling,
and neither changes a release hold. Explicit retained attachment could support a
separately reviewed adjustment to the future native Find proof's window guard. Missing
attachment is a concrete automation limitation and supplies no product regression claim
or justification for another timing campaign.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
