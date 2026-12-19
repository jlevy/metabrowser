# Diff Plugin Interface

**Status:** Implemented.
This document covers change summaries, file bars, and comparison controls shared by diff
surfaces.

Shared controls, typography, and interaction rules are in the
[Design System](../../design-system.md).

## Diffs

Diff surfaces serve a commit, a comparison, and a pull request’s Changes tab, and they
share these rules wherever they appear.

### Inline Change Stats

The `+N` / `−N` pair that rides beside a filename wherever a surface reports change
size: `.diff-stat-add` in `--status-success-text`, `.diff-stat-del` in
`--status-error-text`, always in that order, using the true minus sign, at the size of
the text it rides in, and always `--weight-bold`: the pair is data, and it must read at
a glance. A total of zero is left out, and a file of no lines changed reads “0 lines”.
The pair is the [brief change line](#brief-change-line) of its line totals alone, built
and painted by the one component wherever it is drawn: `changeLine` and its painters,
`changeLineNodes` and `changeLineHtml`, in `static/formatters.js`. A tree of changed
files reaches it for a file’s row and a folder’s through `changeStats` in
`static/changed-files-tree.js`; a diff’s file bar (`renderFileBar` in
`builtin_plugins/diff/diff-view.js`, through the SDK) and a commit page’s file list
(`static/git-panel.js`) call it directly, so a change set, its folders, and its files
read identically and leave out a zero total by one rule.
Kind letters reuse the same mapping (added is `--status-success-text`, deleted is
`--status-error-text`), and no diff surface introduces a local green or red.

### Brief Change Line

**A change set said in brief, its statuses and its line totals, “**10 A**, **5 D**, **4
M** · +1,234 −567”, is one component, the brief change line.** It has one builder and
one painter: `changeLine` builds it from the model `describeChanges` reads, the statuses
in the header’s order, each with its letter, word, and count, and the line totals, and
`changeLineNodes` and `changeLineHtml` paint it (`static/formatters.js`). A plugin
reaches both through the SDK, `metabrowser.changeLine` and `metabrowser.changeLineNodes`
([plugins](../../plugin-sdk-reference.md)). It is the
[count summary](../../design-system.md#count-summaries-bold-their-numbers)’s rule in one
element, `.change-line` in the shell’s stylesheet: each status a status count, the
commas and the dot muted, and the totals the
[inline change stats](#inline-change-stats).
The statuses and the dot after them are one item (`.change-line-group`), so a line that
wraps breaks after the dot and no line starts with one, and its gap is the Diff
summary’s. A change set of no statuses is its totals alone, “+1,234 −567”, and a count
it does not know is “?”. A total of zero is left out, so a change set that only adds
lines reads “+1,234” and one that only deletes them “−567”, since a “−0” is noise
wherever the line stands; totals both nonzero, or not known, read both, and a change of
no lines reads “0 lines”, muted at its line’s weight (`.change-line-none`), said “no
lines changed”.
Its `label` says it in words for a screen reader, “10 added, 5 deleted, 4
modified; 1,234 lines added, 567 deleted”, and on a line whose name does not, its hidden
dot says a comma in its place (`spoken`). The [Diff summary](#diff-summary)’s header is
this component, after its file count, “35 files changed · ”, only where no
[size line](#change-size-line) above it says the count; a commit’s
[hover card](arch-interface-git-history.md#git-commit-summary), a commit page’s totals
line, a pull request’s row in the Pulls tab
([The Pulls Tab](arch-plugin-github-interface.md#the-pulls-tab)), and a stack’s heading
there ([Stack Groups](arch-plugin-github-interface.md#stack-groups-in-the-pulls-tab))
draw it too; the last two draw its line totals alone, with no statuses, on a Pulls row’s
last line under the run of its title, number, and author.
It sets no size or ink of its own, so it takes its line’s.
`tests/dom/count-parts-session.js` pins its markup (`cli-ui-count-parts.tryscript.md`),
and `test_count_summaries_mute_their_punctuation_and_ink_their_status_counts` its rule
and that no plugin writes its classes itself.

### Change Size Line

**A change set’s size, “77 commits · 83 files changed · 2.3 MB compressed (14.0 MB raw
diff)”, is one component, the change size line, on its own line above the
[Diff summary](#diff-summary).** The Diff summary under it then says only what kinds of
change and how many lines, its [brief change line](#brief-change-line), so every change
set says its statuses one way and its scale on the line above.
It has one builder and one painter, `changeSizeLine` and `changeSizeLineNodes` or
`changeSizeLineHtml`, view helpers of the SDK (`static/plugin-sdk-views.js`) rather than
a startup script, since only these pages and the hover card draw it; each paints through
the shell’s one painter of a count summary.
A plugin reaches them as `metabrowser.changeSizeLine` and
`metabrowser.changeSizeLineNodes`.

- **What it says.** How many commits, where the change set has more than one to speak
  of: a pull request always, and a merge commit the commits it brings in; how many files
  changed; and, once known, the size Git pushes for it, “compressed”, then its patch’s
  size, “raw diff”, in parentheses ([Change Sizes](arch-git.md#change-sizes)). A count
  not known is “?”; a size not known, or not yet answered, is left out, and the line
  says its counts until it comes.
- **How it is painted.** The commit and file counts use the
  [count summary](../../design-system.md#count-summaries-bold-their-numbers) style.
  The compressed and raw values use the Files navigation’s blue size style, including
  its weight threshold.
  The words and parentheses keep the line’s ink and weight.
  Each muted dot stays with the group before it by a no-break space, and a screen reader
  says a comma.
- **Its tooltip.** The size says what each size is, “2.3 MB compressed: what Git pushes
  for this change…”, which its words cannot
  ([Tooltips Add Information](../../design-system.md#tooltips-add-information)).
- **Where it is.** A page header’s line above its Diff summary, on a commit’s page
  (`.git-commit-size`) and a pull request’s (`.github-pull-size`), and a commit’s hover
  card’s line above its change line
  ([Git Commit Summary](arch-interface-git-history.md#git-commit-summary)). On a pull
  request’s page its row is as tall as the summary’s and holds the shell’s pending
  placeholder while the summary waits, so neither row moves the tabs, and it is one
  line, cut short at the row’s end in a narrow pane.

`tests/dom/git-panel-behavior.js` pins its words on a commit’s page and hover card,
`tests/test_git_commit_summary_chrome.py` its ink and weight in both themes, and
`tests/test_github_pull_header_chrome.py` its row on a pull request’s page.

### Diff Summary

A change set has one Diff summary, and it starts collapsed.
A page with a header of its own holds it at its top, on every tab, so the counts are not
inside the changes: a commit’s page under the commit’s identity, in its
[commit summary](arch-interface-git-history.md#git-commit-summary), where the commit’s
diff draws it (`summaryHost`), for one file too; and a pull request’s page as its
header’s last row ([Layout](arch-plugin-github-interface.md#layout)), which the page
draws from the comparison it reads, through the diff view’s `summary`, while its Changes
diff draws none (`summary: false`). Elsewhere, as in a patch file, a diff of more than
one file opens with it in the toolbar beside the layout control.
While a page waits for the comparison its summary is drawn from, the summary’s place
holds the shell’s pending placeholder: the navigation tally’s gray block and slow pulse
(`.tally-pending`), shown only after the quiet period (`.mb-delayed-loading`,
`--loading-state-delay`), in the header’s type, centred on its row’s line from the row’s
start, and as wide as a summary of one status, so the summary takes its place and
nothing moves
([Loading States Are Shapes, Not Sentences](../../design-system.md#loading-states-are-shapes-not-sentences)).
The wait starts when a comparison is on its way, before the page has one: on a pull
request’s page, from the first paint of a page whose read will bring one, before its
first answer and while its own fetch is running, still to be sent, or waiting for the
reader; a core preview whose read prepares the comparison with the record; or a record
whose comparison the page asked the server to prepare.
One placeholder carries the wait from the first paint through the core and its record to
the read, with one quiet period and one pulse, so the row is never empty while the
comparison is on its way.
Where the pull request’s changed-files list is cached, the list a Pulls row’s change
line sums, the place holds that list’s line instead of the placeholder: “2 A, 3 D, 31 M
· +2,076 −224”, the summary’s header’s words with no chevron, which the header brings
after them, in the same place, so the summary that replaces it moves no word, and the
size line above says its file count, “36 files changed”.
It is drawn only once the page knows the head, and only for a list of that head and its
base, the record’s comparison’s base commit or the pull request’s base branch, so a
pushed or retargeted pull request never shows an earlier list’s counts; the placeholder
waits instead. It stays when the wait ends with no summary.
A page opened from a Pulls row draws it from the row’s line with no request, unless the
Pulls tab marked that line out of date (`builtin_plugins/github/pull-summary-brief.js`).
The wait is the read in flight: on Changes the mounted diff’s, so a newer comparison the
record names waits until the reader takes it.
A pull request that is not GitHub’s, a server with no store to compare in, a core whose
read prepares no comparison, and a read that failed with nothing running have nothing on
their way, and only Changes asks for their comparison; before the server’s first answer
the page cannot tell, so on such a server the placeholder ends with that answer.
A read that draws no summary, because it failed or its comparison is not a valid
document, leaves the place empty until a read of the same comparison starts again: at
the page’s next paint, such as a switch of tab or a poll that repaints it, or a Retry,
so a placeholder never outlives its wait and every wait has one.
A summary already drawn stays while a newer comparison is read
([Refreshing Content](../../design-system.md#refreshing-content)), and the newer one’s
summary replaces it in one step.
A pull request’s header shows it on every tab.
A commit’s page never shows it: the shell stages that page out of sight until its diff
has drawn the summary, so its place does not wait in view.
The row keeps its height from the placeholder to the summary, and the tab bar under it
does not move: `tests/test_github_pull_header_chrome.py`’s `summary-wait` part holds
that, and `tests/dom/github-pull-page-mount-behavior.js` which of the two the row holds
in each state; the block’s measured size is in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#diff-summary).
Its header is at `--body-font-size`, the size of the lines above it on a page
([Page Headers](../../design-system.md#page-headers)), and in a patch’s toolbar too, and
its tree’s rows at the navigation rows’ size.
It is one row-like disclosure toggle that ends with the registry’s chevron, in the
tree’s icon slot, `--tree-icon-slot`, after its words: “35 files changed · 2 A, 3 D, 30
M · +1,234 −3,423 ›”, “1 file changed · 1 R · +5 −2 ›” for one renamed file.
**Wherever a diff summary expands, its chevron comes after the summary**: on this header
and on a Pulls row, whose toggle is its lines and the chevron after them
([The Pulls Tab](arch-plugin-github-interface.md#the-pulls-tab)), so the counts are read
first and the mark that opens them follows.
A folder’s toggle and a stack’s lead with their chevrons, as a tree’s rows do
([One Chevron, One Row Contract](../../design-system.md#one-chevron-one-row-contract)).
`tests/dom/diff-view-behavior.js` holds the header’s chevron last, and
`tests/test_reserved_chrome.py` the Pulls row’s. It is its file count, “35 files
changed”, and a muted dot, then the [brief change line](#brief-change-line), the one
component for the statuses and the line totals, “2 A, 3 D, 30 M · +1,234 −3,423”; in a
page’s header, on a commit’s page and a pull request’s, it is the brief change line
alone, “2 A, 3 D, 30 M · +1,234 −3,423 ›”, and the file count is on the
[size line](#change-size-line) above it, whose accessible name and tooltip leave the
count out too (`countsFiles` in `diff-view.js`); each dot is one item with the group
before it, so a header that wraps breaks after a dot and no line starts with one, and
one gap spaces it on both sides, on a toggle and on a line alike.
The statuses are only those some file has, in one order (added, deleted, modified,
renamed, then copied, type changed, unmerged, and any other), each a status count, its
count and the letter its rows carry, with a muted comma between each two; numbers use
the shell’s number format; the file count and the status counts are painted by the
[count summary](../../design-system.md#count-summaries-bold-their-numbers)’s rule; the
totals are the [inline change stats](#inline-change-stats); and “(estimated)” follows
totals that are not exact, muted with its parentheses, a qualifier of the totals.
Its accessible name says the same in words, each status by its name: “35 files changed:
2 added, 3 deleted, 30 modified; 1,234 lines added, 3,423 deleted”.
A list cut short at its bound, on a page that knows the whole change set’s totals, as a
commit’s page does from the commit’s own stats (`summaryTotals`), has a header of those
totals with no breakdown, which would count only the files listed, and says how many
files are listed, muted as “(estimated)” is: “5,000 files changed · +15,000 −3,000
(2,000 listed)”; the tree holds the files listed.
A list that is whole says its own totals, whatever the page gives.
A host that cuts the breakdown short to keep the header on one line, as a pull request’s
header does, gives the header its whole words as a tooltip while it is cut, and none
while it is whole
([Tooltips Add Information](../../design-system.md#tooltips-add-information)). A change
set of no files has nothing to open, so its header is a line, “0 files changed · 0
lines”, which has no name, so each hidden dot says a comma in its place.
Where the shared tree did not load, the header is a line without its statuses, which
only the tree’s model names, “N files changed · +A −D” in the shell’s number format,
with no toggle, its dot saying a comma as the line of no files does; and a header whose
tree did not load when pressed is marked `aria-disabled`, with a tooltip saying a press
tries again, until a press loads it.

Opened, it shows the change set’s files as a tree by folder, the
[Pulls tab’s tree](arch-plugin-github-interface.md#the-pulls-tab) adapted to the page
and drawn on the same model (`static/changed-files-tree.js`): the nav panel’s row
height, indent, chevrons, change letters, and inline change stats at the row’s end, a
chain of single folders as one row, and every folder with the line counts of the files
under it rolled up, open or closed, as a Files folder keeps its size whichever way it is
turned. Both trees draw one row, the shell’s `.changed-file-row` class set in
`static/styles.css` beside the Files tree’s rows: the 12 px content inset past the 2 px
bar, the square hover, and the focus ring 2 px inside the row; each plugin sets only its
depth’s indent, `--changed-file-indent`. The header hovers and rings in its rows’ style:
the same ground, square, and the same ring 2 px inside its own box.
`tests/test_changed_file_rows_chrome.py` mounts both trees on one list in Chrome and
holds them to one row.
A folder says in its accessible name what its sums leave out (“2 files without line
counts”, or each side’s when they differ), and its tooltip says that alone, since its
name is on the row
([Tooltips Add Information](../../design-system.md#tooltips-add-information)). A path a
patch lists more than once, as a file that became a symlink, is one row with both
changes’ counts, and goes to the first of its sections.
The header is the tree’s root, so the tree’s first level starts one indentation step,
`--tree-indent`, in from it, its chevron from the header’s words, and each level one
step more, as a folder’s rows start one step in from the folder in the Files tree and
the Pulls tab’s, wherever the summary is: in a diff’s toolbar, under a commit’s
identity, and in a pull request’s header.
The rows give back where the header starts, `--diff-summary-header-inset`, the toolbar’s
padding in a diff and nothing at a page’s top; the header, the shell’s summary toggle
(`.summary-toggle`), pulls left by `--summary-toggle-pull` and pads back in, so its
words start where it is placed and its hover ground reaches a little past them.
Opened, the tree sits under its header, below the toolbar in a diff, as tall as its
rows, in the page’s flow, with no scroll bar of its own: the page scrolls past it.
It has no bound on its length beyond the comparison’s (`MAX_MANIFEST_FILES`), and the
document holds only the rows in the window’s view of it and `SUMMARY_ROWS_OVERSCAN` more
each way, as the Pulls tab’s tree does, so a tree at that bound shows its rows soon
after a press and scrolls with the page frame by frame; the measurement is beside the
constant in `diff-summary.js`. Nothing of it is mounted until the header first opens it.
The keys are a tree’s: the arrows move one tab stop, Right and Left open, close, and
step into or out of a folder, and Home and End go to the ends.
Only Enter, Space, or a press on a file jumps the diff to that file, because the tree
sits above the files and a jump on every step would scroll it away.
On a pull request’s page the jump goes through the file’s address,
`/pull/<n>/files/<path>`, the route a press on it in the Pulls tab takes, from any tab,
so the address names it and Back returns; a path the address cannot spell, such as one
with a backslash, opens Changes at the page’s own address and the diff goes to it once
it mounts; a patch file has no address for a place in its diff, so there the diff moves
in place and the address stays the file’s.

A path is its author’s text: a row shows it by the server’s display rule, with a
control, format, or invisible character, such as a right-to-left override or a
zero-width space, as U+FFFD, as the Pulls tab shows the same path, and the file bar the
row goes to shows it the same way ([Diff File Bar](#diff-file-bar)).
`tests/dom/diff-summary-session.js` holds the words, the rows, and the keys, and the
paint’s measurement is in the [Parity Registry](arch-parity-registry.md)
(`diff.summary-paint`).

A pull request’s page reads its comparison once for the page’s session, until a reload,
not once a visit: what it reads is kept for the document (`createComparisonKeep` in
`builtin_plugins/github/comparison-prefetch.js`), keyed by the comparison’s route, which
names both commits, so a pull request opened again draws its Diff summary in the paint
that shows its record, with no request, no wait for the browser to be idle, and no
placeholder, and its Changes mounts from the same answer.
That holds whichever tab read it first: a page opened on Changes reads through the keep
too, and draws the summary from what its diff read.
The summary is drawn once for each comparison and kept across the page’s tabs.
A page opened out of sight reads a comparison the document does not hold once it is
shown. A record whose head or base moved names another route, which is read anew.
The keep is bounded (`KEPT_COMPARISON_CHARS`): a comparison it no longer holds, or one
too large to keep, is read once the browser is idle, from the browser’s cache.
The first screen’s rendered Markdown is the page’s own to ask for, apart from the
comparison, so a page that goes stops it.
The Pulls tab reads ahead the comparisons of the pull requests a reader is likely to
open next ([The Pulls Tab](arch-plugin-github-interface.md#the-pulls-tab)), so a first
visit to one of them draws it at once too.
A read that waits for the browser to be idle arrives late, because a page is not idle
while it draws its record, and in the app’s WebKit, which has no `requestIdleCallback`,
the wait is the quiet after a press ([Idle Work](arch-browser-shell.md#idle-work)). The
timings that set this are beside `createComparisonKeep` and in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#diff-summary).
`tests/dom/github-pull-prefetch-session.js` holds that a second visit sends no request,
and the `summary-wait` part of `tests/test_github_pull_header_chrome.py` that a
revisit’s summary is in the frame that paints its record.

### Diff File Bar

The bar shows its path, and a rename’s two, by the server’s display rule, as the
[Diff summary](#diff-summary) does, and its stats in the shell’s number format; its copy
control copies the path as it is.

The diff view’s per-file bar is **a row, not a heading disclosure**: it leads with the
same registry chevron the tree uses (`.toggle-chevron`, rotated by the shared
`expanded`/`collapsed` classes), sits at the shared `--ui-row-height`, and hovers with
`--hover-bg`.

The bar reads in one order, left-aligned.
It leads with the group that names the file: chevron, kind letter, filename in the
shell’s file-path typography, then the `[data-mb-copy]` copy control right after the
name, the file-header copy affordance, present wherever a filename is, then the stat
pair and any note.
The stat pair and notes are not in the disclosure trigger but describe
it (`aria-describedby`), so the copy control can sit between them and the name.
The View file or View on branch control follows that group, and the bar ends with a
file’s **Rendered** | **Source** chooser when the file supports both formats.
A Markdown file can also expand or collapse its unchanged sections in Diff.
The [toolbar](#diff-toolbar) chooses the presentation for the whole comparison.

An added file has a green leading rail along its whole card, including the bar.
`renderFileSection` puts the manifest’s authoritative file status on the card; the rail
therefore survives Source, Rendered, collapsed, pending, empty, and refused bodies.
A modified file containing only added lines does not receive this rail.
The existing A status remains the non-color cue.
The diff plugin paints the rail with its shared change-gutter tokens at the existing
gutter, without moving content or doubling the body’s own added gutter.

The bar reveals the copy control while the pointer is on it or the keyboard’s focus is
in it; unseen, the control keeps its place, so nothing moves when it shows.
Unlike the file header’s, whose copy control ends its row, this one sits mid-row, so at
rest its place is a gap between the name and the stats.
View file stands further off the stats than that (`--diff-file-actions-gap` in the diff
plugin’s `styles.css`), so the stats read with the name rather than with the action.

Where the bar’s parts do not fit one line, it wraps them in order, and the name’s group
keeps the first line, so no control is cut off.
A bar with a chooser wraps before its name is cut at all: View file and then the chooser
take the next line, the chooser still at the bar’s end.
Any other bar cuts a long path short on one line with its copy control, stats, and View
file still after it, the space before View file giving way before the name does, and
moves View file to the next line only where the name’s group would keep less than
`--diff-file-lead-basis`. The name’s group never breaks, and that basis was set from the
stats alone, so a group that also holds a mode-change note is wider than it: in a narrow
pane View file stays on the line and squeezes the group, its change letter under the
copy control and, with wide stats, its note under View file.

The whole bar is one activation surface, the folder-row rule applied to a section
header: clicking anywhere toggles, with only the copy control, the View file or View on
branch control, and the chooser of views opting out.

**Every card that shows a file’s changes folds by one builder.** `fileDisclosure` in
`builtin_plugins/diff/diff-view.js` makes the bar and the button that leads it, with the
chevron, and keeps the card’s state: open at first, folded to a body of no height that
stays in the document, so nothing it drew is disposed and the bar stays where it was.
Changes’ file cards are built from it (`renderFileSection`), and so is every card a
[guided review](arch-plugin-github-interface.md#guided-review) step draws for a file, an
excerpt’s or one that holds a sentence in a diff’s place, which takes it from the
guide’s drawer (`disclose` on `guidePatchDrawer`) and names the file in its trigger.
Its Open full diff is a control that views the file (`.diff-file-view`), so a press on
it is the link’s. A file’s state in Changes lasts while its diff is mounted.
A guide draws a step anew each time it shows, so it remembers which of its cards the
reader folded and draws those folded again (`folds` in
`builtin_plugins/github/guide-reads.js`): for the document, as it keeps the step
answers, so a fold lasts across Next and Back, a return to the tab, and a poll, and
until the guide is read at a new head, whose files may differ.
A file a step cites whole is the diff view’s own card and is not remembered.
A new place that shows a file’s diff in a card takes the same builder, never a bar of
its own.
`tests/dom/diff-view-behavior.js` holds that the bar the builder hands a page is
the one Changes draws and what a press does, and
`tests/dom/github-guided-review-fold-chrome.mjs` measures a step’s card against the same
server’s Changes, open and folded: where the chevron sits, how it turns, how the bar is
painted, and that a real press folds the card and opens it.
On a pull request’s Docs and Changes, a changed Markdown file’s bar carries that
chooser, a joined chip group, and before it a small spinner that keeps its place in the
bar and appears only after the loading-state delay while the rendered view is on its
way.
Until that view comes the file’s body shows nothing, and neither does anything after
the file in the diff: the body takes a height only its answer knows, so a file shown
below it would move when the answer came, under a press already aimed.
A page shows its first screen once those files are drawn, or at its bound with the ones
still waiting drawn so.
The wait has a ceiling, `RENDERED_WAIT_MS` in `diff/diff-markdown.js`, counted from the
diff’s mount: a file still waiting then shows Source and keeps it, with Rendered to
choose, so a slow or busy server never keeps files that are ready out of sight for long,
and nothing replaces Source by itself afterwards.
A document drawn alone, as a guided review step draws one, has nothing after it to hide,
so its ceiling is its page’s own hold.
A file that falls back permanently to Source keeps the format chooser, with Rendered
unavailable and a tooltip giving the reason.

Rendered Markdown comparisons preserve Mermaid fences as inert diagram inputs.
Changed diagrams stay whole, so inline diff marks never enter the diagram parser;
ordinary code fences retain their existing redlines.
The diff plugin loads the Markdown plugin’s shared diagram host only for mounted diagram
blocks, always with `isolated: true`. The existing chunk and fold owner controls their
lifetime: hidden old sides, Source, collapsed files and folds, replaced content, and
disposal release diagram mounts.
An asynchronous module load cannot mount a diagram after its owner releases it.
The browserless rendered Markdown session pins these transitions; the Markdown diagram
Chrome harness checks actual image geometry and isolation under both page trust modes.

Where the main UI can show the file the change makes, the name’s group is followed by
one quiet text action that opens it there, with the tree, the tabs, and the ref selector
around it: **View file** on a commit’s diff, at the commit, and **View on branch** on a
pull request’s Changes and Docs, at the pull request’s head, on a mirror or beside a
checkout whose `HEAD` is the head.
Its label is a constant, since a branch name is the author’s, long, and on every bar;
its tooltip says the commit and whether the pin switches.
It stays visible rather than revealing on hover, because it is how a reader leaves the
diff for the file. It is a [text action](../../design-system.md#control-families), so it
is a link or a button by whether it first switches the served pin, and looks the same
either way. A bar with nowhere to go has none, never a disabled one: a deleted file, a
symbolic link or submodule, a patch file, a pull request diff of another commit than its
head, and a checkout elsewhere.
The old side has none, since a parent or a merge base is no branch.
A collapsed section keeps the section’s own border as its single line.

### Diff Change Surfaces

A changed diff line has three visual layers with separate jobs:

1. The whole-line fill establishes the added or deleted region.
   A wholly added or deleted line uses the stronger semantic fill.
   When refinement finds meaningful unchanged text, the row uses a pale fill so the
   unchanged portion recedes.
2. A stronger intraline fill restores emphasis to the exact text that changed within a
   refined row.
3. A solid status-colored inset at the leading edge of the line-number gutter marks
   every added or deleted line, including whole-line and unrefined changes.

The backgrounds form three perceived depths.
An unrefined whole-line change uses the medium mix (`--diff-add-row-bg` and
`--diff-del-row-bg` in the diff plugin’s `styles.css`). A refined pair uses only the
lightest mix (`--diff-add-refined-row-bg`) for unchanged text and the intraline overlay
(`--diff-add-inner-bg`) for the changed ranges, which composite to the darkest depth; it
does not also show the medium depth.
The changed range uses the standard text foreground because several syntax accents do
not retain 4.5:1 contrast over the darkest light-theme surface.

Depth selection applies to one contiguous changed run.
A run with no refined pair keeps the medium treatment for its wholly added or deleted
rows.
Once any old/new pair has meaningful unchanged text, every row in that run uses the
lightest background.
Exact changed ranges use the darkest fill, and a wholly added, deleted, or unpaired
neighboring row treats its complete text as the changed range.
This keeps a mixed rewritten paragraph coherent without making an independent new or
removed paragraph look intraline-refined.

All three layers derive from `--status-success` or `--status-error`. The diff plugin may
define compositional custom properties for opacity, but it must not introduce local
green or red literals.
The gutter is an inset decoration on the first line-number cell, not a grid column or
added element, so context and changed rows retain identical line number and text
alignment. Unified and split layouts consume the same `.diff-line-add`/`.diff-line-del`
and `.diff-intraline-change` vocabulary.
**Excerpt** and **Full** keep those marks on added lines in the new version.
In Excerpt a deletion marker stands where lines were removed.

The line marker and line numbers continue to state change direction without color.
The gutter is a persistent structural cue, not the only cue.
Syntax foregrounds retain at least 4.5:1 contrast over line surfaces in both themes, and
intraline ranges use the standard text foreground to meet the same floor over their
stronger overlay.

### Diff Toolbar

The diff’s toolbar ends with `[Diff | Excerpt | Full] [Split | Unified]`, in one group
at its right. Docs fixes the source layout to Unified and shows only the presentation
chooser. A standalone patch omits Full because it has only the hunks.
Where the diff has a [File type](#diff-file-type-control) control, it leads them.
On a commit’s page and a pull request’s Changes and Docs the toolbar holds nothing else,
since the page draws the [Diff summary](#diff-summary) at its top; a patch’s toolbar
leads with the summary.
The toolbar wraps: where the choosers do not fit beside what leads them, their group
takes the next line together, still at the right, and a File type control too wide for
its line wraps its own parts, so nothing runs past the toolbar or scrolls sideways
(`.diff-toolbar` in `builtin_plugins/diff/styles.css`, measured in Chrome from 1,063 to
320 px by `tests/test_diff_current_chrome.py`).

Each chooser chooses one thing, and its scope is what it chooses:

| Chooser | Chooses | Where, and for what | Remembered as | Key |
| --- | --- | --- | --- | --- |
| **Diff** \| **Excerpt** \| **Full** | Both sides, the new side near changes, or the entire new side | The comparison or guide reference block | `diff.show`, or `github.docs.show` on Docs. Guide choices stay with the block. | `N` switches between Diff and Excerpt on a comparison |
| **Split** \| **Unified** | Source layout in Diff | The comparison | Settings saves the default as `diff.layout`. The toolbar overrides it for the comparison. | `L` |
| **Rendered** \| **Source** | How one file is drawn | A rendered-format file’s bar, for that file | Not remembered | None |

Changes, commits, and patches open on Diff.
Docs prefers Full and opens a large document as an excerpt, with a notice on that file.
Full source is checked against the comparison and bounded per file.
An unavailable full file falls back to its excerpt with a notice.
A guide keeps each citation’s default until the reader chooses a presentation for the
block. An old-side citation keeps its cited lines visible.
Eligible files open Rendered, and changing the presentation preserves the file’s format
choice.
Choosing redraws every file, and the reader’s place stays on the screen: the line
or rendered block at the pane’s top keeps where it is, or, where the choice leaves that
row out, the next row it draws (`anchorRow` in `diff-view.js`). A file with no such row
keeps its own top.

### Diff Layout Control

The joined layout control always orders **Split** on the left and **Unified** on the
right. Settings supplies the default for new comparisons, Split when unset.
Switching the toolbar layout reprojects the shared semantic model from cached rows.
A diff too narrow for Split draws Unified, and the control shows what is drawn, with a
tip on **Split** saying why; the stored choice is not touched, so Split returns when
there is room, and choosing **Split** there draws it with a sideways scroll.
Docs and Guided Review draw source comparisons in Unified.
In Excerpt and Full, the layout control keeps its place and marks its chips
`aria-disabled`. Their tooltip and accessible name say “Switch to Diff to change the
layout.” Returning to Diff restores the toolbar’s layout.

The diff’s toolbar, which holds the control, draws no rule under itself.
The first file card’s own border, at the cards’ 12 px gap below the toolbar’s padding,
is the line between the toolbar and the files.
On a commit’s page and a pull request’s Changes and Docs, where the toolbar holds the
diff’s choosers alone, a rule there would draw a second line 12 px above the card’s. In
a patch’s toolbar the [Diff summary](#diff-summary)’s header is its tree’s root, and the
tree opens under it with no line between them, as it does at a page’s top.
The toolbar is not sticky, so nothing scrolls under it that a rule would separate.
`tests/dom/diff-summary-chrome.mjs` reads in Chrome that a patch’s toolbar and a
commit’s draw no rule and that the first card starts 12 px below them.

### Diff File Type Control

A diff of more than one file leads its layout control with the Files tab’s **File type**
menu: the same [menu](../../design-system.md#overlays-menus-and-dialogs) built by the
same code (`filterControls.typeMenu`), with **Any type** first, then the Groups and each
display group’s families, then the extensions most numerous first, each with how many of
the comparison’s changed files it holds.
Choosing types narrows the diff to their files and adds a muted note, “12 of 35 files”,
and **Clear** after the menu; the [Diff summary](#diff-summary) still describes the
whole change set. A choice shows in the menu at once, with the control `aria-busy` until
its files arrive, so there is no spinner; a choice that keeps no file says so in muted
text where the files would be, and one whose files do not load says so in an error
[notice](../../design-system.md#notices) at the toolbar’s height, an alert.
`Y` opens the menu (`diff.type-filter`). `builtin_plugins/diff/diff-type-filter.js`
holds the behavior, and `tests/dom/diff-type-filter-session.js` its session.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
