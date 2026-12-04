# Plan: Rich Rendered Comparisons and Persistent Change Cues

**Status:** Active; design and implementation are tracked by `mb-oj6w`. The first
implementation layer covers the added-file rail (`mb-si50`) and translucent table
surfaces (`mb-xkr0`). Rich objects (`mb-o6p4`) and commit parity (`mb-vpp6`) follow.
Each PR receives delegated review before merging.

**Progress:** The first code layer implements the shared rail and translucent table
fills, with browserless status/Source checks and focused Chrome paint checks.
The Mermaid layer preserves complete diagram input and mounts the shared isolated
renderer in Diff, Excerpt, and Full.
Its browserless session covers visibility and disposal, and its Chrome harness compares
the same bytes with standalone rendering.
These layers still need their full integration handoff gate.
Side-bound images, complete Full Documents, math, and commit parity remain follow-ups.

**Date:** 2026-12-04

**Author:** Metabrowser maintainers with agent assistance

## Goal

Rendered comparisons show the document’s supported objects, including changed objects,
while Source remains available for inspecting the exact textual change.
Full shows the complete new document at the comparison revision.
An added file keeps a green leading rail in every presentation and format, including
loading and fallback states.

The presentation chooser remains **Diff | Excerpt | Full**. The independent file format
chooser remains **Rendered | Source**. Diff shows both sides; Excerpt shows the new side
near changes; Full shows the whole new side.
This applies to pull requests, stacks, and commit comparisons.
A patch without complete blobs cannot promise Full.

## Current State and Evidence

The initial observation used runtime `c28b4a061aedfe261b8632843956265df4a4bf74`. The
first implementation starts from `5c450ac3585754cbfd111983e6e95999c396bb16`.

| Surface | Current controls and behavior | Missing work |
| --- | --- | --- |
| PR Changes and stack Changes | Presentation chooser; Split/Unified in Diff; Rendered/Source for Markdown, YAML, JSON when a rendered route is supplied | Rich Markdown objects in rendered comparisons; complete Document rendering in Full |
| PR Docs and stack Docs | Same presentation and format choices; Unified fixed; Full preferred, with bounded excerpt fallback; own `github.docs.show` preference | Same rendering gaps; shared `DOCS_DRAWING` already owns defaults |
| Commit comparison | Shared presentation and source-layout controls; Full source reads the comparison revision | No `rendered_route` supplied, so eligible documents have no Rendered/Source chooser |
| Standalone Document | Document/Source views; shared KPress renderer; Mermaid enhancement | Inert math and code are less rich than trusted rendering; inert Mermaid layout isolation remains tracked separately |
| Standalone patch | Diff/Excerpt source, no Full | Render complete objects only when their complete source is available; never invent missing context |

Code owners:
[`diff/index.js`](../../../../src/metabrowser/builtin_plugins/diff/index.js)
`markdownLayer`,
[`diff-view.js`](../../../../src/metabrowser/builtin_plugins/diff/diff-view.js)
`mountDiffView`,
[`diff-drawing.js`](../../../../src/metabrowser/builtin_plugins/github/diff-drawing.js)
`DOCS_DRAWING`, and [`git-panel.js`](../../../../src/metabrowser/static/git-panel.js)
`mountCommitDiff`.

Source switching is already substantially implemented: a file’s format choice survives
presentation changes; slow rendering falls back to Source without later replacing it;
permanent refusal keeps Rendered visible but unavailable with a reason.
The chooser exists only after the rendered layer is supplied and loads.
Preserve these properties; do not add another mode or duplicate a toolbar to satisfy the
request.

The synthetic Chrome observation used identical final bytes containing a changed Mermaid
flowchart and an unchanged flowchart.
Standalone `/view/parity.md` under `--untrusted` drew two loaded images.
Production `mountDiffView` with Docs options and the production Full projection drew
both as code, with no diagram markers and no console errors.
The final bytes had SHA-256
`cf30c174d3bfb7bb0b5380c1c499f182bc75c7d800d83a763e31857e6a59509d`. This was a synthetic
renderer harness, not a live PR endpoint test.
`GET /api/kpress/render?path=parity.md&view=rendered` returned two inert Mermaid markers
and no diagnostics. Three focused projection tests passed because they currently pin
plain code, math-as-text, and ordinary additions.

