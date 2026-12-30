# Git History Interface

**Status:** Implemented.
This document covers the commit graph, commit rows, ref chips, and merge notation.

Shared controls, typography, and interaction rules are in the
[Design System](../../design-system.md).

## Git History

The history panel has its own vocabulary because it shows a structure nothing else in
the product shows, a graph of commits, but it borrows every general element it can: ages
come from [Age](../../design-system.md#age), change counts from
[Inline Change Stats](arch-plugin-diff-interface.md#inline-change-stats), and rows
follow the shared
[row height and hover](../../design-system.md#one-chevron-one-row-contract).
[Branch Chips](#branch-chips), defined here, is the reference for a ref chip on every
surface: a pull request’s header and the ref selector as much as a history row.

### Lane Colors

Five lane colors, `--git-lane-1` through `--git-lane-5`, assigned round-robin as lanes
open. They are **one set, not five independent choices**: the property that matters is
that the five stay distinguishable from one another, which belongs to the set, so a lane
color is never adjusted on its own and the set is identical in both themes: thin strokes
carry on either background.
This is the documented exception to the hue rule in
[Color and Theming](../../design-system.md#color-and-theming).

The lane a commit sits on colors its node, so a commit and the history below it read as
one line. `HEAD`’s lane takes the branch blue, `--git-ref-remote`, the color most branch
chips show. It does not take the local chip’s blue-green, though `HEAD` is usually on a
local branch: that hue sits beside lane 4’s teal, and a lane has to stay apart from the
five.

### Commit Nodes

**Every vertex is the same solid dot.** Shape carries no state.
At this radius a ring or a ring-and-dot reads as noise rather than meaning, and a hollow
center has to be painted with a copy of the row’s background, so every row state, hover
and selection included, would have to restate that color or the node would change shape
under the highlight.
What matters stays legible where it already is: `HEAD` by its lane color and its chip, a
merge by the arcs converging on it.

### Lane Curves

**Shifting lanes use Fritsch–Carlson monotone Hermite splines.** When a passing lane
shifts horizontally between rows, `renderCommitGraph` in `static/git-graph.js` computes
neighbor-aware boundary slopes using the harmonic mean of adjacent row slopes.
Rows continuing a same-direction diagonal draw straight segments (`L`) instead of wavy
per-row S-curves, while rows entering from or exiting into vertical lanes round smoothly
to vertical tangents with every cubic control point strictly inside
`[min(x1, x2), max(x1, x2)]` (zero outward bulge or wiggle across both full-height and
compact rows).

### History Rows

By default, commits left-align on `--pane-header-padding-x` and expand across the
available row width while the horizontally mirrored graph (`data-graph-side="right"` on
`.git-graph-list`) sits flush on the right edge with trunk (lane 0) anchored on one
vertical spine and side branches growing leftward.
Setting `data-graph-side="left"` (or `METABROWSER_SETTINGS.GIT_GRAPH_SIDE = "left"` /
`setGraphSide("left")`) swaps the graph back to the left edge without rebuilding SVGs.

Each row holds the commit body and the graph gutter:

| Part | Sizing |
| --- | --- |
| Graph gutter | Shrink-wraps **this row’s** lanes (`SWIMLANE_WIDTH` pitch in `static/git-graph.js`), right-aligned and mirrored by default (`data-graph-side="right"`), so lane 0 stays on one vertical spine while side branches only take space on rows that carry them. |
| Ref chips | Fixed, at the chip’s [one size](#one-size); shrink last (see below) |
| Subject | Bold for ordinary commits and regular weight for merges (`.git-graph-row-merge`), with a conventional-commit prefix regular ([Titles](arch-plugin-github-interface.md#titles)); takes the remaining space and absorbs the row’s shrinkage, ellipsizing |
| Author icon | Fixed, icon-only [actor identity](../../design-system.md#actor-identity) (`--actor-avatar-size` avatar or person glyph, centered in `.git-graph-meta`, with the author’s name as its accessible label; the full author name appears on the commit’s page and hover summary) |
| Age | Fixed, at the column’s end; never cut |

#### Show Merges and Compact Merge Rows

The Commits toolbar (`#nav-toolbar-git`) holds a **Show merges** checkbox (transient
view state, unchecked by default), with the commit count tally in the
`#nav-metadata-git` metadata band directly below it, matching the two-band layout of
Files, Pulls, and Issues.

- **Unchecked (default):** Plain merge commits (two or more parents, no refs) omit their
  repetitive commit subject, author icon, and age, rendering as message-less graph
  connector rows (`.git-graph-row-compact`) whose heights compress via an inverse-spring
  schedule (`compactMergeRunHeight` and `computeRowHeights` in `static/git-graph.js`,
  bounded between `COMPACT_MERGE_SINGLE_HEIGHT` for a lone merge and
  `COMPACT_MERGE_MIN_HEIGHT` for longer consecutive runs, with a solid junction dot at
  `COMPACT_MERGE_CIRCLE_RADIUS`). Ref-bearing merges (such as `HEAD` or release tags)
  stay at `SWIMLANE_HEIGHT` (`.git-graph-row-merge-refs-only`) showing only their ref
  chips so chips never clip.
  Compact rows remain clickable, hoverable (showing the full commit summary tooltip),
  selectable, and labeled for screen readers (`aria-label`); keyboard `J`/`K` navigation
  steps across authored commits and ref-bearing merges, skipping bare unlabeled compact
  merge rows.
- **Checked:** Every merge commit renders at full `SWIMLANE_HEIGHT` with its non-bold
  subject, author icon, and age, and `J`/`K` steps through every row.
  Toggling the checkbox re-anchors the top visible commit immediately with zero network
  requests.

When a row cannot fit everything, the order it gives way in is **subject, then chips,
never the author icon or the age**: an age pushed off the row is information lost, an
ellipsized message still reads, and a halved branch name does not.
Rows are independent, with no shared column, which is also what lets a new page of
history be appended to the list instead of rebuilding every row above it.
The subject and the age share the row’s size and a baseline, while the graph gutter, ref
chips, and author icon stay centered; see
[Row Text Shares a Baseline](../../design-system.md#row-text-shares-a-baseline) and
[Type Scale](../../design-system.md#type-scale).

### Git Commit Summary

The selected commit begins with one `.git-commit-summary` component rendered by
`renderCommitSummary` in `static/git-panel.js`. On the commit’s page it is a
[page header](../../design-system.md#page-headers), in a pull request’s header’s order,
every line under the subject at the body size; its anatomy has one order:

1. subject, bold, with a conventional-commit prefix regular
   ([Titles](arch-plugin-github-interface.md#titles));
2. the author, `.git-commit-byline`, as the shell’s
   [actor identity](../../design-system.md#actor-identity): the avatar’s box, holding
   the resolved contributor avatar or the person glyph, then the bold full author name
   (with a muted `@login` handle when distinct), where a pull request has its author;
3. the identity group, `.git-commit-revision-line`: the short revision, its copy button,
   and the refs, which wrap under it when there are many, where a pull request has its
   branches;
4. the age, `.git-commit-ages`: “Committed 3d ago”, muted, the age in its freshness ink
   with the exact time in its tooltip, where a pull request has its row of ages;
5. the commit’s changes: its
   [size line](arch-plugin-diff-interface.md#change-size-line), `.git-commit-size` in
   the full summary and `.git-commit-size-line` in the compact one, then in the full
   summary its [Diff summary](arch-plugin-diff-interface.md#diff-summary), in
   `.git-commit-diff-summary`, where the commit’s diff draws it, and in the compact one
   `.git-commit-change-stats`; and
6. the commit description, when present.

The compact summary keeps one line of metadata, `.git-commit-meta`: the identity group,
then the full [actor identity](../../design-system.md#actor-identity) (avatar box and
bold author name) and the age.

The identity group shows the commit’s refs as the Git history row does, with the same
kinds, trunk, and HEAD marks ([Branch Chips](#branch-chips)). The full summary makes the
revision copyable; the compact summary keeps the familiar copy glyph noninteractive.

The Diff summary is the commit page’s one statement of its changes, as on a pull
request’s page, with the same header and words, collapsed until it is opened; only a
commit past the comparison’s bound on files says its count again, in the note that the
diff is bounded.
The diff draws it in the summary’s place before the page is shown, so it
is there at first paint, and it is there for a commit of one file too.
Until the diff draws it, and where the diff is not drawn, as when the diff plugin is
absent or the comparison fails, the place says the commit’s line totals in one line,
painted as a diff’s line is where its tree did not load, “+1,234 −3,423”, its file count
on the [size line](arch-plugin-diff-interface.md#change-size-line) above; a failed
comparison says so in the diff’s place.
The size line says the file count at first paint and the commit’s size once
`GET /api/git/commit-size/<rev>` answers it, which the page asks beside its body.
A detail with no count of files leaves the place empty, and it takes no room.
The commit hands the diff its own totals, which the server counts over the whole commit
before it caps the list of files, and for a list cut short at the comparison’s bound
(`MAX_MANIFEST_FILES` in `diff/adapters/git.py`) the summary’s header says those
([Diff Summary](arch-plugin-diff-interface.md#diff-summary)). The summary’s place is on
the subject’s edge with its toggle hung into the gutter, as every Diff summary’s is; its
header, at the body size, wraps in a narrow pane, breaking after a dot, before the page
is shown; opened, its tree is under it and above the description; and with no diff the
totals line is one row under the age line.
`tests/test_git_commit_summary_chrome.py` holds it, and its measurements are in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#git-commit-summary).
The compact summary, in a tooltip, has no diff: below the identity metadata, its
`.git-commit-size-line` says the
[size line](arch-plugin-diff-interface.md#change-size-line), “**32** files changed ·
**56.9 KB** compressed (**193.9 KB** raw diff)”, and its `.git-commit-change-stats`
child says the commit’s changes in the Diff summary’s words and paint, through the same
parts and painters (`changeSummary` and the
[brief change line](arch-plugin-diff-interface.md#brief-change-line)): “**4 A**, **28
M** · +1,921 −160”, in the summary’s order, painted by the
[count summary](../../design-system.md#count-summaries-bold-their-numbers)’s rule.
The hover asks for the size beside the detail and shows the card once, with the size if
it is in by then; a later hover has it kept.
Its families are Git’s, exact file-status families with Git’s letters: `A` contains
added and copied files, `D` deleted files, and `M` modified, renamed, and type-changed
files, so a rename that the commit page’s Diff summary counts as `R` is an `M` here.
These families cover every supported file status exactly once.
A zero family is omitted.
The server computes all counts before bounding the returned file list, so a large commit
remains exact. Line totals are the
[inline change stats](arch-plugin-diff-interface.md#inline-change-stats), in the shell’s
number format with a true minus sign.
A count the commit does not know is “?”. A screen reader is told the line in words, “32
files changed: 4 added, 28 modified; 1,921 lines added, 160 deleted”, and not its
letters and marks.

The full subject uses `.page-heading` at `--page-title-font-size`, the PR title’s scale.
Its summary starts at the pane’s content edge and uses `.page-reading-column` for the
maximum reading width.
The full summary’s lines and the compact subject, author, age, and change line use
`--body-font-size`. The ref badges are chips, at the chip’s [one size](#one-size).
Among the row’s text the revision is the one deliberate exception: it is monospace, at
the row’s size, with its face scaled to the sans’s x-height so it reads at the size of
the text beside it ([Short Commit IDs](#short-commit-ids)). The compact tooltip is
bounded by width and subject line count, not made denser with smaller type.
The optional full-summary description is chrome prose, as a PR description is
(`.chrome-prose`), at `--document-body-font-size` and `--kpress-line-height-normal`. It
is Markdown, set as a PR description is: the body after the subject line, rendered by
`GET /api/git/commit-markdown/<rev>` through KPress and the inert allowlist, in a KPress
article (`placeCommitBody`), so a body hard-wrapped at 72 columns reflows into
paragraphs, `-` and `*` lines are lists, and indented and fenced code stays code.
Git’s trailers, such as `Signed-off-by:`, follow the prose as written, one per line, in
the muted ink (`.git-commit-trailers`). `src/metabrowser/git/message.py` says how a body
differs from a description: which lines are trailers, why only an absolute link keeps
its address, and the size past which a body is not rendered.
Until its Markdown comes the message as written is held out of sight, as a PR text’s
source is, and where the Markdown will not come it shows as written, wrapping long text,
with a notice when the reason is the reader’s to know.
Commit descriptions and PR discussion cards share `.page-card`: the normal page
background, text ink, border, and chrome radius.
Each content type owns its inner padding; code blocks and diffs keep their source
typography and spacing.

Pointer hover on a Git history row uses `.git-commit-summary-compact` as the tooltip
projection of this component.
It retains the subject, author, short revision, age, and two-row change stats, while
omitting the commit description.
Refs remain beside the revision just as they do in the full summary and Git history.
The subject is clamped to two lines so one message cannot take over the viewport.
The familiar mark beside the revision is a noninteractive copy glyph, not a control:
tooltips remain supplementary and never own actions.
Selecting the commit exposes the real copy button in the full summary.
Keyboard focus does not open or retain the compact tooltip.
Arrow, K, J, Enter, and Space selection dismisses any pending or visible pointer-owned
tooltip before navigation.

The component owns commit identity and message only.
The comparison, files outside the served root, and truncation notice are siblings under
`.git-commit-view`, because they describe the rendered change rather than the commit
summary. A revision-hosted comparison draws its
[Diff summary](arch-plugin-diff-interface.md#diff-summary) in the summary’s place, at
the page’s top, not in its toolbar, so the page has one set of totals; a patch file
opens with its own in its toolbar.

Do not assemble commit-summary fragments in `renderCommitDetail` or add a second root.
`tests/test_design_vocabulary.py::test_git_commit_summary_is_one_component` maintains
the renderer, root, child, styling, and documentation contract.

### Short Commit IDs

**A short commit ID looks the same wherever it appears, as GitHub’s do: always the same
length, always monospace, always the same gray, and always the size of the text around
it.**

- **One length.** Every line that names a commit shows the first `SHORT_COMMIT_CHARS`
  characters of its full ID, from one formatter on each side:
  `MetabrowserFormatters.shortCommit` in `static/formatters.js` on the page, which
  plugins reach as `metabrowser.shortCommit`, and `short_commit` in `commit_ids.py` on
  the server and in the CLI. The ID is cut from the full one, never asked of Git, whose
  abbreviation grows in a large repository; the full ID stays a copy or a link away
  ([Copyable Identifiers Use One Delegate](../../design-system.md#copyable-identifiers-use-one-delegate)).
- **One look.** A shown ID is an element of class `.git-commit-sha`, the commit-ID face:
  `--font-mono` and `--muted`, whatever ink the line around it has.
  A tooltip or a CLI message is plain text, so there it is the same length in the text’s
  face.
- **The size of the text around it, by a measured ratio.** The ID sets no size and
  inherits its line’s, and its monospace face is scaled so its x-height is the sans’s:
  `font-size-adjust` with `--font-sans-ex-height`, the x-height each font set’s sans has
  per em, which `static/styles.css` states beside the sans with its measurement.
  The ratio is the sans’s and not one of sizes because the monospace face is the
  engine’s: Chrome draws Menlo and WebKit SF Mono, whose x-heights differ, so one ratio
  of sizes would match one engine only.
  At one nominal size the mono face read larger than the sans, and a size one step down
  the ramp matched only the line it was chosen for: the navigation heading’s ID read
  larger than the name beside it.
  No context sets an ID’s size, and its line box is its glyphs’ (`line-height: normal`),
  so in the lines measured, a ref selector row, a commit’s page, and a pull request’s
  commit row, it does not make its line taller.

It holds in the branch and tag chooser’s button and rows, the navigation heading of a
pin with no mirror, a commit’s page and hover card, a mirror’s freshness row, and a pull
request’s timeline and offers, a linked ID among them, which hovers with an underline
and stays gray. It holds outside the page too: a development version’s label
(`commit-length` in `pyproject.toml`), the version line after it, and the macOS app’s
About box (`AppIdentity.shortCommitChars`), which cuts the full ID the build records.
`tests/test_short_commit.py` holds the lengths equal, the app’s through
`tests/test_macos_app_pins.py`, and fails a display that abbreviates a commit any other
way.

### Branch Chips

Git ref chips (`.git-ref`) are their own vocabulary, not filter chips.
Every one is drawn by `mb.refChip` or `mb.refChipHtml` in `static/plugin-sdk-views.js`,
and a merge’s two by `mb.mergeRefs` ([Merge Direction](#merge-direction)); no surface
builds its own. A chip answers three questions, each with its own signal: what kind of
ref it is, whether it is trunk, and whether `HEAD` is on it.

#### One Size

Ref chips come in two explicit named builder forms, never restyled from their
surrounding context:

- **Compact (default `.git-ref`):** Used in space-tight and list/overview contexts—the
  Files-tab branch chooser trigger (`source-ref-selector.js`), Git commit history lines,
  `/pulls` overview wide rows, Repo Overview, ref-chooser dropdown menus and list rows,
  hover cards, and dense tables—where the box uses `--compact-chip-height`,
  `--compact-chip-padding-inline`, and `--git-ref-font-size` in
  `src/metabrowser/static/styles.css`. Overview rows keep full-width names, while only
  space-tight Commits nav rows compact long labels via `compactRefLabels`.
- **Standard (`.git-ref-standard` via `{ size: "standard" }`):** Used in prominent
  detail page headers—pull-request headers, stack headers, and commit page headers—where
  the box uses `--badge-height`, trimmer `--tag-padding-inline`, and `--nav-font-size`
  in `src/metabrowser/static/styles.css`.

Nothing about a chip follows the text it sits in.
When the type was a ratio of that text and the box stayed one height, a name sat level
in a history row and low in a commit’s header, where the text is larger.

| Property | Rule | Why |
| --- | --- | --- |
| Size | `--git-ref-font-size` (compact) / `--nav-font-size` (standard) | Fixed lengths, never derived from surrounding text |
| Weight | `--weight-bold` | The name carries the meaning |
| Line height | `--compact-chip-height` / `--badge-height` | Sets box height and centers the label; compact fits a `HEAD` ring inside a history row |
| Corner | `--radius-tag` | Distinct ref-chip identity across contexts |
| Padding | `--compact-chip-padding-inline` / `--tag-padding-inline` | Inverse chips take trimmer inline padding; tags add room on the left for their notch; the menu chevron overlays the chip ([Action Menu](#action-menu)) |
| Width | A maximum in em, ellipsized, with the full name in its tooltip | Scales in em of each tier’s own font size; the measurement is beside it |

`test_branch_chips_are_one_size_everywhere` in `tests/test_design_vocabulary.py` holds
the mechanism, not the pixels: it fails on a rule in any shipped stylesheet that sets a
chip’s type or box from a context, and on a size token with a part that resolves against
the chip’s surroundings.
What each context’s chip measured before and after is in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#branch-chip-sizes).

#### Kinds and Forms

| Kind or mark | Token | Form | Cue besides hue |
| --- | --- | --- | --- |
| Remote branch | `--git-ref-remote`, blue | Solid inverse (`background: var(--git-ref-ink); color: var(--git-ref-bg);`) | In a history, and in a checkout’s ref selector, the name carries its remote, `origin/topic`; a merge and a mirror’s ref selector show only remote branches |
| Local branch | `--git-ref-local`, blue-green | Solid inverse | A name with no remote |
| Tag | `--git-ref-tag`, amber | Solid inverse, notched left edge, `<v1.0)` | The notch |
| `HEAD` | Its kind’s color, `--git-ref-ink` | Additive outer ring (`.git-ref-head`), kept inside a history row’s clip | The ring |

Hue is never the only cue: shape carries tags separately from branches, because a reader
who does not separate the branch and tag hues would otherwise see one vocabulary with
two colors. Every ref chip uses the solid inverse form everywhere; `is_trunk` remains
factual server metadata on `/api/git/*`, not a separate visual inversion.
`HEAD` is an additive outer ring (`.git-ref-head`) so it never changes the chip’s fill.

#### Which Kind Each Context Gets

A chip’s kind says where the ref lives, and `HEAD` comes only from the server, so a
definition cannot differ between two places.

| Context | Drawn from | Kind | `HEAD` | Menu |
| --- | --- | --- | --- | --- |
| A checkout’s history row | The history page’s refs (`renderRefBadges` in `static/git-panel.js`) | The wire’s `kind`: `refs/heads/` local, `refs/remotes/` remote, `refs/tags/` tag | The ref’s `is_head` | Beside the row |
| A mirror’s history row | The same | Its branches are `refs/remotes/origin/…`, so remote; its tags, tag | None: a pin is detached | Beside the row |
| A commit’s summary | Its detail’s refs, the same parser as the row | As its row | As its row | In the chip |
| A commit’s tooltip | The same | As its row | As its row | None: a tooltip owns no action |
| A pull request’s header | `mb.mergeRefs`, head → base | Remote: GitHub’s branches, a fork’s as `owner:branch` | Never | In the chip |
| The Files revision row and chooser list | `mb.refChip` in `static/source-ref-selector.js` | Tag for a tag. A mirror’s branch is remote. A checkout’s own branch is local and its remote-tracking branch remote | Never. The list says “checked out” beside the branch a checkout’s `HEAD` is on | The revision button opens the chooser. Its current-source summary holds the ref’s action chip |

The reasons:

- **A pull request’s branches are remote** even when a checkout has a local branch of
  the same name. They are the hosted repository’s refs, and the local branch is another
  ref that can point elsewhere; in the checkout’s history it is a local chip.
- **The ref selector never draws `HEAD`.** A checkout’s list says “checked out” beside
  the branch `HEAD` is on.
  The mark would say the page is there, and it is not: that branch, chosen, shows its
  last commit, and the working tree is the row above the list.
- **`HEAD` belongs to a checkout.** Only refs from Git carry `is_head`, and a pin, a
  mirror’s page, is detached.

`test_each_context_assigns_its_chip_kind` in `tests/test_design_vocabulary.py` holds
this table against the code that draws each context, and `tests/test_git_api.py` holds
that a commit’s detail and `/api/git/refs` carry the refs its history row does.

#### Color

Every ref chip uses its kind color (`--git-ref-remote`, `--git-ref-local`, or
`--git-ref-tag`) as the solid fill and `--git-ref-bg` as the inverse text ink.
The three ref colors are one lightness and three hues, and the dark theme raises their
lightness so they stay the same three colors.
The branch most chips show is remote, so remote is the blue.
The local blue-green is clear of that blue, of a merged pull request’s purple, and of
the tag’s amber. Each pairing reads at 4.5:1 or better in both themes, and the figures
are beside the tokens in `styles.css`.
`test_branch_chips_are_blue_and_never_a_merged_pull_requests_purple` in
`tests/test_design_vocabulary.py` holds the contrast, the blue, and the distance from
the merged purple.

#### Action Menu

Click a branch or tag chip to open its menu.
Click the same chip again to close it; it closes as
[every menu closes](../../design-system.md#every-menu-closes-alike).
A down chevron fades in over a translucent backdrop at the trailing edge on hover,
keyboard focus, and while the menu is open, and under the pointer the chip takes the
[clickable chip’s](../../design-system.md#clickable-and-static-chips) hover ground.
The transition uses `--transition-fast` and is skipped under reduced motion.
Long names use the entire chip at rest.
The chevron uses the same neutral ink as other menu triggers.
In a clickable history row or ref chooser, the chip’s menu trigger is a separate control
above its visible chip.
In the [Files revision row](../../design-system.md#the-ref-selector), the ref is part of
the chooser’s one button.
Its action chip lives in the open chooser’s current-source summary.

The menu header stacks two lines: the muted ref kind (`.git-ref-menu-kind`) above the
primary-ink ref name (`.git-ref-menu-name`). **Copy Branch Name** and **Copy Tag Name**
copy the underlying name.
**View This Branch** or **View This Tag** uses the in-app right arrow and selects the
full ref, including its Git namespace, through the same source-switch route as the
chooser. The current-source summary chip offers copying and an applicable GitHub
destination. Choose the checked-out branch in the chooser to open its committed snapshot
from a live working tree.
**View PR Head in Metabrowser** uses the same arrow and opens the PR snapshot when it is
available in the mirror.
**Open on GitHub** shows the destination and uses the same external arrow as the
repository menu. The remote action appears when the app can identify the matching GitHub
repository and ref.

#### Compact Labels in Tight Spaces

In space-tight contexts—currently only Commits tab navigation rows (`.git-graph-row`,
via `compactNavRefLabels` in `static/git-panel.js`)—long ref names are compacted before
rendering so narrow navigation columns keep room for the graph gutter, commit subject,
and author/age metadata.
Every other surface (commit summary headers, commit hover cards, pull-request and stack
headers, the Files revision row and chooser, and folder views) keeps full-length labels.

The shared helpers `mb.compactRefLabel` and `mb.compactRefLabels` in
`static/plugin-sdk-views.js` own the rule, governed by `DEFAULT_COMPACT_REF_MAX_CHARS`,
`DEFAULT_COMPACT_REF_MIN_PREFIX`, and `DEFAULT_COMPACT_REF_MIN_SUFFIX` in the same file:

- Labels already within `DEFAULT_COMPACT_REF_MAX_CHARS` Unicode code points pass through
  unchanged.
- Longer labels replace one contiguous window with a single ellipsis (`…`, U+2026)
  counted inside the budget, segmenting by grapheme clusters so combining marks, flags,
  and ZWJ emoji are never split, never cutting before `DEFAULT_COMPACT_REF_MIN_PREFIX`
  grapheme clusters, and keeping at least `DEFAULT_COMPACT_REF_MIN_SUFFIX` trailing
  grapheme clusters when the budget allows.
- Candidate windows are scored against the corpus of known ref names in the view,
  preferring to elide shared subsequences (minimizing unique characters lost first, then
  favoring more common shared runs and delimiter boundaries, with clean tail-favoring
  middle elision as the tie-breaker) and resolving collisions deterministically across
  distinct refs via bipartite matching.

`mb.refChip` and `mb.refChipHtml` accept `displayLabel` for the visible `.git-ref-label`
text while keeping the full `label` in `data-tip-text`, interactive `aria-label` (and
`.sr-only` text on non-button compacted spans), and `data-ref-menu`, so tooltips,
assistive names, the action menu header, copy actions, in-app navigation, and GitHub
links always use the complete ref name.
`mb.mountRefMenus` mirrors the full `label` onto `.git-ref-menu-hit`’s `data-tip-text`
whenever the underlying chip is compacted, CSS-ellipsized, or clipped by its row, and
omits it on unclipped full-length chips
([Tooltips Add Information](../../design-system.md#tooltips-add-information)).

### Merge Direction

A merge between two branches always reads **source → target**, left to right: the branch
whose commits merge, an arrow, and the branch they merge into.
For a pull request that is its head, then its base: `claude/x → main`.

Reading order is the direction of change, so the eye follows the commits.
Never write “into … from …”, which names the target first and makes the reader reverse
the sentence, and never `target ← source`. A sentence keeps its verbs and the branches
follow it in the notation: the pull request page’s header reads “octo wants to merge 1
commit” or “octo merged 1 commit”, and under it `wip → topic`. A rename in a diff reads
the same way, `old → new`.

| Part | Rule |
| --- | --- |
| Markup | `mb.mergeRefs(source, target, options)` in `static/plugin-sdk-views.js` writes every merge; no surface places its own arrow. Each side is `{name, label}` and becomes a [branch chip](#branch-chips), and `options` (`kind`, `menu`) applies to both |
| Arrow | `.merge-refs-arrow`: `→` (U+2192) in `--muted`, at the size of the text around the merge, which the group inherits; each chip is its own one size. The spaces around it are text, so a copied selection reads `wip → topic` |
| Accessible name | The arrow is `role="img"` with `aria-label="merges into"`, so a screen reader reads “wip merges into topic” in document order. It has no tooltip: the names beside it say the merge, and a chip cut short carries its own full name ([Tooltips Add Information](../../design-system.md#tooltips-add-information)) |
| Right to left | The group is `dir="ltr"`, an isolated left-to-right run as a path or a branch name is. The arrow points from source to target whatever the surrounding direction, the glyph is never mirrored, and the document order, source first, is the order a screen reader reads |
| Narrow places | The group is a three-column grid in which the names shrink and the arrow never does. The two names share the room equally: a name that fits in its half keeps all of it, the longer one gives way first, and each ellipsizes inside its chip with the full name in the chip’s tooltip. The group is never narrower than both chips’ padding, an ellipsis in each, and the arrow. The pull request header gives the merge a line of its own, under the author’s sentence, so only the names give way there |

A Pulls row names no branches: the pull request’s page names them, and the row’s room
goes to its title.

The rendered group, for a pull request from `wip` into `topic`:

```html
<span class="merge-refs" dir="ltr">
  <button class="git-ref git-ref-remote git-ref-action merge-refs-source">…wip…</button>
  <span class="merge-refs-arrow" role="img" aria-label="merges into"> → </span>
  <button class="git-ref git-ref-remote git-ref-action merge-refs-target">…topic…</button>
</span>
```

It appears in the header of
[the pull request page](arch-plugin-github-interface.md#the-pull-request-page); a new
surface that shows a merge calls `mergeRefs`.
`test_merges_read_source_to_target_in_one_notation` in `tests/test_design_vocabulary.py`
holds that the page calls it head first, draws no ref chip of its own, and never writes
`←`, that a Pulls row does not call it, the arrow’s name, direction, floor, and tokens,
and the rules by which a Pulls row’s author ends its run and its age ends the row.
The page’s session holds the order, the arrow’s name, and the literal refs it draws.

### File Change Status

File-summary letters share one muted semantic palette across Git history, commit
summaries, diff headers, PR changed-file trees, and the
[Diff summary](arch-plugin-diff-interface.md#diff-summary)’s header and a commit’s hover
card, whose status counts read “10 A, 5 D, 4 M”, each count bold in its status’s color
with its letter
([Count Summaries Bold Their Numbers](../../design-system.md#count-summaries-bold-their-numbers)).
The letter and accessible status name carry the meaning even without color.

| Change | Letter | Color |
| --- | --- | --- |
| Added or copied | A, C | Green |
| Deleted | D | Red |
| Modified or type changed | M, T | Dark yellow / ochre |
| Renamed | R | Blue |
| Unmerged | U | Red |
| Unchanged, untracked or unknown | Status label or ? | Neutral |

These are application conventions, consistent with the
[Primer semantic color roles](https://primer.style/product/getting-started/foundations/color-usage/),
not a universal Git color standard.
Theme tokens keep letters legible on normal, hovered and selected surfaces.
They do not change addition/deletion counts or patch-line backgrounds.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
