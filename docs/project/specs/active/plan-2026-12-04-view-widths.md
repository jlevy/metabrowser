# Feature: Consistent View Widths

**Date:** 2026-12-04

**Author:** Codex

**Status:** The shared layouts and Agents refinements are implemented in the draft
stack. Integrated CI passed.
Lower layers require fresh checks and review.

## Overview

Use the existing KPress reading measure wherever a reader follows continuous prose.
Give diffs, tables, logs, and operational dashboards the available pane width.
Make the choice explicit for each region of a mixed page, with shared ownership of
gutters, text insets, alignment, and overflow.

The shared contract is organized under
[Page Layout](../../../design-system.md#page-layout), with detailed rules for
[Reading Width](../../../design-system.md#reading-width),
[Rendered Markdown Layout](../../../design-system.md#rendered-markdown-layout), and
[Hiding the Navigation Pane](../../../design-system.md#hiding-the-navigation-pane).
This plan extends those contracts across the inventory below and fixes places where
independent wrappers produce different text widths or reading edges.

## Page-by-Page Changes

The shared shell will apply the pane gutter once and use the selected view’s layout for
its loading, ready, and error states.
The page header and tabs follow the same start edge as their body.
A whole reading view can center its reading group in focus mode when navigation is
hidden and the pane is wide enough.
A mixed page keeps its start edge as the reader moves between prose and data tabs.

| Page or tab | What the reader will see | Phase |
| --- | --- | --- |
| Codex and Claude folders → Agents | Usage lines up with the folder header. Above the charts, the recent-request feed sits beside the flow diagram in the rate column. Related models use shades of the Files Overview palette. Charts hold their frames during refresh, and the active and recent lists grow directly below them. | 1 |
| Codex and Claude folders → Sessions | The table and filters start at the same edge as Agents. The title comes first, followed by the provider in muted ink. Clicking a row opens its session when it has a destination. Wide tables scroll inside their own viewport. | 1 |
| Individual agent Session → Conversation and event/log presentations | The conversation moves from its independent centered column to the Session’s start edge. Message text uses the shared character target for its sans face. Right-aligned prompts stay within the transcript. Facts, relatives, and event or log rows use the work area. | 1 |
| Markdown → Document and folder → Overview | These are the reference reading views. The same README has the same prose measure in either place. In a wide pane, hiding navigation centers the reading group with its rail where applicable. A standalone wide table can use the documented wider space and scroll within its wrapper. | 1 |
| Commit detail | Align the summary, message card, and diff frame at a common start edge. Give the message’s actual text the shared reading measure after accounting for the card padding. The diff continues across the pane. | 2 |
| Pull request → Conversation | Start the description, comments, and review prose under the page’s common edge. Give the card text the shared measure and scroll inline review hunks inside their own blocks. The title and tabs keep their horizontal position when the reader opens Changes or Checks. | 2 |
| Pull request → Checks and stack → member/status lists | Checks can use the whole work area for long check names, status, and timing. Stack member details can expand into available space. Short metadata groups stay compact. | 2 |
| Pull request and stack → Guided Review | Keep notes and the outline at reading width. Give the diff excerpt the available comparison width. Lay out an incoming step at its destination widths before displaying it. | 2 |
| Patch, commit comparison, and PR/stack → Changes and Docs | Preserve the full-width comparison frame. Within it, rendered JSON and YAML use the available inner width with their change gutter. Rendered Markdown keeps its measured inner prose column. Split comparisons scroll inside the file when the two sides need more space. | 2 |
| SQLite and fsqlite → database catalog, Schema, and Info. Folder → collection catalog | Replace the fixed page caps with use of the available work area. Long SQL, names, and paths can use the space. Short field/value tables stay compact, and explanatory text uses the reading measure. | 2 |
| Tables → selected record | Give the value column and expanded nested data the available record width. When a narrow pane cannot fit both tracks, move the field label above the value at a measured threshold. The same plan applies to the shared record viewer for CSV, database, collection, and structured record tables. | 2 |
| Loading, unavailable, and failed views | Reserve the destination geometry before the view arrives. Keep an inline notice with its content and use the Source layout when a preview falls back to Source. | 1–2 |

The intent for Source and Raw JSON, ordinary data grids, plain and structured logs,
Files and Pulls lists, and media viewers is documented in the
[full inventory](#current-state-inventory-and-decisions).
Source, grids, and logs are regression references for wide work areas and local
scrolling. Images retain their intrinsic size within the pane, and PDF and HTML fill
their allotted viewers.
Standalone Treemap and Mermaid keep their current layouts while their wide-pane behavior
is measured.

## Goals

- Give equivalent prose the same usable text measure, including standalone Markdown,
  folder READMEs, pull-request text, commit messages, and agent conversations.
- Keep work surfaces useful in wide panes and usable in narrow panes, with local
  scrolling where content needs it.
- Keep page headers, tabs, and their body aligned under navigation changes, loading, and
  switching between prose and data.
- Account for every registered view and the shell surfaces outside registration.
  Keep that coverage checkable during implementation.

## Scope

The migration covers existing web views and the shared geometry they use.
The testing matrix includes the WebKit host, native window widths, and KPress print
behavior.

## Background

### Audit Boundary and Method

This inventory describes checkout `080a349b4` and compares in-flight surfaces with the
local `origin/main` snapshot `5abc194e6`. The audit uses source, prior measurements
recorded in source comments, and existing test assertions.
New browser measurements belong to the implementation baseline.

The inventory starts with the kinds and URL grammar in
[Views, Models, and Routes](../../architecture/arch-views-models-routes.md).
It reconciles every `[[view]]` in the
[built-in manifests](../../../../src/metabrowser/builtin_plugins/), follows
`registerView` into the renderer and CSS, then adds
[view composition](../../../../src/metabrowser/static/view-composition.js),
[shell selection and fallbacks](../../../../src/metabrowser/static/app.js),
[Git pages](../../../../src/metabrowser/static/git-panel.js), and
[native window surfaces](../../../../apps/macos/Sources/Metabrowser/). The registry
includes conditional offers, container children, and views loaded only on selection.

The usage meter and history inside Agents, the Session conversation presentation, and
the Log Tail plugin exist on the audited branch and are absent from the main snapshot.
They are marked **in flight** below.
Agents, Sessions, Session event inspection, and the original log views already exist on
that main snapshot. Use the current manifests and renderers when implementing this plan.
The [live-agent plan](plan-2026-12-03-live-agent-sessions.md) still describes some
proposed registrations that differ from this checkout.

### Existing Shared Geometry

| Owner | Existing contract | Implication |
| --- | --- | --- |
| [Shell styles](../../../../src/metabrowser/static/styles.css) and [width state](../../../../src/metabrowser/static/document-width.js) | `--doc-measure` resolves the persisted character target using the reading face’s calibrated advance. The KPress host bridges it into the document. | Reuse this measure and the existing setting. Host components must not read KPress’s shadowed `--kpress-measure`. |
| Shell `.content-body` and view headers | `--content-padding-x` supplies the outer pane gutter. Its window-based steps deliberately stay unchanged during a navigation toggle. | Charge this gutter once. A card’s internal padding is a separate length. |
| Shell `.preview-pane` | Named `kpress-doc` size container, stable scrollbar gutter, and the ordinary page scroll owner. | Measure available content space from the pane. Preserve explicit table, tree, and viewer scroll owners. |
| Shell `--reading-unit` and `--reading-inset` | An opted-in reading group centers in the wide band with navigation hidden. With navigation shown it starts at the pane gutter. Header, tabs, and body move together. | Extend this contract for reading pages. Do not add unrelated auto margins to their body alone. |
| [Markdown layout](../../../../src/metabrowser/builtin_plugins/markdown/markdown.css) and [Overview layout](../../../../src/metabrowser/builtin_plugins/folder/overview.css) | KPress owns card padding and document bands. The reading group can include a ToC or Overview legend rail. Top-level Document tables have a wider track. | Preserve the group geometry and the distinction between standalone and embedded tables. |
| Shell `.page-reading-column` | Caps a border box at the document measure plus navigation inset and an optional outer gutter. PR and commit cards instead use `--boxed-prose-padding-inline`. | The arithmetic names different inset owners. Measure the actual text box, then derive the cap from the inset the card really uses. |

### Design-System Organization

The documentation consolidation is complete.
It describes current behavior and preserves the existing section anchors.
Runtime width changes remain the implementation work in this plan.

| Material audited | Consolidated home | What remains specific |
| --- | --- | --- |
| Main View Gutter and Reading Width were inside Typography | [Page Layout](../../../design-system.md#page-layout), with their existing headings retained | Token derivation and gutter steps stay in their named subsections, with source and tests. |
| Navigation-aware placement was explained under the toggle interaction | [Alignment Within the Pane](../../../design-system.md#alignment-within-the-pane) | [Hiding the Navigation Pane](../../../design-system.md#hiding-the-navigation-pane) keeps the control, focus, key, and motion behavior. |
| Overview README measure and ToC clearance appeared in both Markdown layout and Aggregate Distributions | [Rendered Markdown Layout](../../../design-system.md#rendered-markdown-layout) | Aggregate Distributions keeps the legend’s own rail placement, labels, and distribution controls. It links to the document/card geometry. |
| Card padding and rendered diff insets were easy to confuse with the outer gutter | [Layout Ownership](../../../design-system.md#layout-ownership) and the current layout examples | [Boxed Prose](../../../design-system.md#boxed-prose) keeps its consumers and padding exceptions. [Rendered Diff Spacing](../../../design-system.md#rendered-diff-spacing) keeps block rhythm and change-band behavior. |
| Headers, PR/stack references, and data/viewer sections each expose only part of the layout | [Choosing a Layout](../../../design-system.md#choosing-a-layout), current examples, and links to the surface contracts | Header anatomy, mixed-page caps, native/viewer behavior, and component details remain at their owners. Branch-only Agents details stay in this plan’s inventory. |
| Page scrolling, local scrollers, pane sizing, and loading stability lacked a common entry point | [Responsive Layout and Scrolling](../../../design-system.md#responsive-layout-and-scrolling) | [Regions Keep Their Boxes](../../../design-system.md#regions-keep-their-boxes) keeps the loading and replacement contract. Component sections keep their overflow mechanics. |

- [x] Consolidate the current design-system layout guidance, retain its existing heading
  anchors, and define the documentation acceptance check below.

For each layout migration, update the design system’s current examples and the affected
surface contract in the same change, including its named source and layout test.
Remove any obsolete exception or proposal label once that behavior ships.
Keep shared gutter, measure, placement, and scroll ownership in Page Layout, and link
surface-specific guidance to it rather than restating those rules.
Acceptance includes resolving the edited document links and backlinks, confirming that
the documented current behavior matches the measured implementation, and running the
documentation and design-vocabulary checks through the repository handoff gate.

### Coverage Reconciliation

Each entry below is a manifest `kind/view` pair, using IDs rather than tab labels.
Group names point into the current-state inventory that follows.
The table plugin registers no view of its own.
Its consumers and nested record surface are included under Tables.

| Manifest | Registered pairs | Inventory group |
| --- | --- | --- |
| [markdown](../../../../src/metabrowser/builtin_plugins/markdown/manifest.toml) | `markdown/rendered`, `markdown/source`, `mermaid/diagram`, `mermaid/source` | Documents, Source, Media |
| [text](../../../../src/metabrowser/builtin_plugins/text/manifest.toml) | `text/source` | Source |
| [html](../../../../src/metabrowser/builtin_plugins/html/manifest.toml) | `html/preview`, `html/source` | Media, Source |
| [structured](../../../../src/metabrowser/builtin_plugins/structured/manifest.toml) | `structured/table` (Values), `structured/tree`, `structured/source` | Structured, Tables, Source |
| [delimited](../../../../src/metabrowser/builtin_plugins/delimited/manifest.toml) | `delimited/table`, `delimited/source` | Tables, Source |
| [folder](../../../../src/metabrowser/builtin_plugins/folder/manifest.toml) | `folder/overview`, `folder/treemap` | Folders |
| [softschema](../../../../src/metabrowser/builtin_plugins/softschema/manifest.toml) | `folder/table` | Tables |
| [sqlite](../../../../src/metabrowser/builtin_plugins/sqlite/manifest.toml) | `sqlite/table`, `sqlite/schema`, `sqlite/info` | Tables |
| [fsqlite](../../../../src/metabrowser/builtin_plugins/fsqlite/manifest.toml) | `sqlite-store/table`, `sqlite-store/schema`, `sqlite-store/info` | Tables |
| [diff](../../../../src/metabrowser/builtin_plugins/diff/manifest.toml) | `diff/diff` | Comparisons |
| [github](../../../../src/metabrowser/builtin_plugins/github/manifest.toml) | `pull-request/pull-request`, `pull-stack/pull-stack`, `pull-request-list/pull-request-list` | Review Pages, Shell |
| [agents](../../../../src/metabrowser/builtin_plugins/agents/manifest.toml) | `folder/agents`, `folder/agent-sessions`, `agent-log/session`, `agent-thread/session`, `agent-log/log`, `agent-thread/log`, `agent-log/charts`, `agent-log/raw` | Agents, Logs, Source |
| [unknown_jsonl](../../../../src/metabrowser/builtin_plugins/unknown_jsonl/manifest.toml) | `unknown-jsonl/log`, `unknown-jsonl/raw` | Logs, Source |
| [event_log](../../../../src/metabrowser/builtin_plugins/event_log/manifest.toml) | `event-log/timeline`, `event-log/latency`, `event-log/kinds`, `event-log/errors`, `event-log/raw` | Logs, Source |
| [log_tail](../../../../src/metabrowser/builtin_plugins/log_tail/manifest.toml), in flight | `text/tail`, `unknown-jsonl/tail`, `agent-log/tail` | Logs |
| [image](../../../../src/metabrowser/builtin_plugins/image/manifest.toml), [pdf](../../../../src/metabrowser/builtin_plugins/pdf/manifest.toml), [binary](../../../../src/metabrowser/builtin_plugins/binary/manifest.toml) | `image/preview`, `pdf/preview`, `binary/bytes` | Media, Source |
| [table](../../../../src/metabrowser/builtin_plugins/table/manifest.toml) | Shared table routes and renderer, no registered pair | Tables |

The architecture map’s `comparison` kind reuses `diff/diff` for commit selections.
Patch children, database tables, and store tables reuse their parent’s registered view
at an inner address.
Local files and pinned Git blobs share these renderers where the source offers them.
The planned `/compare/` routes add no current layout.
The map also repeats an older SQLite Info-only row.
Reconcile that duplicate with the SQLite manifest during implementation rather than
treating it as another view.

No built-in journal view is registered.
SQLite journal and WAL facts belong to Info, and fsqlite pending transaction envelopes
belong to store Info.
A journal file opened directly follows its classified file view.
Likewise, no standalone audio or video view is registered.
Direct raw assets and embeds retain their browser or document host’s layout.

## Current-State Inventory and Decisions

“Full” below means the available space inside the owning pane’s gutter.
It does not require a table’s short columns or an image to stretch.
“Reading” means a text box capped by `--doc-measure`, with its card padding accounted
for outside that text box.

### Documents, Source, and Structured Values

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| Markdown Document, trusted and inert | KPress card, app measure, pane gutter, navigation-aware reading group. [Markdown CSS](../../../../src/metabrowser/builtin_plugins/markdown/markdown.css), [inert renderer](../../../../src/metabrowser/builtin_plugins/markdown/inert-render.js) | **Keep reading.** Use this as the reference fixture for text width, card edge, and ToC behavior. Preserve authored text alignment. |
| Document tables, code, diagrams, and transclusions | Wide standalone tables can grow past prose with a trailing ToC rail. Nested tables and Overview embeds stay inside their host. Transclusions have their own box inset. [Markdown CSS](../../../../src/metabrowser/builtin_plugins/markdown/markdown.css), [diagram host](../../../../src/metabrowser/builtin_plugins/markdown/diagrams.js) | **Keep regional exceptions.** Wide blocks use their documented host space and local overflow. Audit nested transclusions for accumulated insets without changing KPress card geometry. |
| Frontmatter and structured fence disclosures | Values, Tree, and Source mount inside the document. Source and Tree have local scroll bounds. [Excerpt styles](../../../../src/metabrowser/static/styles.css), [fenced views](../../../../src/metabrowser/builtin_plugins/markdown/fenced-views.js) | **Keep embedded work regions.** Fill the disclosure’s content width, inherit its inset once, and never recenter independently. |
| Source for text, Markdown, Mermaid, HTML, structured, and delimited files | Shared source service, with Markdown’s frontmatter split. Full pane, code padding, fixed line-number gutter, horizontally scrolling code. [SDK renderer](../../../../src/metabrowser/static/plugin-sdk-views.js), [shell styles](../../../../src/metabrowser/static/styles.css) | **Keep full and start aligned.** Preserve exact text, line anchors, and local horizontal scrolling. Align the outer surface with Document’s outer edge, allowing its distinct inner code inset. |
| Raw JSON for agent, unknown, and event logs | Shared agent raw renderer displays bounded raw text in a code block. [Agent log renderer](../../../../src/metabrowser/builtin_plugins/agents/agent-log.js), [shell styles](../../../../src/metabrowser/static/styles.css) | **Keep full and start aligned.** Apply the same gutter ownership as Source and test long records. |
| Structured Values and Tree | Values uses a full-width fixed-layout node table or the shared record grid. Tree fills its host, virtualizes rows, and truncates row previews. [Structured entry](../../../../src/metabrowser/builtin_plugins/structured/index.js), [node styles](../../../../src/metabrowser/static/styles.css), [Tree CSS](../../../../src/metabrowser/static/structured-tree.css) | **Keep full and start aligned.** Preserve explicit preview truncation, expansion, copy, and Source access. A narrow row must not acquire an accidental page-level scroll owner. |
| Binary Bytes | Host removes padding. Its shared code block supplies the inset. JavaScript breaks byte lines at measured pane width and CSS prevents horizontal overflow. [Bytes CSS](../../../../src/metabrowser/builtin_plugins/binary/styles.css), [renderer](../../../../src/metabrowser/builtin_plugins/binary/bytes-view.js) | **Keep full and start aligned.** Record this single-gutter ownership explicitly and preserve resize remeasurement. Do not impose a prose cap. |

### Tables and Database Details

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| CSV/TSV, SQLite child tables, fsqlite child tables, SoftSchema collections, structured record lists | Shared table view fills its tab. Grid owns both-axis scrolling, column sizing, sticky headers, and row windowing. [Table CSS](../../../../src/metabrowser/builtin_plugins/table/styles.css), [table renderer](../../../../src/metabrowser/builtin_plugins/table/table-view.js) | **Keep full and start aligned.** Let measured columns use the pane and keep excess width in the grid scroller. Preserve useful column widths when rows arrive or filters change. |
| Database and collection table catalogs | Linked lists use `.table-catalog` with a literal rem cap and full-width inner table. [Table CSS](../../../../src/metabrowser/builtin_plugins/table/styles.css), [SQLite overview](../../../../src/metabrowser/builtin_plugins/sqlite/tables-view.js) | **Migrate to a work region.** Remove the page cap. Keep short catalog columns adjacent through intrinsic table sizing, with long names allowed to use available space. |
| SQLite and fsqlite Schema | `.sqlite-schema` has the same literal cap as Info. SQL wraps and breaks long runs. [SQLite CSS](../../../../src/metabrowser/builtin_plugins/sqlite/styles.css) | **Migrate to full, start aligned.** Preserve wrapping for SQL and local overflow for any exact-source block. No prose measure on DDL or schema tables. |
| SQLite Info, including journal/WAL facts, and fsqlite Info, including pending envelopes | `.sqlite-info` uses a literal rem cap. Label/value tables fill it. Store Info mounts the same drawing. [SQLite CSS](../../../../src/metabrowser/builtin_plugins/sqlite/styles.css), [Info model](../../../../src/metabrowser/builtin_plugins/sqlite/info-model.js), [store view](../../../../src/metabrowser/builtin_plugins/fsqlite/store-view.js) | **Migrate the outer region to full.** Keep compact field/value tables intrinsically sized at the start. Bound explanatory paragraphs by the reading measure. Measure long paths and narrow labels before changing field tracks. |
| Selected record and nested values | `.table-record` has a separate literal rem cap, a label/value grid, and vertical scrolling. Nested values use the structured renderer. [Table CSS](../../../../src/metabrowser/builtin_plugins/table/styles.css) | **Migrate to a full work region.** Retain label/value relationships, give nested data the available value track, and cap prose within a value only. Stack labels above values when the actual region cannot hold both, at a measured container breakpoint. |

### Folders

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| Overview File Overview panels, distribution, Details, and README | Panel edges follow the README card. Surface labels align with the tab label. The legend and README ToC can occupy the rail. Overview’s mini-map stays within its panel. [Overview CSS](../../../../src/metabrowser/builtin_plugins/folder/overview.css), [panel composition](../../../../src/metabrowser/builtin_plugins/folder/file-overview-panel.js) | **Keep this reading composition.** The README’s text must match opening that file. Keep panel edges and rail alignment together, including Overview without a README and collapsed panels. Do not widen this whole view merely because one panel contains numbers. |
| Standalone Treemap | Uses the pane gutter and start alignment, with visual-specific `--tm-max-width` applied to map and surrounding controls. [Treemap CSS](../../../../src/metabrowser/builtin_plugins/folder/styles.css), [renderer](../../../../src/metabrowser/builtin_plugins/folder/treemap.js) | **Keep the visual cap pending measurement.** It prevents cells stretching across a very wide pane. Measure label usefulness and hit targets before retaining or changing its value, and record evidence beside the token. This cap is not Overview’s reading measure. |
| Folder Table, Agents, and Sessions | Offered by other manifests, with independent bodies under the folder header and tabs. [SoftSchema entry](../../../../src/metabrowser/builtin_plugins/softschema/index.js), [Agents entry](../../../../src/metabrowser/builtin_plugins/agents/index.js) | **Use their regional decisions below.** Switching from Overview must clear its reading inset for full-width views, including on remount and back navigation. |

### Comparisons and Review Pages

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| Patch files and inner files, commit comparison, PR/stack Changes and Docs | Shared diff file frames use full space. Unified and Current text wrap. Split has minimum side widths and file-body horizontal scrolling. [Diff CSS](../../../../src/metabrowser/builtin_plugins/diff/styles.css), [diff renderer](../../../../src/metabrowser/builtin_plugins/diff/index.js) | **Keep full and start aligned.** The diff frame, toolbar, file headers, and change bands never inherit a reading-page cap. Preserve Split’s local overflow and the user’s format choice in a narrow pane. |
| Rendered Markdown within a diff | Full-width change rows use symmetric `--diff-rendered-inset` to put prose at the document measure. [Diff CSS](../../../../src/metabrowser/builtin_plugins/diff/styles.css) | **Keep a centered inner reading region.** This is an explicit comparison exception: change bands stay at the file frame while prose reads inside it. Test width separately from the full diff frame. |
| Rendered structured values, images, PDF cards, and other binary changes | Structured diff currently shares Markdown’s symmetric reading inset. Media use their intrinsic/card presentation inside the diff. [Diff CSS](../../../../src/metabrowser/builtin_plugins/diff/styles.css), [file renderer](../../../../src/metabrowser/builtin_plugins/diff/diff-view-file.js) | **Separate data from prose.** Give structured comparisons the full inner work width with the change gutter retained. Keep media aspect ratios and bounded preview cards. |
| Commit header and message above a diff | Header/summary use `.page-reading-column`. Message has boxed-prose inset. Diff occupies the remaining full-width page. [Git panel](../../../../src/metabrowser/static/git-panel.js), [shell styles](../../../../src/metabrowser/static/styles.css) | **Keep a mixed work page.** Correct message text-box arithmetic and keep its reading island at the start. Header, message, and diff share an outer edge. Coordinate header ownership with the existing shared-header work. |
| PR Conversation description, comments, review text, and inline hunks | Body, header, and tabs use `.page-reading-column`. Card text uses boxed-prose padding. Inline hunks own horizontal scrolling. [PR page](../../../../src/metabrowser/builtin_plugins/github/pull-page.js), [GitHub CSS](../../../../src/metabrowser/builtin_plugins/github/styles.css) | **Use reading width within a stable work page.** Correct the inner measure, keep this island at the page’s start, and retain local hunk scrolling. Keep the page header’s start unchanged across tabs. |
| PR Checks and stack member/status rows | Checks currently inherits the reading-column body cap. Stack members appear in the header’s column. [PR page](../../../../src/metabrowser/builtin_plugins/github/pull-page.js), [stack page](../../../../src/metabrowser/builtin_plugins/github/stack-page.js) | **Give operational lists available width.** Keep short status/metadata groups compact. Remove the prose cap from Checks and expand member details when needed without moving the common header edge. |
| PR and stack Guided Review | Guide body is capped with header and tabs. Notes, outline, and diff excerpts share that body. Incoming steps lay out invisibly at the displayed width before replacement. [Guide](../../../../src/metabrowser/builtin_plugins/github/guided-review.js), [stack body choice](../../../../src/metabrowser/builtin_plugins/github/stack-page.js) | **Make the guide a mixed work region.** Notes and outline remain start-aligned reading islands. Diff excerpts use full available width. Preserve incoming-step staging at each final region’s width. |
| PR and stack Docs | Already selected as a diff tab, so the body is full width even though the files are documents. [PR tab choice](../../../../src/metabrowser/builtin_plugins/github/pull-page.js), [stack tab choice](../../../../src/metabrowser/builtin_plugins/github/stack-page.js) | **Keep comparison behavior.** Rendered prose uses the inner diff measure. Source, Split, file headers, and bands use the full frame. |

The PR, stack, and commit decisions preserve a stable start edge for mixed pages,
including when navigation is hidden.
That is a deliberate distinction from a whole reading page’s centered group.
Their headers must not move horizontally when switching from Conversation to Changes.
The existing shared-header effort owns the PR/commit header migration.
This plan supplies its width and alignment acceptance criteria without creating a second
migration.

### Agents and Logs

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| Agents home totals, live/recent sessions, and catalog charts | Uncapped column. `.agents-home` adds pane-token padding inside `.content-body`. Charts fill their section and recent rows truncate long labels. [Agents CSS](../../../../src/metabrowser/builtin_plugins/agents/agents-views.css), [home](../../../../src/metabrowser/builtin_plugins/agents/home.js) | **Keep full and start aligned.** Remove repeated outer gutter ownership. Keep explanatory text as start-aligned reading islands and preserve row age alignment. |
| Usage meter and history inside Agents, in flight | Uncapped work regions. The meter has its own size container, responsive lanes and chart grid, and reserved note/legend geometry. [Agents CSS](../../../../src/metabrowser/builtin_plugins/agents/agents-views.css), [meter](../../../../src/metabrowser/builtin_plugins/agents/usage-meter.js), [history](../../../../src/metabrowser/builtin_plugins/agents/usage-history.js) | **Keep full dashboard width.** Use section containers to reflow charts. Cap explanatory coverage text only. Preserve measured loading and range-switch stability. |
| Sessions list | Same nested pane padding. Focusable wrapper owns horizontal scrolling around a full-width table. Filters wrap. [Agents CSS](../../../../src/metabrowser/builtin_plugins/agents/agents-views.css), [session list](../../../../src/metabrowser/builtin_plugins/agents/session-list.js) | **Keep full and start aligned.** Deduplicate gutters. Preserve column access, ellipses, and keyboard scrolling. |
| Session overview/events and compressed-thread Log | Session wrapper adds pane padding. Header, facts, relatives, and event rows have no page width cap. Event summaries truncate. [Session renderer](../../../../src/metabrowser/builtin_plugins/agents/session.js), [Agents CSS](../../../../src/metabrowser/builtin_plugins/agents/agents-views.css) | **Keep a mixed work page.** Deduplicate gutters, keep facts and events full, and retain start alignment for its header and presentation tabs. |
| Session Conversation, in flight | `.agents-conversation` caps the padded box at `--doc-measure` and centers it with auto margins independently of the header. Its text uses the sans face. Prompt bubbles have a local relative cap. Its narrow adjustment uses a window query. [Conversation CSS](../../../../src/metabrowser/builtin_plugins/agents/conversation.css) | **Migrate the transcript to a start-aligned reading island in the Session work page.** Compute the text measure with its actual sans face and account for inset separately. Replace the window query with a measured region query. Keep prompt and nested-message indentation as local semantics. |
| Agent and generic JSONL Log | Uncapped event stack. Summary rows truncate and expanded raw trees have local scroll bounds. [Log renderer](../../../../src/metabrowser/builtin_plugins/agents/agent-log.js), [log CSS](../../../../src/metabrowser/builtin_plugins/agents/agent-log.css) | **Keep full and start aligned.** Retain payload inspection and explicit truncation. Plain explanatory paragraphs may use a reading island. |
| Agent Charts | Shared charts fill their content area, with chart-section inset. [Log renderer](../../../../src/metabrowser/builtin_plugins/agents/agent-log.js), [chart styles](../../../../src/metabrowser/static/styles.css) | **Keep full.** Distinguish plot padding from the outer gutter and size charts from their region after resizing. |
| Event log Timeline, Latency, By kind, Errors | Full-width rows, tables, and histogram. Row layout switches on the body container. Attribute blocks scroll horizontally. [Event CSS](../../../../src/metabrowser/builtin_plugins/event_log/styles.css), [views](../../../../src/metabrowser/builtin_plugins/event_log/event-log-views.js) | **Keep full and start aligned.** Limit long error prose inside its own region. Verify nested indentation and By kind tables in narrow panes. |
| Text and JSONL Tail, in flight | No width cap. Output wraps anywhere within a bounded scroller under a toolbar. [Tail CSS](../../../../src/metabrowser/builtin_plugins/log_tail/tail.css) | **Keep full and start aligned.** Preserve wrapping, follow state, and the toolbar’s association with its scroll region. |

### Media, Shell, and Application Surfaces

| Surface or region | Current rule and source | Intended choice and action |
| --- | --- | --- |
| Image | Intrinsic aspect ratio, no upscaling rule, maximum pane width, start aligned inside the normal gutter. [Image CSS](../../../../src/metabrowser/builtin_plugins/image/styles.css) | **Keep intrinsic sizing.** It is a figure in a work pane. Do not stretch or apply a prose measure. |
| Mermaid Diagram | A synthetic one-fence Markdown document uses the normal KPress mount, with figure controls and dialog. [Mermaid adapter](../../../../src/metabrowser/builtin_plugins/markdown/mermaid-view.js), [Markdown entry](../../../../src/metabrowser/builtin_plugins/markdown/index.js) | **Keep the current document host initially.** Measure wide standalone diagrams before proposing a distinct work viewport. Embedded diagrams retain their document contract. |
| HTML Preview | Padding-free iframe fills the pane below its own action bar. Framed content owns its layout and scrolling. [HTML CSS](../../../../src/metabrowser/builtin_plugins/html/styles.css) | **Keep viewport ownership.** Do not inject the reading policy into authored HTML. Source follows the Source row. |
| PDF viewer and embedded preview cards | Padding-free full viewer with action bar. First-page backdrop fits the same cell. Cards have a bounded image and intrinsic aspect ratio. [PDF CSS](../../../../src/metabrowser/builtin_plugins/pdf/styles.css) | **Keep viewport and card distinction.** Preserve identical loading/final viewer bounds. A card stays within the document or diff region that embeds it. |
| Files, Recent, Commits, Pulls navigation, and `/pulls` page | Trees and lists fill their own column. Navigation truncates labels and preserves metadata slots. Pulls also mounts as the route-backed main-pane list. [Shell styles](../../../../src/metabrowser/static/styles.css), [main tabs](../../../../src/metabrowser/static/main-tabs.js), [Pulls panel](../../../../src/metabrowser/builtin_plugins/github/pulls-panel.js) | **Keep full local width and start alignment.** Navigation retains its chrome inset. The main-pane Pulls list is a work surface. Neither receives the document measure. |
| Empty, unavailable, failed, and loading file views | `.preview-empty` centers a message. Error details have their own message cap. Cold PR placeholder uses the reading-column cap. Render refusals can fall back to Source. [Composition](../../../../src/metabrowser/static/view-composition.js), [shell styles](../../../../src/metabrowser/static/styles.css), [render refusal](../../../../src/metabrowser/builtin_plugins/markdown/render-refusal.js) | **Make placeholders inherit their destination region.** Keep centered messages for a whole-pane absence. Keep inline errors aligned with the content they describe. A source fallback adopts work width explicitly. |
| Quick Search, help, settings, menus, tooltips, and column and source dialogs | Shared overlay and modal primitives own viewport margins, fit bounds, and scrolling. [Shell styles](../../../../src/metabrowser/static/styles.css), [search palette](../../../../src/metabrowser/static/search-palette.js), [overlay layer](../../../../src/metabrowser/static/overlay-layer.js) | **Keep overlay ownership.** A dialog may contain a reading island or a data scroller. Its placement and maximum box size remain the overlay primitive’s. |
| macOS browser page, Settings, Runtime, Plugins, Check Setup, setup/status, and open/switch windows | WebKit page is constrained to its native host. Settings panes use leading flexible stacks and scroll views. Startup/error detail uses a local native cap. Choosers have native window sizing. [FolderPage](../../../../apps/macos/Sources/Metabrowser/FolderPage.swift), [SettingsWindow](../../../../apps/macos/Sources/Metabrowser/SettingsWindow.swift), [StatusView](../../../../apps/macos/Sources/Metabrowser/StatusView.swift), [native panes](../../../../apps/macos/Sources/Metabrowser/) | **Keep native sizing.** Validate the shared web policy in WebKit at actual native content widths. Native forms are recorded coverage exceptions to the web token contract. |

## Design

### A Small Set of Rules

1. **Reading pages use one text measure.** The text box is at most the available width
   and the existing resolved reading measure.
   A card adds its actual inset and border outside that text box.
   A whole reading page follows the existing navigation-aware alignment: start at the
   gutter with navigation shown, center its complete reading group in the wide band with
   navigation hidden.
2. **Work pages fill the pane and start at its gutter.** Tables, source, logs, diffs,
   dashboards, and mixed review/session pages use this rule.
   Prose inside a work page is a start-aligned reading island.
   Shared headers and tabs retain that start across changes of presentation.
   Use extra space for more columns, longer time axes, or side-by-side panels.
   Short tables and summaries can keep their natural width within the work area.
3. **A viewer or figure owns its useful geometry.** HTML and PDF viewports fill their
   allotted region. Images retain their aspect ratio.
   Treemap and preview-card limits are component exceptions with a stated purpose and
   measurement, separate from prose.

Rendered diff prose keeps symmetric inner insets while its frame and change bands remain
full width. This named exception preserves the comparison’s existing visual grammar.
KPress’s ToC group and standalone wide-table rule remain its other deliberate reading
exceptions.

### Page and Panel Ownership

The shell owns the pane gutter, navigation inset, headers, tabs, and page scroll root.
The selected view owns its page role and any regions within it.
A region owns its internal padding and local overflow.
An embedded renderer receives the region’s available width and never adds another pane
gutter or sets the enclosing page’s role.

Introduce shared CSS helpers for a full work region and an inner reading region in
[shell styles](../../../../src/metabrowser/static/styles.css).
Refactor `.page-reading-column` to state the actual inner inset through a host token
instead of assuming `--pane-header-padding-x`. KPress cards keep KPress’s band-dependent
inset.
Boxed PR/commit prose uses `--boxed-prose-padding-inline`. Bare prose uses no card
inset. Resolve border-box arithmetic once per shared component.

Keep `--doc-measure` as the default resolved text length.
For a region that deliberately uses a different face, such as the sans conversation,
resolve the same character target with that face’s existing calibrated advance.
Do not redefine the global measure or use raw `ch` as a substitute for proportional text
metrics. Record the face-specific choice beside the shared helper.

The existing `--reading-unit` remains the whole reading group’s width, including card
insets and any ToC rail, and `--reading-inset` remains the shell’s placement result.
A nested reading island does not write either token on the page.
Work regions reset inherited reading placement when views switch.

Declare the initial role in the built-in view’s composition metadata so the shell can
choose the correct host before lazy assets or data arrive.
Use that same declaration for loading, success, empty, and error hosts.
Route-backed mixed pages select regions from their existing tab model.
Use the existing descriptor and host classes where they express the role on first paint.
If the role needs a new descriptor field, update its shared type and all built-in
callers together.
Document plugin-facing changes in the SDK and apply its version gate if
the contract breaks.

### Narrow Panes, Overflow, and Reflow

Use the containing region for layout decisions, including panes narrowed by navigation,
a native window, or an embedded panel.
Retain the existing window-based outer-gutter steps because they keep the gutter stable
through a navigation toggle.
Do not replace them with an indiscriminate container-query conversion.

Prose wraps and flex/grid children can shrink below their intrinsic content widths.
Exact source and wide grids scroll locally.
Split diffs retain their minimum readable sides inside the file scroller.
Byte views and Tail retain their existing wrapping strategy.
Truncation remains limited to previews that already have a complete-value inspection or
copy path. Verify that no new wrapper clips a focus ring, tooltip anchor, sticky header,
or ToC.

Keep stable scrollbar allocation and resolve width settings before first paint.
A loading shell, its staged replacement, and the mounted view use the same region width.
Resizing and font changes invalidate dependent chart, byte-line, and virtual-table
measurements through their existing lifecycle.
Recheck scroll anchors, selected rows, keyboard focus, and Follow after that reflow.

## Implementation Plan

The two layout layers extend the
[live Agents stack](https://github.com/jlevy/metabrowser/pull/1074) because the
dashboard and conversation fixtures exercise the implementation in that stack.
`mb-pl1a` tracks the implementation under the design-system effort.

| Layer | Work and evidence |
| --- | --- |
| Shared geometry and Agents [#1081](https://github.com/jlevy/metabrowser/pull/1081) | Pane and reading geometry `mb-9act`, usage and Sessions `mb-d4m1`, Session and Conversation `mb-ai2e`, inline active sessions `mb-4wpi`, entity rows `mb-defr`, model colors `mb-sb5z`, shared chart palette accessor `mb-gky9`, usage summary grid `mb-dvsg`, direct Conversation `mb-e995`, child fallback `mb-wguv`, and missing-value tooltips `mb-vu0z` |
| Review, diff, and data views [#1085](https://github.com/jlevy/metabrowser/pull/1085) | Commit, pull, and stack pages `mb-unke`, structured diffs `mb-zthx`, catalogs, databases, and records `mb-6zm9`, reference and loading coverage `mb-dt9r`, reviews and stack qualification `mb-0vpi` |
| Agents usage follow-ups [#1090](https://github.com/jlevy/metabrowser/pull/1090) and [#1091](https://github.com/jlevy/metabrowser/pull/1091) | Model colors `mb-75zv`, `mb-g7iz`, `mb-snvr`, `mb-wo8q`, and `mb-o6pn`; meter and scales `mb-a5f3`, `mb-rtpg`, `mb-p2ka`, `mb-1zej`, `mb-ujdl`, `mb-7dek`, `mb-3tpa`, `mb-c305`, and `mb-u0kn`; loading `mb-t6oj` and `mb-afqz`; token flow `mb-5iwo` and recent requests `mb-o63s` |
| Agents session overview | Active groups `mb-8wy0`, Recent membership `mb-l8y7`, session row indicators `mb-23ug`, status palette `mb-kobi`, unknown-status evidence `mb-5eao`, explicit Interrupted status `mb-2zqo`, large session navigation `mb-clcj`, Files Overview section controls `mb-oxah`, and placement of unconfirmed session origins `mb-whlc` |
| Startup and Conversation [#1091](https://github.com/jlevy/metabrowser/pull/1091) | Initial render during indexing `mb-vx6z`, compact ages `mb-zud2`, first tab `mb-22b0`, transcript regression review `mb-cf7s`, shared Markdown `mb-7o5a`, indexed and large-source Markdown `mb-4pu9`, Claude lineage cache `mb-gh12`, and cold child disclosure `mb-tu0f` |
| Remaining follow-ups | Active scope in Sessions `mb-3lrh`, local verification timeouts `mb-4y3q`, and layout fixture’s cold start `mb-mse7`, rebase and review qualification `mb-ea6m` and `mb-0vpi`, and review publication `mb-jfzc` |

### Phase 1: Shared Geometry and Reference Surfaces

- [x] Check the registered views on the agent history base.
  Usage and Conversation remain presentations inside the registered Agents and Session
  views.
- [x] Add `.page-reading-region` for a start-aligned text box with independent padding
  and borders. Resolve sans and document measures from the same character target.
- [x] Move Agents, Sessions, and Session to the existing `.content-body` gutter.
  Set the Conversation reading region in its initial markup and use its inline size for
  compact prompts. Keep KPress’s bands, ToC placement, and navigation animation.
- [x] Extend the Agents browser fixtures and document the CSS contract in the design
  system, SDK reference, and Parity Registry.
  The Chrome checks cover the folder tab edge, the Session header and transcript at
  narrow and wide sizes, prompt alignment, initial and range loading, and the existing
  Markdown and Overview placements.

The focused Chrome run passed the Agents catalog, nested conversations, usage and
loading, and reading-column tests.
Phase 2 measures the review routes’ cold and mounted geometry with their own fixtures.

The Agents follow-up keeps both session lists in page flow below the charts.
The live route returns the same detected rows it counts, within the existing provider
discovery bounds. A link spans each navigable row in Active and Latest sessions.
The Sessions table keeps its sortable title and provider columns and uses the title
link’s destination for a plain row click.

The meter reserves room for the request feed and rate tallies before data arrives.
The model legend and plots use the same theme colors supplied to Files Overview, with a
stable shade for each model within its family and neutral ink for missing model names.
Plot annotations use the shared small-text size.

Session links open the registered Session view for the actual transcript.
A recognized session with a readable source starts in Conversation.
The Events list loads when selected, or automatically when the conversation source is
unavailable. Conversation’s source control uses the structured Tree on the original
record, and a generic JSONL file keeps its expandable Log presentation.

For a fuller table of active sessions, extend the existing Sessions tab with an Active
scope and reuse its sorting, columns, and navigation.
The scope needs the live roster’s membership, including detections the catalog has yet
to index.
The current `running` filter covers catalog rows and can omit those detections.

### Phase 2: Remaining Consumers and Coverage

- [x] Migrate PR, stack, and commit reading islands and full diff/Checks/guide regions.
  Give the cold review-route placeholder the destination work width.
  Coordinate the alignment with the existing shared-header effort.
- [x] Remove unrelated page caps from table catalogs, records, SQLite Schema, and Info.
  Keep intrinsic compact tables and measure narrow label/value stacking.
- [x] Separate structured diff width from rendered Markdown’s inner prose inset.
- [x] Apply or explicitly keep each remaining inventory decision, including Source, Raw,
  logs, media, Treemap, overlays, and failure states.
  Add no new visual cap without its measurement.
- [x] Reconcile the architecture map’s SQLite duplicate, preserve its view coverage
  check, and record the width changes in the release queue.
- [x] Run the hosted integrated handoff checks and focused browser review on the
  overview with the latest request feed.
  [Integrated CI](https://github.com/jlevy/metabrowser/actions/runs/47468682639)
- [x] Rebase the ten-layer stack onto green main and repin the individual guides and
  [complete stack guide](https://github.com/jlevy/metabrowser/pull/1091).
- [ ] Complete fresh CI and review for each owning layer (`mb-0vpi`, `mb-ea6m`,
  `mb-jfzc`). The separate local verification failure is tracked in `mb-4y3q`. The first
  three layers have pinned GitHub reviews and green CI. The layout fixture now waits for
  the actual catalog readiness check before navigation, with request context in failures
  (`mb-mse7`). Its focused Chrome run passed.
  The separate browser test for layout during an intentionally delayed request still
  runs.

Pull requests, stacks, and single commits keep their outer frame on the work gutter.
Conversation cards, commit text, and guided commentary bound their prose inside that
frame. A rendered structured diff gains width as the pane grows.
Its change gutter retains the same inset.
A rendered Markdown diff also reserves the reading measure.
Grid tables retain intrinsic column widths and scroll inside their viewport.
Record fields wrap into a vertical label and value in a narrow pane.
The existing Source, Raw, log, media, Treemap, and overlay layout roles in the inventory
already match these rules and require no migration.

### Agents Usage Follow-ups

The model history applies [model colors](../../../design-system.md#model-colors)
consistently across the legend and plots.
Provider and model prefixes group related names, and a broader spread of Files Overview
hues and shades keeps each series readable in a stack.
The design uses the names as a rough size and cost cue alongside text labels.
Series display the logged model name.
A provider appears where a model name is absent or where providers report the same name.

The live chart shares that palette for input and output tokens and for the diagram’s
direction markers. Input rises and output falls in aligned time bins, with a small gap
between their two zero lines.
Each direction has a labeled scale that grows with new peaks and holds its range during
quieter periods. The next chart counts completed requests in a single color.
`LIVE_BUCKETS` and `LIVE_INTERVALS` in `usage.py` set each bar’s time interval and the
duration of the live window.
Making the bars longer covers more elapsed time while keeping the file sample bounded.
The direction readings align to the right of their respective plots and divide the
window’s totals by its actual length in minutes.
The Model history range remains independent of the live bar interval.
It counts a request when the log records its response.
History shows which models contributed.
For a positive token count whose height is less than one CSS pixel, an offset hairline
marks its presence and the tooltip reports the exact count.

The laptop and server diagram sits above the per-minute tallies.
Small dots move in the direction of recorded input and output, colored by model.
The recent-request feed scrolls beside it and fades at its top edge.
It shows each model and its input and output tokens.
The live hook supplies `RECENT_REQUESTS` from the bounded session sample independently
of the chart interval.
The feed and diagram tooltips give exact token counts from the session records.

Agents loading progress uses the shell’s neutral loading spinner beside any progress bar
for work still underway.
The state line and charts retain their layout while the operation is active.

### Agents Session Overview

Active and Recent sessions share entity rows and two primary groups for human-started
work and automation.
Recent lists the newest sessions absent from the active roster.
The columns stack in a narrow pane.
The right column gives unconfirmed origins their own labeled subsection.
The section heading supplies current or recent context.
Top-level sections reuse the Files Overview disclosure controls and start expanded.
The Sessions table, session header, and child conversations retain explicit
[state badges](../../../design-system.md#session-state-badges).
Codex’s native interrupted outcome takes the Interrupted badge.
A session with no turn history or an old in-progress marker without an ending stays
unknown.

The overview Chrome fixture exercises aligned side-by-side groups in a wide pane and
stacked groups in a narrow pane, with every active identity represented once.
The catalog and interrupted CLI goldens check identity across provider and home, origin
filters, and whether an interruption survives a cache reload.
The Session action also opens a large recognized rollout from file metadata.
Its bounded conversation source controls what it can show, even when the full-file
projection reaches its separate budget.

## Testing Strategy

### Coverage and Browserless Contracts

Build the layout coverage table from registered `(kind, view)` pairs, with named cases
for compound regions and shell selections.
Have a check compare its coverage set with the manifests and the route-backed selection
map, following
[test_views_models_routes.py](../../../../tests/test_views_models_routes.py).
An added view needs a layout role and fixture, or an explicit component/native exception
with evidence. No fixed prose count serves as the baseline.

Extend
[test_every_prose_surface_reads_the_measure](../../../../tests/test_design_vocabulary.py)
to cover the shared inset/measure ownership and prohibit new page-local prose literals.
Keep the KPress dependency contract and one-document breakpoint checks.
Avoid pinning duplicated CSS calculations as proof that the layout is right.

If role metadata changes the view envelope, expose it consistently through `metab` and
update the relevant golden.
Any new browser-owned role transition runs against production code in a browserless
session. Pure geometry receives a focused paint exemption in the
[Parity Registry](../../architecture/arch-parity-registry.md), with its browser test
named.
Existing ordering, filters, row windows, and route semantics retain their goldens.

### Planned Layout Measurements

Extend existing Chrome fixtures and add a shared measurement report that records the
pane content box, gutter, region bounds, text content bounds, and scroll width.
Read computed styles and rendered rectangles after fonts settle, and sample transitions
from the initial placeholder through the final view.
Use behavioral relationships with rounding tolerance, not screenshots alone or copied
token values.

| Invariant | Required exercise and existing starting point |
| --- | --- |
| Equal usable reading measure | The same prose in a Document, Overview README, PR/commit card, and matching-face reading island. Subtract real padding and borders. Change the persisted width target and font set. [Reading-column tests](../../../../tests/test_reading_column_chrome.py), [PR text tests](../../../../tests/test_github_pull_text_chrome.py) |
| Correct start edge and centering | Navigation shown, hidden, and resizing. Whole reading groups center only in their eligible band. Mixed pages keep their outer start edge across tabs. Header corner stays at the frame edge. Exercise reduced motion. [Reading-column tests](../../../../tests/test_reading_column_chrome.py), [navigation tests](../../../../tests/test_nav_collapse_chrome.py) |
| ToC and embedded parity | With/without ToC, top-level wide tables, nested tables, Overview without README, collapsed panels, frontmatter, inert documents, and nested transclusions. [Overview ToC tests](../../../../tests/test_overview_readme_toc_chrome.py) |
| Useful work width | Grow the pane and show that diff frames, grid viewport, dashboard regions, source surface, and structured data gain width. Prose in those pages remains bounded. Exercise Unified, Split, Current, and rendered comparisons. [Table tests](../../../../tests/test_table_view_chrome.py) |
| Local overflow and complete access | Narrow each region with long source lines, many columns, deep structures, long paths, nested events, and large content. Reach hidden columns by keyboard. Assert no accidental horizontal page overflow and preserve existing virtual-scroll bounds. |
| Stable mounting and updates | Delay plugin assets, data, fonts, and images. Switch tabs and guide steps, change usage ranges, append logs, and toggle Follow. Assert unchanged horizontal region geometry when content arrives, stable chart frames and adjacent sections during range changes, and preserved focus/scroll anchors where the current contract requires them. [Agents usage tests](../../../../tests/dom/agents-usage-chrome.mjs) |
| Viewer and platform exceptions | HTML/PDF fill the same allotted viewport before and after loading. Images preserve ratio. Treemap’s local cap has recorded evidence. Repeat representative reading/work/ToC cases in the native WebKit host and inspect print output. |

Choose test widths from the real pane and component boundaries, including both sides of
each existing breakpoint, a narrow split, and a very wide pane.
Include both font sets, nondefault text width, browser root and minimum-font settings,
zoom, classic scrollbar allocation, and both themes where clipping or controls differ.
Review representative narrow, split, and wide layouts at their measured pane sizes.
Record where readers have to scan excessive horizontal gaps, where a heading loses its
connection with its content, and where additional width makes a grid or chart easier to
use. The acceptance report must state which engines and cases ran and which remain
untested.

## Rollout Plan

Ship the shared helpers with migrated reference consumers, then complete the inventory.
Keep the user setting and stored width values intact.
Do not add a second layout engine or transitional copies of KPress’s geometry.
Each phase runs the relevant browserless and browser checks and the required
`make verify` gate before handoff.

## Open Questions

- Measure whether the current Treemap cap remains useful at wider pane sizes.
  The default decision is to keep it until evidence supports a change.
- Measure standalone Mermaid diagrams before deciding whether their existing document
  host should become a full work viewport.
  This does not block the shared-width work.
- Confirm the implementation base and shared-header sequencing before editing PR and
  commit wrappers. The inventory’s role and region decisions do not depend on which
  effort lands first.

## References

- [Design System](../../../design-system.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Browser Shell](../../architecture/arch-browser-shell.md)
- [Plugin SDK Reference](../../../plugin-sdk-reference.md)
- [Agent Session Interface](../../architecture/arch-plugin-agents.md)
- [Structured Data Views](plan-2026-11-26-structured-data-views.md)
- [Development Workflow](../../../dev-workflow.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