At the initial observation, the comparison parser set diagrams and math off and cleared
fence languages in
[`markdown_projection.py`](../../../../src/metabrowser/diff/markdown_projection.py).
[`pull_rendered_diff.py`](../../../../src/metabrowser/builtin_plugins/github/pull_rendered_diff.py)
`_view_answer` only selects existing blocks.
Its API `view=full` is also used by **Expand unchanged sections** in Diff: it means
complete comparison coverage, not the UI’s complete new Document.
Do not silently repurpose it.

## Design

### Preserve Two Independent Choices

Keep presentation state at comparison scope and format state at file scope, using the
existing controllers.
Source remains selectable before, during, and after a rich render, and after a parse
error or refusal. A renderer changes its own content only; it cannot remove the format
control or alter the comparison revision.

Recognize eligible textual formats from the file sides, as `renderedFormat` already
does. Name unsupported or unavailable rendering explicitly.
Binary images have no truthful text source diff: their existing binary notice is a
separate capability boundary, not a reason to invent text.
This stack covers images embedded in Markdown; standalone binary-image comparison
previews require a separately specified representation.
Existing PDF preview cards keep their current behavior.

### Bind Objects to Their Side

Use the admitted comparison, file ID, and side as the inputs to rendering.
Resolve the blob, document path, relative links, and assets from that side together.
The browser must not submit an arbitrary repository path or substitute the current
working tree.

Current restrictions are explicit:

- [`Snapshot.reference`](../../../../src/metabrowser/builtin_plugins/github/pull_snapshot.py)
  rewrites new-side images to `pull-image`, whose handler reads only `snapshot.head`.
  Raster image types are bounded by `_IMAGE_TYPES`; SVG is intentionally excluded.
- [`markdown_projection._html`](../../../../src/metabrowser/diff/markdown_projection.py)
  replaces removed images with alt text and removed links with spans.
  Local references have no old/new discriminator.
  Restoring removed images without changing this contract would show the wrong revision,
  or fail when an asset was deleted.
- [`markdownTargets`](../../../../src/metabrowser/builtin_plugins/diff/diff-markdown.js)
  admits only the comparison’s exact image route plus its encoded path.
  New document links open locally only while the server shows that head; otherwise they
  use an exact external head link when available.
  Content must not switch the server’s pin.

Add an explicit side to the existing reference binding and image route, validated
against an already admitted pair.
Removed blocks use the old document path and base tree; added and context blocks use the
new path and head tree.
Preserve admission, byte limits, path-codec checks, no symlink traversal, image types,
and no-store response behavior.
Remote Markdown images continue to follow the shared remote-image preference.

Treat Mermaid and math as whole rendered objects.
A changed object’s old and new instances can each render inside the existing red and
green block bands; exact character edits stay in Source.
Never feed `<ins>`/`<del>` markup or a partial hunk into a diagram parser.
Preserve each complete object’s original source and source-line range in the projection,
from the same parsed token that produced it.
Add a small typed object payload or an inert marker contract, not a second Markdown
parser or a generic rendering framework.

### Share Document Enhancements and Trust

Comparison content is untrusted even beside a trusted checkout.
Preserve inert HTML on both server and client.
Use the shared Markdown diagram adapter with `isolated: true`: Mermaid lays out in the
existing restricted frame, then the page receives an image.
Keep host-controlled sanitizer settings, source controls, theme updates, error fallback,
and disposal. Objects added by a fetched fold or a newly drawn chunk must receive the
same enhancement and disposal lifecycle as the initial content.

