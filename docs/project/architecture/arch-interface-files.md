# Files and Folder Views Interface

**Status:** Implemented grouping, Overview composition, Contributors tab, Treemap, and
rollup loading.

The [Inventory Provider Contract](arch-inventory-provider.md) defines the inventory
queries and consistency rules the Files tab, Overview, and Treemap use.
The [Design System](../../design-system.md) defines shared controls and layout.

## Grouping the Files Tree

**The Files tab’s filter row holds Group by; the three filters and Show ignored sit in
the drawer behind the chevron.** Group by splits the tree into sections and removes
nothing, so it needs no drawer and no badge.
The drawer holds Modified within, File type, and Minimum file size, then Show ignored,
whose tick states its own direction.
The chevron shows no count, so Clear and the chevron fit beside Group by; its accessible
name counts the ones set, Show ignored turned off among them, since the closed drawer
hides it, and Clear says that some are set.
A Git revision has no gitignored entries, so its drawer has no Show ignored.
Clear sits beside the chevron and shows while any filter is set, Show ignored included;
it resets them all, Show ignored back on, and keeps the grouping.

- **Values.** No grouping is the default and shows the one tree.
  By age splits by modification time and By file type by the registry’s display groups.
  Each row reads as the closed trigger does when it is chosen, so the menu and the
  trigger never name one value two ways.
  A Git revision has no modification times of its own: its files are dated by their last
  commit when the Git can read that ([file ages](arch-git.md#file-ages)), and a revision
  whose Git cannot offers neither By age nor Modified within.
  Where it can, the groups and the window read the times of the files that are dated;
  the rest are not in either.
  The page opens at once and draws them again when the ages land.
  Until then the Modified within counts read “…”, a Recent list says it is reading, and
  the line that counts the files a filter keeps says so, as one more item of that line,
  which moves nothing; it says too why a read failed, and how many files could not be
  dated when some could not (a shallow clone, or a read that ran out of time), and the
  Undated group is named for each state.
- **Groups.** Age groups are disjoint bands cut from Modified within’s windows: Live,
  then Past hour, Past day, Past week, and Past month, each holding only what the
  windows before it do not, then Older.
  A Git revision adds a last group, Undated, for the files whose last commit its answer
  does not know yet, or at all: a shallow clone, a read cut by its budget, or a read
  still running. Its name says the time they are older than when the answer has one, as
  Undated, older than 2020-03-01, and the group is gone once every file is dated.
  A folder row in a group or a window is dated by the newest of the files that put it
  there, as its count is, and a submodule has no age and is in no age group.
  File type groups are Documentation, Code, Data, Archives, Media, and Other, which
  takes every file the registry does not recognize.
  A group the filters leave empty is not shown.
- **Sections.** Each section is a group heading in the menu group pattern, the group’s
  name with its file count beside it
  ([Heading Tallies](../../design-system.md#heading-tallies)), over a full tree of the
  group’s members after the filters.
  The heading starts on the tree’s row inset, as a menu’s starts on its rows’, and names
  the section and its tree; sections after the first draw the divider above themselves.
  A file type section’s heading starts with its category’s icon
  ([File-Type Category Icons](../../design-system.md#file-type-category-icons)); an age
  band names no category and has none.
  A folder opened inside a section lists only that group’s members.
  A section is a fixed heading that never closes, where the Pulls tab’s
  [stack group](arch-plugin-github-interface.md#stack-groups-in-the-pulls-tab) is a row
  that opens and closes, and the difference is deliberate: a grouping splits the whole
  tree into sections, while a stack gathers some rows of one list like a folder.
- **Age inks.** By age, a section’s name takes its band’s
  [file age](../../design-system.md#file-age) ink.
  Each elapsed band lies inside one age tier, so its name reads in the ink of every file
  age it holds and of Modified within’s row for that window; Older takes the oldest
  tier’s, and Live the Live ink, as Live’s row and badge do.
  Only the ink changes: the heading keeps its size, weight, caps, and tracking, and its
  tally stays muted, so the name is a band’s name and not an age.
  The section carries the route’s group id, so the ink is paint, keyed by that id in
  `static/styles.css`; every age-grouped list across Metabrowser—including the Activity
  tab’s `.mb-object-section-heading[data-section-id="age:*"]`—reuses the same six bands,
  uppercase `.group-heading` label register, and `--file-age-*` tokens so grouping by
  age always reads the same way.
  `tests/test_tree_groups.py` holds the stylesheet’s mapping and `activity-model.js` to
  `tree_groups.py`, Modified within’s rows, and `AGE_TIERS`. File type sections keep the
  heading’s own ink.
- **One order.** Every surface that lists the file type groups lists them in one
  presentation order, Documentation first: the type filter’s Groups and sections, Group
  by, and File Overview’s type table and bars.
  The order is `FILE_TYPE_GROUP_DISPLAY_ORDER` in `file_type_filters.py`, published to
  the browser as `fileTypes.displayGroups`. The registry keeps its own order, Code
  first, because a group’s `order` is part of the File Rollup Format’s fingerprinted
  definitions that rollups and conformance fixtures follow.
- **Symbolic links.** Grouping keeps them, as No grouping does: By file type puts a link
  in Other, since a link has no file type, and By age places it by its own modification
  time. A file filter set beside the grouping leaves links out, as it does without one.
  On a Git pin a link is a blob, counted and grouped by its name as a file is.
- **Keys.** The drawer’s filters keep their numbers while it is closed.
  Its triggers are inert then, so the numbers sit on stand-ins beside the chevron, in
  the order the triggers take when it opens, and a filter’s number opens the drawer with
  its menu. Group by’s rows take `N`, `A`, and `T` while its menu is open and has focus
  ([Keys in a Menu](../../design-system.md#keys-in-a-menu)).
- **Persistence.** The choice is transient view state, as the filters are: every page
  starts with No grouping.
- **Waiting.** A choice shows at once: the trigger reads it in the frame it is made,
  whatever the groups then take, because the bar renders from the choice before any
  request starts. The tree on screen stays while the groups load, and the trigger does
  not breathe: it reads the choice in the link’s ink on the accent ground, and only
  primary ink breathes
  ([Refreshing Content](../../design-system.md#refreshing-content)). For a choice’s
  first sections, the tree on screen is the arrangement the reader left, so past
  `--loading-state-delay` it dims to `--loading-dim-opacity`, and the navigation’s scan
  row says what is coming, “Grouping by file type…” or “Grouping by age…”, in its
  spinner and words. The dim is the tree’s dimmest level, `--dimmed-content-opacity`’s
  0.45, and a row already dimmed, an ignored file or an empty folder, is held there
  rather than dimmed twice: at 0.45 of 0.45 its name read 1.54:1 in Chrome, near
  invisible, where it reads 2.86:1, as at rest.
  The metadata band and notices above the tree keep their ink, and an answer inside the
  quiet period shows none of it; a scan the row is already showing keeps its words
  through the quiet period too.
  The scan row rather than a metadata line holds the words because a metadata line takes
  its line box the moment it is drawn: a choice answered inside the quiet period would
  push the tree down a line and back.
  A newer choice, a filter change, or No grouping cancels the load on its way at once,
  and its answer is never painted.
  Pressing a grouping’s row asks for that grouping ahead of the choice, and so does
  resting on it with the arrow keys for the dwell `GROUPS_PREFETCH_DWELL_MS` sets in
  `app.js`, where its reasoning is; a row the keys pass over on the way to another asks
  for nothing, since the server runs one grouped pass at a time and a pass for that row
  would hold up the one chosen.
  Opening the menu asks for nothing, since a reader chooses at most one grouping and
  often none. A file change keeps an answer asked for ahead rather than dropping it: the
  choice takes it, since it comes sooner than a new one, and then refreshes.
  A reveal made while a choice’s first sections are on their way
  ([Navigation Reveals the Item](../../design-system.md#navigation-reveals-the-item))
  waits for them, and lands in its section once they paint.
- **Refresh.** When files change, the sections refresh in place, in one frame: each
  keeps its heading and updates its count, a group that fills or empties appears or
  goes, the folders open in a section stay open, and the scroll position and the focused
  row are kept. A folder whose cached children a write dropped is fetched before the
  paint. A refresh that fails keeps what is shown and retries with a backoff.
  A refresh asked for while a choice’s first sections are on their way waits for them
  and runs once they paint; started at once, it would discard them and begin again, and
  on a folder whose files keep changing each refresh would restart the wait.
- **Width.** The row fits the default pane width at its widest, “No grouping” with Clear
  showing, in the default font set, in a Git checkout whose branch chooser shares the
  row; the measurements are beside `.nav-filter-bar-end` in `styles.css`. In a narrower
  pane, or in the system font set in a checkout, the row wraps, Clear and the chevron
  moving down together
  ([Navigation Toolbars Wrap](../../design-system.md#navigation-toolbars-wrap)). The
  open drawer wraps the same way: at the default pane its three menus take its first
  line and Show ignored its second.

The server decides membership, order, and counts (`/api/tree?group_by=` and `?group=`,
`metabrowser/tree_groups.py`), pinned by
`tests/golden/cli-api-tree-groups.tryscript.md`; the browser’s requests and sections,
its prefetch and the keyboard’s dwell, and its loads’ lifecycle run browserlessly in
`tests/dom/files-group-by-session.js`, and its refresh in
`tests/dom/group-by-refresh-behavior.js`; and `tests/test_files_tab_chrome.py` measures
the row, the drawer, the numbers, the sections’ headings and their tallies, a refresh
after a write, and, with the grouped requests held, the wait: the trigger in the
choice’s frame, the dimmed tree and the scan row’s words, a refresh that waits,
cancelling, and the arrow keys asking only for a row they rest on, in Chrome.

The server reads every group from one pass over the index, at one index version
(`GroupedTreeQuery` in `inventory_engine/contract.py`), so a grouped tree costs about
one pass whatever the number of groups.
Two groupings asked for at once each take about twice as long, which is why opening the
menu asks for neither and the keyboard asks only for a row it rests on; opening a folder
inside a section costs what it does outside one.
The measurements are in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#grouping-cost).

## Folder Treemap

Treemap is the hierarchy complement to File types, not a second composition summary.
It always lays out the bounded directory tree as folders and files; it does not offer a
Folders/Types grouping choice.
File types already answers which extensions make up the population, while Treemap
answers where space or file count sits and keeps folder and file cells navigable.

The map is one component (`treemap-map.js`) drawn at two sizes: the Treemap view, which
fills the pane, and a compact map at a fixed height under File Overview’s type breakdown
(`treemap-compact.js`). The compact map draws the same tree with the same cells, colors,
and tooltip, follows the section’s measure and Show ignored, and joins the section’s
hover, so a legend entry marks its family’s cells there too.
At both sizes the tree sits inside an outer box for the folder itself, labelled with the
folder’s name (`withOuterBox`), so the two maps of one folder match.
On the compact map, activating a cell opens the Treemap view: the outer box at the
folder, a folder’s cell at that folder, and a file’s or a remainder’s at the folder that
holds it. In the Treemap view the outer box opens nothing, since the view is already at
that folder.
It leaves out value lines and remainder glyphs, which its small cells cannot
hold. Its box follows the breakdown’s answer, so it is there or not from the section’s
first paint: it shows a skeleton while the index scans, and asks for its own tree only
once the index has settled; it is left out when the breakdown’s request failed, the
index stopped at its cap before finishing the folder, or the folder holds no files in
the population shown, since the breakdown above already says why.
A map whose own request fails keeps its box, says the treemap is unavailable, and tries
again with the breakdown’s Retry.

The map goes as deep as it has room for.
Both sizes ask the rollup for its deepest and widest tree, and the server spends its
node budget on the heaviest folders first (`inventory_rollup.py`), so the nodes go where
the map can draw them.
The compact map asks at the route’s default budget, which a map a few hundred pixels
tall does not outgrow.
The Treemap view asks at its largest, in the compact encoding, which sends a file as one
positional entry and which the view decodes to the ordinary tree before it lays it out
(`treemapFullRollupQuery` in `treemap-map.js`, `treemap-rollup-decode.js`). While Show
ignored is off it asks without the gitignored nodes, so the budget goes to the nodes it
draws. The layout fills the largest pending folder next, from a share of the remaining
cell budget proportional to its area, so the cells reach every large region of the map
rather than draining into the first folder drawn (`treemap-layout.js`). A folder with
room for its label is labelled, and nests under its label strip when it is tall enough
for a row of children too; only a folder too small for a label nests inside a thin
frame, with no label, and its files are still drawn.
Frames thin with depth, and a folder too small for one draws its children edge to edge,
so deep levels keep their area for cells (`frameDecay` in `treemap-layout.js`). A folder
whose children all fold into its remainder stays one solid cell.
A folder is sized for its header and frame as well as its contents, so a file’s area is
its share of the map’s value at every depth rather than shrinking by each folder’s
chrome around it: the layout weights each folder by its value plus an estimate of the
chrome its subtree draws, and corrects that estimate with one more layout on a map small
enough for it to be cheap (`chromeRounds`, `chromePasses`, and `chromePassMaxCells` in
`treemap-layout.js`, with their measurements).
A folder’s own rectangle is therefore larger than its value alone: its area is its
files’ and its chrome’s. Every cell lies inside its parent’s cell and inside the map’s
border. A folder’s children are laid out largest first, which sets every cell’s size;
children of equal value, as every file is by Files, sit by the color family their
extension belongs to, then by extension and name, so cells of one color sit together
(`compareChildren` in `treemap-layout.js`, given the palette’s families by the map).

The map paints its cells on a canvas rather than drawing an element for each, so it
draws cells down to a device pixel, up to `PAINT_MAX_CELLS` (`treemap-map.js`, with its
measurement), where an element per cell cost too much to build and tear down.
Its layers, bottom to top:

- **The paint canvas** holds every cell, snapped to device pixels so neighbours share an
  edge. A nesting folder paints its interior in its edge tone, and each child large
  enough draws one device pixel short, so the edge shows between neighbours
  (`treemap-paint.js`). A nested folder’s edge tone is the border tone deepened toward
  the muted ink (`.tm-nested-folder`), so every cell stands apart from its neighbours on
  any fill. Its colors come from probe cells styled as a cell is, so the palette, the
  ignored dimming, and the theme stay in the stylesheet.
- **The marks canvases**, two, hold copies of the marked cells’ pixels under the lift
  filter. A hover that marks other cells draws them on the canvas not shown, which fades
  in on the hover’s timing as the shown one fades out, so the lift eases in and out as a
  bar segment’s does; under reduced motion it is drawn at once.
- **The icons canvas** holds the icons of the cells too small for their names, each
  rasterized once for each size and color it is drawn at, since a map can hold as many
  such icons as cells.
- **The hover anchor** is a transparent cell over the cell under the pointer.
  It carries that cell’s shimmer and anchors its tooltip.
- **The labels** are one element per labelled cell, positioned in the map’s padding box.
- **The focus proxy** is the map’s one focusable control.

The map lays out to its padding box, and a label lies inside its cell and the map’s
border; `tests/test_treemap_containment_chrome.py` measures it, with the canvas’s fill
at each cell. A file’s name sits under its icon, and a file without room for both its
name’s smallest width and both lines shows its icon alone, so cells of one size draw
alike. The name ellipsizes in the width it has; a size shows only when the whole of it
fits, by the bound beside `VALUE_CHAR_EM` (`treemap-map.js`), and is otherwise left out.
Each icon is sized to its cell, as its label is, by `ICON_DEFAULTS`
(`builtin_plugins/folder/treemap-layout.js`): over a name it is a share of the name’s
size, and alone it is centered, a share of the cell’s short side, so a smaller cell
shows a smaller icon.
A cell too small for the smallest glyph shows nothing and names itself in its tooltip.
The icons are painted, not elements: a folder of a few thousand small files would
otherwise hold an element per file.
A folder has no icon, as its row in the navigation has none
([design-system-icons.md](../../design-system-icons.md)).

The Files context above the map mounts the same reusable folder-rollup controls used by
Overview. The metric control appears before Files and Ignored; the scope control appears
after them:

- A joined, exclusive **Files / Bytes** group chooses the cell-area metric and starts on
  Files when there is no saved preference.
- A labelled **Show ignored** checkbox chooses scope and starts checked.
  Checked includes gitignored cells and dims them; unchecked removes them and switches
  folder, remainder, and status values to the rollup’s unignored totals.

Both views observe one state object and preference key, so changing either control in
Overview or Treemap updates the other surface without a second interpretation of scope
or metric. The metric switches all three totals rows and the map.
Show ignored changes map membership but leaves the explicit Files and Ignored rows
intact. In the Treemap view it asks again for the tree, with or without the gitignored
nodes, and keeps the map it has, laid out as Show ignored off, until that tree arrives,
so no folder is sized by totals whose nodes are missing; a view out of sight asks when
it shows. If the tree with the ignored files fails, the status line says the map shows
the others.

There is no separate color selector.
Every file maps its exact extension through the taxonomy’s distribution key, a folder
drawn as one solid cell maps its dominant extension through the same helper, and
remainder cells take the neutral Other color.
A nested folder, whose children are drawn inside it, paints its header and frame in the
neutral border tone (`.tm-nested-folder`): it usually holds many types, and its dominant
one would claim them all.
The File types panel and Treemap read the same declared palette, so a semantic family
keeps the same color across both views and across folders.
Modification age remains available in the tooltip; it does not compete with file type as
a second cell-color vocabulary.
Treemap derives a theme-aware surface wash and stronger border from that shared base
color so labels retain contrast; the Overview’s data bars keep the full-strength swatch.
Hover brightens the composed cell’s fill, so its contrast and hue relationship remain
intact: the marks canvas copies the marked cells’ painted pixels, and the lift filter
applies to the copy.
The edges between cells never change under a hover: they stay at their deeper tone, and
a hovered folder lifts its header and frame and leaves the edges between its children as
they are. There is no separate label hover surface.
It never raises or grows a cell: a folder is painted under its children, so raising it
would cover them.

Under the tally bars the Treemap shows File Overview’s legend, from the same builder
(`distribution-legend.js` and `buildFileTypeLegendModel`), on a row one line tall that
it holds while it has no entries, so at a width that fits the entries the map does not
move when they arrive.
In a pane too narrow for them the entries wrap, the row takes the lines they need, and
the map below moves down by those lines once and is measured again for the space left
under it. The map’s cells, its bars, and its legend share one hover
(`distribution-hover.js`), as File Overview’s do
([Aggregate Distributions](../../design-system.md#aggregate-distributions)). Pointing at
an entry marks every cell painted its family’s color, the files of its types and the
solid folders it is the dominant type of but no nested folder, its segment in every
tally row, and the entry, with the entry’s counts tooltip.
Pointing at a cell or a segment marks it and its family’s entry, and a cell keeps its
own tooltip. Every marked cell lifts, and none grows
([Hover Styles the Thing Under the Pointer](../../design-system.md#hover-styles-the-thing-under-the-pointer)).
Only the file or remainder under the pointer also shimmers, on the hover anchor, which
lies under the labels, so its sheen does too.
A family’s cells take the lift alone while the bars and the entry’s square swatch
shimmer: a family can hold every cell the map draws, and a shimmer per cell is an
animation each. The cost is measured beside the rule in the folder plugin’s stylesheet.
A nesting folder lifts without the shimmer, which would cover its children.
A layout replaces the cells: it lets go of a cell’s hover, which the browser enters
again on the new cell, and draws an entry’s hover again on the new cells.
`tests/test_treemap_legend_hover_chrome.py` measures it.

The complete visible rectangle of every folder or file is its pointer target, including
the uncovered header, gutter, and frame of a nested folder.
A canvas says nothing about what is painted on it, so the map answers the pointer from
the layout: a grid of buckets over the map lists the cells over each, and the pointer
names the cell painted at the device pixel under it, the deepest whose fill covers it
(`treemap-hit.js`), so a cell a pixel wide is the cell it names, and the edge between
two cells is their folder’s. An inert remainder cell does not fall through to its
parent. A hover lifts the same pixels: a marked cell’s own fill, and a marked folder’s
header and frame, never an edge between cells (`markOps`, `treemap-paint.js`). The
keyboard reaches every folder and file cell through the focus proxy, which the arrow
keys move in layout order and which stays on its cell when the map is laid out again and
which takes the cell’s accessible name, with the folder’s remainder named when it has
one; Enter or Space opens it.
One control rather than one per cell keeps the page’s focus order short and never makes
a button inside another.

Cell typography grows continuously with usable rectangle geometry.
The scale combines the short side with the square root of area, which lets a genuinely
large box grow while preventing a long, thin sliver from claiming display type.
Folder and file labels, and value labels, stay between the bounds in
`TYPOGRAPHY_DEFAULTS` (`builtin_plugins/folder/treemap-layout.js`). A folder’s label and
value stop at the navigation’s own sizes there, `folderLabelMaxPx` and
`folderValueMaxPx`: a folder’s name heads the files drawn inside it, and display type
over them competed with the files for attention.
A file’s label keeps growing with its cell.
Geometry-derived inline custom properties are allowed here because they encode layout
data, just as inline bar widths encode percentages; theme colors still come only from
tokens and shared utility classes.

Large nested folders place their formatted aggregate value in the reserved header row.
Non-nested cells place the value below the name when both lines fit.
File leaves keep their formatted byte size in either area mode because “1 file” adds no
information; aggregate folders and remainder cells report the selected metric.
Values use the shared byte and file-count formatters.
A label or value that cannot fit is omitted rather than shrunk below its lower bound or
allowed to overlap child cells.
Visible folder labels end in `/`, while file labels always carry the same file-identity
icon as the navigation tree, as tall as the name’s line.
The slash is a visual kind cue and is not added to the folder’s accessible name or path.
The accessible name preserves the cell name, kind, and visible value.
The tooltip names the cell as the navigation does: a file’s icon, its complete path,
which wraps inside the tooltip however long, then a folder’s file count and size or a
file’s size, and its age, through the navigation columns’ own formatters, hues, and
freshness classes (`mb.formatFileCount` and `mb.countClass`, `mb.sizeHtml`, and
`mb.ageLabelHtml`).

Treemap navigation preserves the user’s spatial context.
Activating a folder cell opens that folder with Treemap selected, and Backspace opens
the parent with Treemap selected.
Every non-root Treemap also places a compact labelled action immediately above the map.
Its up arrow and enclosing folder name make the zoom-out target explicit, and activation
opens that parent with Treemap still selected.
The top-level target is shown as `/`; the control is omitted at the served root because
there is no enclosing folder within the browsing scope.
Activating a file cell opens the file’s ordinary default view.
This uses the public navigation preference rather than simulating a tab click; an
unavailable preferred view falls back to the destination’s declared default.

## Folder Views Are Tabs

The Folder Overview applies these rules to every served directory.
A tab changes the primary way the selected item is inspected.
For folders, **Overview** is the default tab and **Treemap** is a peer visualization.
A future **Files** listing also belongs at this level because it replaces the primary
working surface; it is not an Overview panel.

Tab renderers receive a dedicated container and own its contents.
Default views mount immediately; hidden views mount on first activation.
A loading state should preserve the tab’s dimensions and communicate whether the work is
local parsing or an HTTP request.

## Folder Overview Is a Panel Stack

Overview is one vertically ordered composition surface, not a fixed page template.
Its panel registry lets a capability contribute a region without knowing which other
regions are installed:

- **Pulse Overview** (`repo.pulse`, `order: -10`, `data-section="pulse-overview"`) is a
  summary panel on Git repository roots (local and GitHub) that starts expanded above
  **Recent Activity**, **File Overview**, and **README**, carrying a right-aligned
  **Full pulse** heading action (`/view/#pulse`) and independent persisted collapsed
  state (`folder.overview.collapsed`). It projects `Pulse` (`L`): About strip (with
  wide-pane 15 rem right rail carrying recent releases with ages and community files,
  while repository description with topic tags beside it and homepage URL with link icon
  sit directly under `.view-header-standing` in the root view header), shared KPI tally
  strip, compact stacked per-commit or bucketed commit timeline, and concise Top
  Contributors and Branches cues.
  It hides on plain folders and subfolders without issuing pulse or metadata requests.
- **Recent Activity** (`repo.recent-activity`, `order: -5`,
  `data-section="recent-activity"`) is a sibling summary panel on Git repository roots
  that starts expanded directly below **Pulse Overview** and above **File Overview** and
  **README**, carrying a right-aligned **All activity** heading action
  (`/view/#activity`) and independent persisted collapsed state.
  It projects `Activity` (`Y`) by selecting up to `OVERVIEW_RECENT_ITEMS`
  (`OVERVIEW_PREVIEW_LIMIT`) high-signal rows from `/api/updates` through
  `selectOverviewEvents` (`builtin_plugins/folder/repo-pulse-panel.js`), prioritizing
  Tier-1 workflow milestones (stacks landed and opened, releases, pull requests, issues,
  and comments) and standalone Tier-2 Git events (direct commits, unsubsumed tags,
  pushes) in newest-first order while filtering out Tier-3 ref noise whenever
  higher-level events exist (with graceful local-Git fallback).
  Rows paint through `paintRecentActivityList` (`pulse-digest-rows.js`) using the shared
  `describeEventVerb` table with semantic icons (including `gitMerge` with its
  upper-right completion checkmark), compact verb badges, entity refs (`Stack #N`, `#N`,
  tag chips, short SHAs), `[💬 N]` comment tallies (hidden when zero), and
  avatar-preserving actor identities, sharing `mb.objects` projections with **Pulse
  Overview** with zero duplicate fetches.
  It hides on plain folders and subfolders without issuing pulse, updates, or metadata
  requests.
- **File Overview** (`folder.file-overview`) is the required panel for every folder and
  starts expanded. It carries the rollup controls, the totals, and the detailed type
  distribution as one section.
- **README** (`folder.readme`) is a content panel only when a direct-child README
  exists.
- License and other future panels use the same contribution contract and appear only
  when applicable.

The Overview composer owns panel order, measure, gaps, responsive stacking, loading,
failure isolation, and disposal.
Panels own only their data and internal rendering.
They must not query sibling DOM, reserve ad hoc margins for another panel, or create a
second preview scroll owner.
Named placement bands (`summary`, `content`, `supplemental`) establish broad order;
optional finite numeric `order` values (default `0`, validated in
`overview-registry.js`) order panels within a band; and stable panel IDs break ties, so
asynchronous resolution and plugin load timing never rearrange the page.

Every contribution is a labelled semantic section.
The composer renders the label as a visible, document-aligned
[section heading](../../design-system.md#section-headings) above the panel body.
Collapsible headings contain the shared section-disclosure trigger, with its gray
trailing chevron and unchanged heading typography, plus an optional right-aligned
sibling action link (never nested inside the disclosure button).
Pulse Overview, Recent Activity, File Overview, and README start expanded as sibling
top-level sections and collapse independently in place without disposing their mounted
contents; Pulse Overview and Recent Activity persist their collapsed state independently
via `mb.prefs` (`folder.overview.collapsed`). File Overview uses the stable internal
panel ID `folder.file-overview`. It owns the only Overview control row; shared state
applies those choices to its own bodies and to Treemap.

Panel bodies use one of two presentations:

- A **surface panel** receives a flat host-rendered body and chrome typography.
  File Overview uses this presentation without surrounding cards.
- A **document panel** supplies its normal rendered-document surface.
  README therefore looks exactly like an ordinarily rendered Markdown file, including
  its metadata, diagnostics, breakpoints, table of contents, print button, and print
  behavior. Overview adds the shared section heading but does not override the document
  card. The card keeps its standard border and shadow at regular and wide document bands,
  then becomes borderless through KPress’s own narrow breakpoint.

“Panel” describes composition and lifecycle, not a requirement to draw the same box
around unlike content.
Surface content, section headings, and document content use one responsive alignment
contract and shared stack gap.
At regular and wide Markdown breakpoints, flat surface panels and section headings align
to the README card’s outer edges.
The shared column is bounded by `--doc-measure` plus its document insets.
The same `kpress-doc` container selects the card breakpoint for the README and a
standalone file. The Markdown mount supplies KPress’s rendering and the pane gutter for
both. See [Reading Width](../../design-system.md#reading-width).

Text the Overview draws itself starts on one left edge at every width: each panel
heading’s label, and a surface body’s controls, rows, and toggles such as **Details**,
start directly on the card’s outer edge (`--content-padding-x`, with
`--folder-overview-text-inset: 0px`), aligned with each section’s underline rule and
sibling root tabs.
The README’s prose keeps KPress’s responsive inset inside its card, as
a standalone file does, so it is not that edge.
The inset is declared once, outside any container query, because an inset that followed
the README’s would move the labels as the window widened.
`tests/test_folder_overview_alignment.py` measures the edge in Chrome at widths in all
three document bands.

Panel availability is independent.
A missing README removes only that region, and one failed optional panel gets a local
error without replacing Overview or its siblings.
Transient failures offer Retry; invalid or permanent failures provide the applicable
corrective action instead of a control that cannot help.
Printing includes only contributions that declare themselves printable; host summaries
and empty-state chrome stay off paper.

## Folder Rollup Loading

Directory totals and detailed rollups have separate readiness contracts.
The totals rows at the start of Files render from the inventory snapshot attached to the
selected folder and subscribe to the public directory-totals store for later revisions.
Navigation must never replace a known total with a fabricated zero or a loading
placeholder.

The type distribution and Treemap render only terminal rollup generations.
The distribution also publishes its validated terminal envelope to the per-directory
projection pool used by Files.
While a scan is pending, they keep their geometry stable and render the same
low-contrast pulsing block used by the navigation tally.
Provisional rows or rectangles are never painted and then reshuffled.
The motion is delayed briefly, respects reduced-motion preferences, and is replaced
atomically when the complete, truncated, or failed generation arrives.

Treemap repeats the fixed **Files** context immediately above the map.
It does not make that context collapsible and does not duplicate totals or scan state in
a footer sentence. Without a README the Overview prints nothing of its own: Command-P
prints the line saying the view is not printable, and no print button is drawn
([Print](../../design-system.md#print)).

An empty folder is still a completed Overview.
Files remains visible with the message **No files to summarize.** It renders no empty
bars, table, standalone tally, or synthetic “No README” document panel.
Loading, partial, empty, and failed states must remain visually and semantically
distinct.

## Pulse Tab

On a Git repository’s root (a local checkout root or a pinned Git revision root, gated
by `repository_context.offers_git_repo_root`), the `folder` plugin offers the **Pulse**
(`L`) view ahead of Activity, Contributors, and Treemap
(`builtin_plugins/folder/pulse-view.js` and `pulse-model.js`, loaded lazily with
`pulse-tab.css`). Plain folders and repository subfolders never offer the tab and
request none of its scripts, styles, or pulse routes.

- **Three vertical bands in one scrolling pane (“everything except the feed”).** Band 1
  renders the pulse summary KPI strip (`pulse-kpi-strip.js` calm hairline boxes:
  commits, deduplicated active contributors, pull-request and issue velocity on GitHub,
  releases on GitHub, branches and tags, and net default-branch churn on bounded
  windows), proportional CSS velocity bars, the commit timeline (upgrading bounded
  non-shallow windows up to `PULSE_COMMIT_BARS_MAX_COMMITS` in `settings.py` to
  per-commit stacked additions, deletions, and purple merge bars from
  `/api/git/pulse/commits` with hierarchical pull-request and native-stack grouping
  brackets from `commit_groups` on `GET /api/plugin/github/activity`, a `Per commit` /
  `By period` switcher when eligible, and clean degradation to the bucketed
  commit-cadence histogram), and the Mon–Sun weekday chart with explicit unit/timeframe
  captions, responsive X-axis ticks (`pulse-timeline-chart.js`), and a pending state
  while indexing. Band 2 renders the standalone collapsible GitHub-only **Releases**
  section (`data-section="pulse-releases"`) backed by the paginated
  `GET/POST /api/plugin/github/releases{-refresh}` projection (falling back to
  `repo_metadata`’s cached preview when absent), with an inline **Show all** section
  toggle and automatic scroll-driven pagination (`mb.mountInfiniteScrollSentinel`) once
  expanded, standalone `mb.refChip(..., { kind: "tag", menu: "inline" })`, lazy
  KPress-sanitized inert release notes via `github/release-markdown`, and plain-text
  excerpt fallback; on local-only repositories Band 2 stays hidden so plain Git tags
  never impersonate GitHub releases.
  Band 3 renders the collapsible two-column **Branches and Tags** section
  (`data-section="pulse-refs"`, 50/50 at `>= 52rem` and stacked on narrow containers),
  showing branches (enriched with linked pull-request rows from `/api/source/refs` and
  `github/activity?branch=`) beside Git tags using inline `mb.refChip` menus (zero
  ad-hoc buttons).
- **A count from a part of a list is a lower bound.** The pull-request and issue counts
  of the window come from the saved lists.
  While one of those is held only in part (`limited` in `pull_velocity`, `bounded` in
  `issue_velocity`), Pulse writes what it holds as “200+ opened” and leaves out a zero,
  which is not known to be none.
- **Deep links and counterpart routing.** Overview’s compact commit timeline opens
  `Pulse` (`L`) (`/view/#pulse`), the root `.view-header` latest release chip and
  Overview release links open `/view/#pulse-releases` (expanding and scrolling to
  Releases), and Overview branch/tag links open `/view/#pulse-refs` (expanding and
  scrolling to Branches and Tags).
  While `Pulse` is active on a GitHub repository root, **View on GitHub** routes to
  `/pulse` via `/api/counterpart?page=/view/&view=pulse` (restored on deactivate and
  dispose), and incoming GitHub `/pulse` URLs reduce to `/view/#pulse`.
- **Refresh and avatar identity.** Manual refresh runs through the shell’s navigation
  Refresh (`1`), with no duplicate toolbar Refresh button; release actor avatars keep
  their DOM `<img>` nodes across repaints.

## Activity Tab

On a Git repository’s root (a local checkout root or a pinned Git revision root, gated
by `repository_context.offers_git_repo_root`), the `folder` plugin offers the
**Activity** (`Y`) view ahead of Contributors and Treemap
(`builtin_plugins/folder/activity-view.js` and `activity-model.js`, loaded lazily with
`activity.css`). Plain folders and repository subfolders never offer the tab and request
none of its scripts, styles, or activity routes.

- **Dedicated chronological Activity Feed at the top of the tab.** With zero telemetry,
  releases, or branch/tag bands above it, the tab opens directly on the toolbar
  (timeframe chips defaulting to `All` via `ACTIVITY_DEFAULT_WINDOW`, branch scope,
  clearable contributor filter chip, and quiet freshness age cue), the honest source
  coverage bar, filter chips (`All`, `Pull Requests`, conditional `Stacks` when stack
  events exist, `Comments`, `Issues`, `Releases`, `Commits`, and `Branches and Tags`,
  with honest counts from `counts_by_kind` and `raw_counts_by_kind`), a subtle `Raw`
  (`grouped=0`) toggle under `All`, and the virtualized day-grouped stream mounted on
  `mb.objects.mountList` (`windowed: true`, single scroll owner `#preview-pane`). Rows
  lead with semantic icons and compact verb badges (`describeEventVerb` in
  `pulse-digest-rows.js`, re-exported by `activity-model.js`), entity refs, `.git-ref`
  and `.git-commit-sha` pills, and `[💬 N]` comment tallies (hidden when zero).
  Subsumed events sit behind pre-collapsed `Associated events (N)` disclosures
  (rendering inline `associated` rows synchronously when complete, fetching
  `/api/updates/item` on demand when truncated, and sub-grouping stack member pull
  requests ahead of transitive commit/ref plumbing), while clumped `Update/v1` rows
  expand `member_summaries` live with `"github-contributors"` identity normalization.
  Selecting `Commits` or `Branches and Tags` auto-ungroups (`grouped=0`) and shows
  clickable provenance links (`via #42`, `via Release vX`, `via Stack #N`), as does
  toggling `Raw` under `All`. Scrolling triggers automatic `v2` multi-span continuation
  via `mb.mountInfiniteScrollSentinel` with pinned `anchored_now` (surfacing a
  non-disruptive stale-activity refresh banner when scrolled down), renders an inline
  source-horizon divider where `github-activity`’s `covers_since` ends, and offers
  end-of-window expansion controls (`Switch to 90d` / `Show all history`) when a bounded
  window finishes.
- **A feed that lacks a source says so.** The feed is as empty for a source nobody has
  fetched as for one that holds nothing, so the coverage bar names, from the states in
  `/api/updates` (`SourceCoverage`), every source not loaded yet and every one that
  could not be loaded.
  The pull request and Issues sources with nothing saved are not loaded yet until their
  catalog’s last refresh fails, and then could not be loaded with its outcome: each
  reads its catalog’s refresh stamp (`catalog_stamp` and `issue_list_stamp` in
  `ActivitySnapshot`). It speaks of the feed as last read, which is not read again when
  the pull request or Issues list arrives.
  Two sentences stand for GitHub’s sources together: that the feed is local Git only,
  without a signed-in `gh`, and that GitHub activity refreshes, while the first is on
  its way. An empty feed says that nothing matches, or that there is no activity, only
  once every source has answered; until then it names, in the bar’s words, each that has
  not.
- **Shared projections, Overview / Contributors handoffs, and counterpart routing.**
  Overview’s `Recent Activity` panel (`repo.recent-activity`) acquires the canonical
  `"updates"` projection at `window=30d&scope=default` (reused with zero extra fetches
  when switching `Activity` to `30d`), while `Activity` (`Y`) defaults to `window=all`
  for immediate infinite-scrolling history.
  `Contributors` (`C`) links each contributor profile to `/view/#activity&actor=<id>`,
  and release feed rows jump cleanly to `Pulse` (`L`) at `/view/#pulse-releases`. While
  `Activity` is active on a GitHub repository root, **View on GitHub** routes to
  `/activity` via `/api/counterpart?page=/view/&view=activity` (restored on deactivate
  and dispose), and incoming GitHub `/activity` URLs reduce to `/view/#activity`.
- **Refresh and avatar identity.** Manual refresh runs through the shell’s navigation
  Refresh (`1`), with no duplicate toolbar Refresh button; when `"github-activity"`
  settles with a newer revision, `"updates"` refreshes once automatically, and feed
  actor avatars keep their DOM `<img>` nodes across repaints.

## Contributors Tab

On a Git repository’s root (a local checkout root or a pinned Git revision root, gated
by `repository_context.offers_git_repo_root`), the `folder` plugin offers the
**Contributors** (`C`) view ahead of Treemap
(`builtin_plugins/folder/contributors-view.js` and `contributors-model.js`, loaded
lazily with `contributors.css`). Plain folders and repository subfolders never offer the
tab and request none of its scripts, styles, or contributor routes.

- **Shared-axis activity and directory.** Band 1 renders the aggregate commit timeline
  (`axis.start` to `axis.end`) with a summary tally strip (`headingTallyHtml`). Band 2
  renders the ranked directory beside the in-app Contributor Profile panel in one
  responsive split container (`contributors-pane`), keeping every row’s CSS sparkline
  aligned to the exact horizontal bucket grid of the aggregate timeline.
- **GitHub identity unification and offline degradation.** On GitHub repositories,
  `contributors-model.js` merges local Git author identities (`git:<hash>`) that map to
  the same canonical GitHub login (`gh:<login>`) into one contributor, summing commits,
  co-authored commits, and sparkline buckets while preserving all merged `gitIds` for
  profile lookups and collapsible **Merged Git identities** disclosure (email addresses
  stay hidden until expanded via `include_identities=1`). Local-only Git repositories
  render offline with zero GitHub requests and no error banner.
- **What a row says of its GitHub account.** A row carries its login once GitHub has
  named one, and **Unlinked** only on GitHub’s own answer that its commit’s author has
  no account. A row GitHub has not answered for says nothing, whether it is not asked
  yet, being asked, held, failed, or a commit GitHub does not have
  (`ContributorIdentity` in `contributors-model.js`). While GitHub is being asked, one
  mark in the heading’s status slot says identities are on their way, and it is out of
  the flow, so its arrival moves nothing.
  While the tab waits with no account on screen it says why and offers Retry, as Pulse
  and Activity do. The tab in view asks as the reader’s page and asks afresh each time it
  comes into view; [Contributors](arch-plugin-github.md#contributors) says when it asks
  and what the server remembers.
- **Overview drill-down and counterpart routing.** In `Pulse Overview` (`repo.pulse`),
  Overview Top Contributors applies the same GitHub identity merge
  (`mergeOverviewTopContributors`), offers **All contributors** to open `Contributors`
  (`C`), and links each contributor row to `/view/#contributor=<id>` (resolved both on
  initial mount and live `metabrowser:navigation-fragment` updates).
  While `Contributors` is active on a GitHub repository root, the header’s **View on
  GitHub** link points to `/graphs/contributors` via
  `/api/counterpart?page=/view/&view=contributors` and restores the repository root link
  when deactivated or disposed.
- **Refresh and avatar identity.** Manual refresh runs through the shell’s navigation
  Refresh (`1`), with no duplicate toolbar Refresh button; both directory avatars
  (`?s=40`) and the profile’s 48 px avatar (`?s=80`) keep their DOM `<img>` nodes across
  repaints.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
