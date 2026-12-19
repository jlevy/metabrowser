# Plan: Markdown Navigation Extensions

**Date:** 2026-08-13 (last updated 2026-11-14)

**Author:** Metabrowser maintainers

**Status:** Baseline link navigation and source-line fragments shipped.
Reserved query keys, alias lookup, mounted roots, and the navigation graph remain paused
and tracked in beads.
Configured static-site adapters, verified GitHub URL localization, bounded Obsidian
transclusion, and source-view line locations are implemented.
Line locations shipped as GitHub-style `#L` fragments (#235 and #239, on `main` through
#260) rather than through the reserved `_mb_` query namespace this plan first specified.
The earlier browser graph-analysis API was retired when Markdown parsing ownership moved
to KPress; it is not a current SDK surface.
Each section below distinguishes its delivered history from remaining work.

Remaining work includes:

- **Frontmatter alias lookup** (`mb-vjes`) — still an evaluation, not a commitment.
- **Explicit mounted roots** (`mb-hvze`) — multi-repository and cross-vault navigation.
- **Graph analysis** (`mb-614c`) — a bounded server route backed by a KPress-owned
  intent manifest, as described in
  [functional UI parity](../active/plan-2026-09-10-functional-ui-cli-parity.md).

The reserved `_mb_` namespace is still carried verbatim with no key interpreted;
`mb-npkt` implements the codec split when a feature first needs a reserved key.

## Context

The completed
[GitHub and Obsidian navigation baseline](../done/plan-2026-08-13-markdown-link-navigation.md)
provides one canonical `/view/<path>#<fragment>` route, exact standard Markdown
resolution, deterministic Obsidian wiki lookup, safe local resources, and a typed public
navigation boundary.
This phase adds adapters and knowledge features without weakening those defaults.

Ordinary Markdown links remain exact and repository-relative.
Every extension activates from explicit syntax, verified repository identity, or strong
project configuration.
Missing and ambiguous destinations remain visible rather than falling back to inventory
order, fuzzy matching, case folding, or traversal outside the active root.

## Document Layout

`mb-t0rp` aligns rendered prose with the Document tab’s start edge and the shared pane
gutter used by Source and PR headers.
The preview uses the same maximum reading width as the rendered README and PR
conversation. KPress supplies the table of contents, scroll-spy, and narrow overlay.
The Markdown host places the wide rail after the prose and keeps any thumbnail above the
text.
Overview aligns its panel stack with the same prose gutter and keeps its nested TOC
suppressed.

Verify with the
[reading layout playbook](../../qa/qa-2026-11-14-manual-browser-checks.md#markdown-reading-layout).

## Public Contracts

The mounted-root extension below is a proposed contract, not a field already supported
by the current SDK. Source-line locations shipped without a target field: the fragment
carries them.

### Project Context

Metabrowser derives read-only context from bounded local evidence:

- recognized static-site configuration filenames in the completed file catalog;
- GitHub repository identity, current commit, and current branch from local Git
  metadata;
- optional `.metabrowser/navigation.json` configuration beneath the served root.

The navigation configuration has a versioned shape:

```json
{
  "version": 1,
  "mounts": {
    "handbook": "docs/handbook",
    "service": "services/example"
  }
}
```

Mount names are URL-safe identifiers.
Mount paths are served-root-relative directories and must resolve inside the served
root. The file is data only: it cannot register code, plugins, or arbitrary routes.
Invalid configuration produces diagnostics and no mounts.

### Navigation Targets

`NavigationTarget` gains one explicit dimension: `root`, an optional configured
mounted-root identity.

Primary-root links retain `/view/<path>`. Mounted targets use `/view/@/<root>/<path>`.
Identity stays in the path, so a mounted root is a path sigil rather than a parameter.

Presentation uses the reserved query namespace defined in the
[browser URL grammar](../../architecture/arch-views-models-routes.md#browser-url-grammar):
Metabrowser owns keys beginning with `_mb_`, and every other key remains the document’s
and is passed through untouched.
Unprefixed keys are not available: an authored `?view=` belongs to the document, and a
repository whose own links carry one must not be read as issuing Metabrowser directives.

Source line locations are not query keys.
They are GitHub’s own fragments, `#L14`, `#L14-L20`, and `#L14C5-L20C8`, so a GitHub
permalink’s fragment works unchanged.
As on github.com, a fragment spelled as a line anchor is always one: it opens the Source
view at that line, and a document element whose id is exactly `L14` is not reached by
`#L14` (see the browser URL grammar).

The URL codec, browser history, public SDK, raw resources, complete-source reads, and
renderers all use the same target type.
Any parameter added here must preserve the seam’s invariant: removing every `_mb_` key
yields that content’s canonical URL.

## Implementation Work

### Configured Static-Site Adapters (`mb-d01n`)

**Status:** Implemented with pure resolver and rendered-link lifecycle coverage.

The Markdown plugin recognizes MkDocs, Docusaurus, and Jekyll only when the completed
catalog contains their root configuration files.
For a root-relative, extensionless published route whose exact repository target does
not exist, the adapter generates a bounded ordered set of source candidates.

Acceptance criteria:

- an existing exact file or directory always wins;
- an adapter runs only for its recognized project configuration;
- one existing candidate becomes a canonical `/view/` source target;
- multiple existing candidates are reported as ambiguous;
- incomplete catalogs retain an explicit pending state;
- a route with no adapter result keeps ordinary exact Markdown behavior;
- mount-scoped documents use only the catalog for their active root.

### Verified GitHub URL Localization (`mb-v5cz`)

**Status:** Implemented with bounded Git metadata discovery, pure URL localization, and
rendered-link integration coverage.
[In-App Link Resolution](../done/plan-2026-11-26-in-app-link-resolution.md) widens it to
the repository root, pull requests, commits, and the pull request list, and to every
surface that shows authored text, in `static/repository-links.js`.

Absolute `https://github.com/<owner>/<repo>/blob/...` and `/tree/...` links become local
only when their host and repository match the mounted Git context.

Acceptance criteria:

- a full commit permalink localizes only when it equals the mounted commit;
- a branch URL localizes only when it equals the mounted branch and is labelled as a
  working-tree view;
- a served subdirectory strips only its verified repository prefix;
- cross-repository, unknown-revision, tag-like, and malformed URLs remain external;
- query and fragment data preserve their ordinary meaning after localization;
- localized links retain native copy, new-tab, reload, and history behavior.

### Broken Links, Backlinks, and Graph Analysis (`mb-cl0b`)

**Status:** Previously implemented in the browser, then retired; replacement server
analysis remains planned.

The former Markdown-plugin API analyzed immutable catalog snapshots with the shared
resolvers and returned nodes, resolved and unresolved edges, backlinks, diagnostics, and
completeness. It is no longer exported.
The replacement must use KPress’s parser and sanitizer transaction rather than a second
Markdown grammar, following the
[current architecture](../../../dev-workflow.md#cli-and-functional-ui-parity).

Original acceptance criteria, retained as design history:

- standard Markdown and wiki edges use the same resolution rules as click-time links;
- analysis never changes click-time resolver state;
- file count, link count, aggregate source bytes, and per-file source reads are bounded;
- abort signals stop outstanding work and no live listener remains after disposal;
- incomplete catalogs or truncated scans remain explicit in the result;
- graph visualization remains a consumer concern outside the core resolver.

### Bounded Obsidian Transclusion (`mb-55ll`)

**Status:** Implemented and verified with deterministic source selection, safe KPress
rendering, recursive link enhancement, accessible failures, and shared lifecycle and
resource budgets.

Whole-note, heading, and named-block wiki embeds render through the existing safe KPress
boundary after deterministic wiki resolution.

Acceptance criteria:

- whole-note, heading-section, and named-block embeds select source deterministically;
- nested embeds share limits for recursion depth, document count, aggregate source
  bytes, and elapsed time;
- a path-and-location cycle produces an accessible error instead of recursion;
- every fetch and nested renderer is aborted and disposed when its parent view leaves;
- missing, ambiguous, oversized, timed-out, and unsupported embeds remain visible;
- embedded links use the same canonical navigation and mounted-root identity as their
  source note.

### Source-View Line Locations (`mb-281d`)

**Status:** Implemented in #235 and #239 (on `main` through #260) as fragment anchors in
the shared Source view: a line gutter, `#L` highlight and scroll, click and shift-click
anchoring, and a keyboard slider, in `static/plugin-sdk-views.js`
(`MetabrowserSourceLineAnchors`), pinned by `tests/dom/source-line-anchors-session.js`
and `cli-ui-source-line-anchors.tryscript.md`. The fragment is the only state, so it
does not use the reserved query namespace or a `sourceLines` target, and a heading whose
id is `L14` yields to the line anchor.

Original acceptance criteria, retained as design history:

- line ranges validate positive, ordered, bounded integers;
- canonical URLs use `_mb_view=source` and `_mb_lines=<start>-<end>` and round-trip
  through the codec;
- the codec splits reserved keys from passthrough keys once, sorts reserved keys for one
  canonical spelling, and keeps a pinned key that matches the current default;
- removing every `_mb_` key from a source-location URL yields that file’s canonical URL;
- an unrecognized `_mb_` key reports a visible diagnostic instead of being passed
  through as document metadata;
- source renderers expose stable line elements, scroll to the range, and visibly mark
  it;
- changing only the line range updates the active source view without refetching the
  file;
- Markdown heading IDs named `L14` remain rendered fragments rather than source lines.

### Frontmatter Alias Lookup (`mb-vjes`)

Alias lookup is a lazy, bounded metadata index used only after deterministic wiki path
resolution returns missing.
It recognizes scalar, flow-sequence, and block-sequence `alias` or `aliases` values in
leading YAML frontmatter.

Acceptance criteria:

- exact, relative, root, basename, and suffix wiki matches keep precedence;
- one alias target resolves, duplicate aliases are ambiguous, and missing aliases stay
  missing;
- standard Markdown links never consult aliases;
- malformed frontmatter is skipped with diagnostics;
- index size, source bytes, and concurrent reads are bounded and abortable;
- aliases never cross a mounted root unless the authored wiki target names that root.

### Explicit Mounted Roots (`mb-hvze`)

Configured mounts provide stable identity for browsing several repositories or vaults
inside one served root.
The primary served root continues to work without configuration.

Acceptance criteria:

- mounted targets round-trip through `/view/@/<root>/<path>`;
- every mounted path and resource is mapped through one validated contained prefix;
- file catalogs can return immutable root-scoped snapshots;
- ordinary relative links remain inside their current mounted root;
- `[[root::Note]]` is the only automatic cross-root wiki syntax;
- unknown roots, traversal, and ambiguous cross-root targets remain explicit;
- browser selection may omit a tree row for mounted aliases but still renders the file
  and maintains history correctly.

## Shared Limits and Safety

All new limits are named constants close to their owning implementation.
The implementation adds no dependency.
Reads use the existing bounded `/api/file` and KPress routes.
Repository and navigation configuration readers cap file size and never expose local
absolute paths to the browser.

The following invariants remain mandatory:

- ordinary Markdown links stay exact and GitHub-compatible;
- parsed wiki syntax remains the only automatic trigger for Obsidian lookup;
- every local route and resource remains served-root-contained;
- adapters do not guess by filename case, inventory order, or fuzzy similarity;
- new renderer state has a disposal path and preserves native browser link behavior.

## Validation

- [ ] Pure URL, adapter, GitHub localization, alias, transclusion-selection, and graph
  contracts
- [ ] DOM lifecycle, accessibility, source-location, and nested disposal coverage
- [ ] Server tests for bounded Git context and navigation configuration
- [ ] GitHub, Obsidian, static-site, and mounted-vault fixture matrices
- [ ] Documentation and public SDK contract checks
- [ ] `make verify`

## References

- [Markdown link navigation research](../../research/research-2026-08-13-markdown-link-navigation.md)
- [Completed baseline plan](../done/plan-2026-08-13-markdown-link-navigation.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