Math needs a specific safe contract.
KPress emits TeX with MathML and an optional KaTeX enhancement; the current inert
allowlists drop MathML, classes, and data attributes, and inert renders omit script
entry points. Simply setting `math="auto"` is insufficient.
Retain source plus inline/display semantics, then let trusted host code use the
installed KPress math renderer under explicit safe settings.
Verify its actual API before selecting placement; if it cannot produce policy-safe
output in the page, isolate it.
Keep readable source on unsupported syntax.
Do not admit arbitrary author MathML, classes, styles, or scripts.
Apply the same enhancement to inert standalone Documents and comparisons.

Full needs a distinct complete-document render, obtained from the admitted new blob and
mounted through shared Document placement/enhancements.
Extract the useful result-mounting portion of the ordinary Markdown renderer if
necessary; do not fake a file context that fetches the live checkout.
Preserve document-level footnotes, heading links, frontmatter, relative images, and
print readiness.
Keep source ranges or heading identity available for the existing scroll
anchor.

Preserve bounded work and current long-document fallbacks.
Reuse the existing chunk owner for safe document partitions if a complete render is too
large to mount at once; obtain those partitions from the complete parsed render so
references and footnotes are resolved once.
Do not replace windowed rendering with an unconditional whole-document DOM mount or
raise a limit without measurement.
A render request distinguishes complete Document from comparison coverage, and caches
include representation, side, revision, and renderer identity.
PR and stack admission remain wrappers around the shared rendering functions.

### Keep the Added-File Rail Independent of Content

The current green cue is partial: source added-line gutters and Markdown added-run bands
already use `--diff-add-gutter`, derived from `--status-success`. Their existence
depends on mounted rows.
The shared file section itself carries no semantic added-file rail.

At `renderFileSection`, derive the section’s change-kind attribute directly from the
validated manifest `change.kind`. Paint one leading rail for `added` on that shared
card, using `--diff-add-gutter` and `--diff-change-gutter-width`. It survives collapsed,
pending, empty, refused, virtualized, Rendered, and Source bodies.
The existing A status remains the non-color cue.
A modified file whose visible hunk contains only additions is not an added file; neither
is a rename or copy.

Use paint-only decoration at the existing leading edge so switching format moves no
text. Avoid doubled rails where source gutters or rendered bands meet the card rail;
retain changed-row fills and precise marks.
Respect the existing card clipping, sticky bar, forced-colors behavior, and Markdown
margin-collapse rules.
One implementation in the shared diff card covers PRs, stacks, commits, and patches by
construction.

### Compose Table Surfaces with Change Tints

Rendered table headers and alternating rows currently paint opaque neutral fills over
the change band.
In a rendered diff, use translucent neutral fills that retain the header
and alternating-row distinction while letting the green or red band show through.
Compose each layer with alpha; do not replace the underlying change tint with a
separately calculated table color or put opacity on text or the entire table.

Scope this treatment to rendered diff tables.
Ordinary Document tables retain their current colors and contrast in light and dark
themes. Reuse the existing document palette through named diff tokens, keeping cell
borders, typography, spacing, and source tables unchanged.
Measure actual browser paint, including unchanged rows, added and removed tables, and
standalone tables, rather than testing copied color literals.
This change belongs with the shared rail and needs no rendering or route contract
change.

## Implementation Stack

Each numbered layer is one PR and an acceptance boundary.
Use a formal stack, with independent delegated review on every exact PR head; security
review is required for the layers that change untrusted content or resource admission.
Keep each layer’s guide and validation current after a lower layer changes.

1. **Added-file appearance and Source contract.** Implement the manifest-derived rail in
   the shared card and translucent table headers and alternating rows in rendered diffs.
   Keep standalone table appearance unchanged.
   Exercise the existing format switch through every presentation and loading/refusal
   transition, fixing a concrete failure if found.
   This can land first without renderer or route changes.
   It does not claim commit rendering is implemented.
2. **Rich Mermaid in PR/stack comparisons.** Preserve complete diagram source and mount
   isolated diagrams in Diff, Excerpt, and Full.
   Keep the source comparison intact.
   Existing comparison blocks, folds, bands, and chunk owner stay in place; no new
   whole-document API is needed here.
3. **Side-bound images.** Bind removed and added images to their actual revisions
   through explicit side-aware snapshot references and image-route admission.
   Keep this resource contract separate from Mermaid, which consumes only its fence
   text.
4. **Complete Full Documents and shared inert math.** Add the distinct complete-document
   response and shared result mount, then connect Full to it.
   Add safe math enhancement shared with standalone inert Documents; check code
   highlighting against the same trust policy, without promising trusted active output
   from untrusted HTML. Reconcile `mb-oj6w`, `mb-we29`, and the diagram isolation
   follow-up `mb-htyq` with what shipped.
5. **Commit comparison parity.** Expose the same render capabilities through the diff
   plugin’s admitted Git comparison route and pass them from `mountCommitDiff`. Reuse
   the rendering and side-binding functions, leaving GitHub admission in its plugin.
   Full, Source, rich objects, and the rail then use the same UI implementation across
   commit, PR, and stack surfaces.
   Patch-only content retains explicit capability limits.

Layer 1 is the safe narrow first delivery.
Layers 2 and 3 may be combined only if their combined untrusted-content and
complete-document contract remains independently reviewable; do not split out unused
APIs merely to make smaller PRs.

## Verification and Handoff

Use one public synthetic repository with an added document, a modified document with
changed and unchanged objects, a renamed document with relative assets, and a deleted
asset. Give base and head versions of the same image visibly different contents.
Include an old-only image and diagram, invalid Mermaid, inline/display math, code,
frontmatter, footnotes, an empty added document, and a late object in a long document.

- **Model and CLI:** Extend the projection tests and `cli-github-pull-rendered` and
  `cli-github-pull-rendered-views` route goldens.
  Prove that old and new assets resolve to their intended blobs even after the served
  pin changes; wrong-side, expired, unknown, traversal, and symlink requests refuse.
  Add a golden for the complete Document response and commit rendering; register every
  new route in the parity registry and route map.
- **Browserless UI:** Extend `diff-markdown-session`, `diff-current-session`, and the
  shared diff behavior tests.
  Pin independent presentation/format state, authoritative added-file status, deferred
  content, refusal, Source recovery, chunk/fold mounting, cancellation and disposal.
  Assert invariants, not copied colors or class lists.
- **Focused Chrome:** Extend the current diff and Markdown diagram harnesses.
  Inspect actual loaded images and diagram geometry on each side; render the same final
  bytes standalone and in Full.
  Verify math is visible and readable.
  Measure the rail at the card edge and text positions across modes, light/dark and
  forced colors, collapsed, pending, fallback, empty, and long-document states.
  Compare rendered table header and alternating-row paint over added and removed bands
  with neutral tables; confirm the same stylesheet leaves standalone tables unchanged.
  Check Source remains reachable and renderer input cannot make forbidden requests,
  including same-origin API requests.
- **Docs and release:** Update the diff interface reference, GitHub reference,
  architecture/parity tables, and the Mermaid plan’s outdated exclusion of diagrams in
  rendered diffs. Update the general diff plan and link the implementation beads when
  this draft is promoted.
  Add a CLI changelog fragment per user-visible layer.
- **Gate:** Run each layer’s focused checks and `make verify`, then delegated review and
  CI at its exact head.
  The first rail PR can merge independently once its own gates pass; later layers remain
  explicit unfinished work until their acceptance cases pass.

## References

- [Diff interface](../../architecture/arch-plugin-diff-interface.md)
- [Rendered diff spacing](../../../design-system.md#rendered-diff-spacing)
- [Diff pipeline](../../architecture/arch-diff-pipeline.md)
- [GitHub rendered Markdown](../../../reference-plugin-github.md#rendered-markdown-in-changes)
- [General diff plan](plan-2026-08-17-general-diff-rendering.md)
- [Mermaid plan](../done/plan-2026-08-21-mermaid-diagram-rendering.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
