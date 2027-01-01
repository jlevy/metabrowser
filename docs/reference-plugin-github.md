# GitHub Plugin Reference

The built-in GitHub plugin provides pull requests, stacks, and their comparison data.
Follow the [UI Walkthrough](guide-ui-walkthrough.md) for a first review, or use
[Pull Request Workflows](agent-pull-request-workflows.md) from the CLI.

Cloning needs Git, and reading pull requests from GitHub needs GitHub CLI (`gh`), signed
in; [installation](guide-installation.md#git-and-github-setup) says how to set them up.
Cached pull requests stay readable without `gh`.

## Pull Request Data

The pull request record provides the title, author, state, base and head, and other
GitHub metadata. **Conversation** arranges the description, reviews, comments, and
commits in a timeline.
**Changes** reads the comparison between the pull request’s merge base and head.
**Docs** gives document changes a reading view, and **Checks** shows GitHub’s reported
check results. A [guided review](spec-guided-pull-requests.md) adds an author-selected
reading order over the comparison.

Opening a pull request URL serves the repository from a mirror pinned to the pull
request’s head. Opening the PR alongside a checkout keeps the Files and Commits tabs on
the local source. The pull request’s Changes still come from its comparison.
This lets a reader inspect a proposed revision without checking it out.

The header and the Pulls list can report different aspects of freshness.
A cached record can still be read while Metabrowser checks whether GitHub has a newer
head. Merge readiness has its own inputs, including checks, conflicts, and reviews.
See [Staying Current](#staying-current) for how the page reports updates and
[Offline and Cached Reading](#offline-and-cached-reading) for what remains available
from disk.

## Stack Comparisons

Metabrowser groups native GitHub stacks when stack metadata is available.
**Stack Overview** presents one comparison so a reader can inspect the change across
layers. The old side is the bottom member’s merge base.
The new side is the top member’s head.
Metabrowser keeps a path from that diff when an included member’s own comparison names
it, on either side of a rename.
This filters out unrelated changes that entered through a base update.
Each file can also show which included layers changed it.

A lower pull request can advance while the branches above it still contain an earlier
revision. Stack Overview identifies those pull requests and links to their individual
changes. The overview may omit files from an earlier revision when only an affected pull
request changed them.

Metabrowser checks whether the top contains each member’s current head, or its merge
commit after merging.
A member outside the top’s history contributes no paths to the filter.
If the bottom merge base is outside the top’s history, the combined comparison is
unavailable.

Updating the dependent branches brings the overview up to date.
Merge the updated lower branch into each dependent branch in order, or rebase the stack
with the team’s usual workflow.
The overview reflects the new comparison after Metabrowser reads the updated branches.

The line totals on a stack’s heading in the Pulls tab come from its member lists.
Stack Overview’s files come from the combined comparison.
A path changed by several members can contribute to several layers’ line totals and
still appear once in the combined comparison.

## Open a Repository or a Pull Request

```shell
metab serve https://github.com/owner/repo           # a repository
metab serve https://github.com/owner/repo/pull/123  # one pull request
metab serve ~/src/repo                              # a checkout, a linked worktree, or a folder in one
```

- **A repository or pull-request URL** clones the repository into your cache once and
  serves it pinned to one commit: a pull-request URL pins the pull request’s head.
  Later runs reuse the clone.
- **A local path** serves that folder as it is on disk, local changes included.
  It shows **Pulls** when its checkout’s `origin` is on github.com and its `HEAD` can be
  read. On a fork, the list belongs to `origin`, usually the fork, and the tab names the
  repository.

`metab` prints the address it serves and opens your browser there.
Ctrl-C in that terminal stops it.
In the macOS preview, choose **File > Open URL…** and paste the same pull-request URL.
To hand the page to someone from a terminal or coding agent, see
[From a Terminal or an Agent](#from-a-terminal-or-an-agent).

A first clone reports its progress on stderr:

```text
cloning https://github.com/pallets/click into ~/.cache/metabrowser
cloned https://github.com/pallets/click in 4.9 s (5.3 MiB); starting the server
Serving https://github.com/pallets/click at http://127.0.0.1:8411/pull/3866
```

A GitHub URL ending in `/pull/123/changes` (or the older `/pull/123/files`) or
`/pull/123/checks` opens that tab, and one ending in `/pull/123/commits` opens the
conversation, where the commits appear.
A Changes tab link to one file, ending in `#diff-` and a long hash, opens that file, or
the Changes tab when the pull request’s changed files are not cached yet
([pull requests](reference-cli.md#pull-requests) has the details).
If you already have the repository checked out, `--checkout` lets the clone borrow its
objects instead of copying them; see
[beside a checkout](reference-cli.md#beside-a-checkout).

## The Pulls Tab

Choose **Pulls** beside Files and Commits, or press `P`. The list starts on **Open**;
**Closed** includes merged pull requests, and **All** shows both.
The first time (and after Home `0`), the main pane opens the `/pulls` overview page,
matching how **Issues** (`I`) opens `/issues` and **Files** (`F`) opens `/view/`.
Switching away to another tab and back restores the pull request, stack, or filtered
list you last had open; clicking the already-active **Pulls** tab (or using the `↑` /
`U` eyebrow breadcrumb on any pull request or stack page) returns directly to `/pulls`,
and clicking it again on a filtered list resets to the default open list.
Each filter shows its total when the catalog knows it.
When you open a pull request the list does not show, by a link, Quick Search, Back, or a
stack key, the list moves to **All**, or to the pull request’s own filter when it is too
far down All, and selects it there.
A filter you choose stays as you chose it.

Rows are newest first, each with its open, draft, merged, or closed state.
Metabrowser fetches the repository’s list of pull requests in the background and shows
each page as it arrives; scroll toward the end to load more, and a spinner below the
last row says how many have been fetched so far.

Each row reads as one run: the title, the number, and the author, such as **Fix the
reader · #455 · jlevy**, wrapping as far as it needs, each line starting under the
title. The lines the pull request adds and deletes are on the line below, with a chevron
after them, such as **+1,234 −567 ›**, so walking the list shows the size of each
change, and the age, such as **3d**, is at that line’s right end, where every row’s age
lines up. At the Pulls tab’s default width most rows take four lines, and a short title
three; a wider tab fits more rows in three.
Between the lines and the age, an open pull request shows whether it can merge, as its
page does: the verdict’s icon, such as a green check for **Ready to merge**, a yellow
clock for **Checks pending**, or a red warning for **Merge conflicts**, in a column of
its own, so the icons down the list read as a checks column.
In a wider tab the verdict’s words follow the icon, such as **✓ Ready to merge**; a
screen reader hears them after the row’s state in either width.
A closed or merged pull request shows none, and neither does one Metabrowser has not yet
asked GitHub about, or one pushed, or marked a draft or ready, since: GitHub is asked
about every open pull request while the Pulls tab is visible, behind you, and the icon
fills in when it answers.
A pull request whose page you have open shows what its page shows, the row following the
page’s own read.
The lines may give way to an ellipsis in the narrowest tab; the icon and
the age stay. The lines sum the same list of changed files the row’s tree shows, as a
stack’s heading sums its pull requests’, and ask GitHub for nothing: the lists come from
what the Pulls tab already reads behind you for the rows in view and from trees you
open, and a gray placeholder holds their place until one arrives.

Click a row anywhere to open its pull request; its files stay as they were.
The lines and the chevron after them show and hide the files, which start collapsed:
click either to show or hide them under the row.
No row expands on its own.
Click a file to open **Changes** at that file.
Move between pull requests with `J` and `K` or the arrow keys; each pull request is one
row. Enter opens the focused pull request, and Space shows or hides its files.
Right shows them, or moves into them once shown, and Left hides them.
The file list says **Listing changed files…** until GitHub answers.
Once the files show, later pages and updated file lists apply automatically in place
while keeping your scroll position steady.

To start over, click the folder’s name at the top of the navigation pane, or press `0`.
That is Home: the folder as a fresh load shows it, with every tab at its first, so
**Pulls** opens its list and a pull request you open from it opens on **Conversation**,
whichever tab you last read.

### Stacks

With the optional [gh-stack extension](guide-installation.md#git-and-github-setup), the
Pulls tab groups the pull requests of each native GitHub stack under a **Stack #N** row,
open by default, top of the stack first; pull requests in no stack follow, and a stack’s
row opens and closes like a folder.
The row shows how many pull requests the stack has and how long ago one of them last
changed, such as **Stack #286 · 4 pulls** and **2h**. Under it, beside the stack’s pull
requests, **Stack Overview** shows the lines changed across the member pull requests.
The line and its chevron list the files in the stack comparison.
The rest of the row opens the stack’s page.
A member’s row shows its place after its title and before its number, such as **Fix the
reader · 1/6 · #455 · jlevy**, and its readiness as any row does; a pull request in no
stack shows no place.
A pull request in two stacks sits under the first, and its place names the other stack
by its number, such as **3/4 · ⧉300 2/2**.

On the page, a stack button at the end of the line of state and dates shows the same
position, and a pull request in two stacks has a button for each, which names its stack,
such as **⧉300 2/2**. The button opens a menu of the stack’s members, from top to base,
each on one line: its state and its title, then its position, its number, and its author
at the line’s end, such as **Fix the reader 1/6 · #455 · jlevy**, the order a row in the
Pulls tab has, and last the icon of whether it can merge, the one a Pulls row shows, for
each open member. On macOS, Control-N goes to the next member toward the top and
Control-P to the previous one toward the base; on Windows and Linux, where those keys
are the browser’s, use the menu.
Without the extension, or when GitHub cannot answer, pull requests read as usual and the
list stays flat, unless stacks are cached.

**Stack Overview**, the first row in the menu and under each open stack in the Pulls
tab, opens the stack’s own page, laid out as a pull request’s page for the whole stack,
each line saying of all its pull requests what a pull request’s says of one: how many
are in each state, such as **2 Pulls Open**, and when one was last opened and last
updated; their authors and commits; the top member’s head branch → the stack’s base;
their labels; the commits, files, and size of the stack’s combined change; the pull
requests themselves under **N Pulls**, top first, each as the menu lists it, closed at
first as the Diff summary is; then the Diff summary of that change, and **Docs** and
**Changes** of it, with **Guided Review** first when the stack has a guide.
**View on GitHub** there opens the stack on github.com.
See [Stack Comparisons](#stack-comparisons) for the pins, path filter, and what happens
when a lower pull request advances.

While that page is open, the stack’s **Stack Overview** row in the Pulls tab is marked
as the current row, as a pull request’s row is on its page; J and K stop on it and open
the page, as they open a pull request’s. Metabrowser reads stacks and never changes
them.

## The Pull Request Page

The header shows the title, number, author, labels, head and base branches, and the pull
request’s state and dates.
The branches read head → base.
A stack button beside the dates opens the stack’s members, and hovering over a label
shows its description.
An open pull request also has a merge status next to its state, such as **Merge
conflicts**, **Checks pending**, or **Ready to merge**. A draft with passing
requirements shows **No other blockers**. It still needs to be marked ready for review
on GitHub before it can merge.
The verdict is green when nothing stands in the way, yellow while the pull request waits
on a check, a reviewer, the merge queue, or GitHub itself, and red when its author must
change something. In a narrow pane it is its icon alone, in the same color.
Hover over the verdict to see what stands in the way, or click it to open **Checks**.
**Mergeability pending** means GitHub has returned a status for the current commit and
base but has yet to report whether they can merge.
**Checks pending** means GitHub reports that checks are expected or still running.
**Status unavailable** means Metabrowser has no observation for the current commit and
base. If an attempt failed, the chip explains how to retry.
A closed or merged PR shows its state alone.
Where the Pulls tab learned of a merge, a close, or a draft before the page’s own copy
did, the page shows the new state, and no verdict until it reads one for that state.
The author’s GitHub avatar is beside the name, and a neutral person icon holds its place
where GitHub gave none, as on a commit’s page; a Pulls row shows none.
**View on GitHub**, beside the number as it is beside a file’s, a folder’s, and a
commit’s title, opens the tab’s own page on github.com, and its menu copies that link or
opens it in the browser.
Its last row is the **Diff summary**, on every tab, collapsed: the files and lines
changed, such as “35 files changed · 2 A, 3 D, 30 M · +1,234 −3,423”, which opens into
the tree of changed files with rolled-up line counts, and a file there opens **Changes**
at that file.
While the comparison it counts is on its way, as when Conversation prepares
it in the background, the row holds a gray pulsing block after a moment; that block is
the only sign of the background work.
A cached page shows at once and refreshes in the background; the
[design system](design-system.md#the-pull-request-page) describes how it draws.

### Tabs

The page has up to five tabs:

- **Guided Review** (`R`), the first tab when the description includes a guide: the
  description as the guide’s overview, then ordered review steps with commentary above
  selected diff excerpts.
  The tab appears when the description has a line that opens a `guided-review` fence;
  the server’s reading of the block decides what the tab then shows.
  A pull request with a guide opens on it at `/pull/<n>`, and Conversation moves to
  `/pull/<n>/conversation`; without one, `/pull/<n>` is Conversation.
- **Conversation** (`C`): the description, then comments, reviews, and commits in
  GitHub’s order, joined by a timeline line.
  Where the description has its guide, Conversation shows a card that opens Guided
  Review. Commits that arrive while you read are added after what is shown.
  A short commit ID opens that commit on GitHub.
  **Review comments** lists the inline review comments with their files and diff hunks.
- **Docs** (`D`): the changed documents alone (the File type menu’s Documentation group:
  Markdown, plain text, reStructuredText, and the rest).
  Docs opens the new version in **Full**, rendered where available.
  A large document opens as an excerpt with a notice and a way to read the full file.
  Docs draws source diffs in Unified.
  The tab shows only when the pull request changes a document: it appears at once and
  goes when the comparison’s File type counts say no document changed.
  An address on Docs still opens it, and says so, with a link to Changes.
- **Changes** (`G`): the diff from the merge base to the head, **Split** or **Unified**
  (`L` switches). Markdown files open as rendered changes, as the next section describes.
  It opens on **Diff**. The [comparison toolbar](#comparison-view) also offers
  **Excerpt** and **Full**. The changed-file list on the Pulls tab moves through this
  diff, and the selected file follows the diff as you scroll.
  The **File type** menu ahead of the comparison and layout choosers (`Y`) shows only
  the changed files of the types you choose, as a commit’s does
  ([A Commit’s Page](reference-git-history.md#a-commits-page)); the page keeps the
  choice while you visit the other tabs, and a file you jump to that it hides shows
  every type again.
- **Checks** (`E`): **Merge status** first, the verdict and what heads it, then a row
  for each thing GitHub weighs, merge conflicts, checks, reviews, being up to date with
  the base branch, the base branch’s rules, and the merge queue, each as met, waiting,
  unmet, or unknown, with a link to where you can act on it: GitHub’s conflict page, the
  first failing or running check below, **Conversation** when a review there asked for
  changes, or the pull request on GitHub; and a row saying so while auto-merge is on.
  Then the check runs and commit statuses, with links to their details, failing first
  and then pending, each marked as GitHub’s CLI marks it, under GitHub’s summary of
  them, and **Required** beside each one a rule on the base branch requires.
  Until the page has read the list itself, as after the Pulls tab counted a pull
  request’s checks, it shows the summary and says it is reading the list.

### Links in a Pull Request’s Text

A link in the description, a comment, a review, or a Guided Review note goes where
GitHub sends it, except where Metabrowser can show the same thing itself: a link to this
repository’s pull request, its Changes or Checks, a commit, or the list of pull requests
opens that page here, and so does one to a file on the branch or commit being browsed,
as in a Markdown file ([links](reference-files.md#markdown)). A path such as
`docs/plan.md`, which GitHub resolves under the pull request’s own page where nothing
is, opens that file at the pull request’s head instead: in place when the head is what
Metabrowser serves, in Changes at that file when the pull request changes it, and on
GitHub otherwise. A stack’s notes do the same with the stack’s Changes.
A link to another branch, a tag, an issue, or a particular comment stays a GitHub link.
In Changes and Docs, a rendered document’s link to another file of the head, or to a
file or folder on the branch or commit being browsed, opens it here while the head is
served, as in a README. Otherwise, and once another tab serves something else, a
relative link opens the file at the head on GitHub and a GitHub link stays as written.

### Guided Review

A guided review stores an ordered walkthrough as a `guided-review` YAML fence inside the
pull request description, keeping commentary out of Git history and avoiding extra
commits or CI runs when refreshed.
Each step pairs Markdown notes with real diff excerpts, whole changed files, rendered
documents, other pull requests, or commits read from the local Git mirror, so stepping
through a guide works offline and stays fast even on large diffs past GitHub.com’s
display limits. Commit pins detect staleness after a push and mark only the steps whose
cited files changed.
[Guided Pull Requests](spec-guided-pull-requests.md) covers the format, storage, UI and
CLI inspection, and staleness tracking;
[Pull Request Workflows](agent-pull-request-workflows.md#write-a-guided-review) has the
authoring and refresh recipes.

#### A Stack’s Guide

A native stack can carry one `stack-review` YAML fence in a member’s description
(usually the top layer’s), read against the stack’s combined comparison from the bottom
layer’s merge base to the top layer’s head while linking directly to each layer.
When present, **Stack Overview** (`/stack/<s>`) opens directly on **Guided Review**. See
[A Stack’s Guide](spec-guided-pull-requests.md#a-stacks-guide) and
[Write a Stack Guide](agent-pull-request-workflows.md#write-a-stack-guide).

### Code Controls

| Opened with | Code controls |
| --- | --- |
| A repository or pull-request URL | **Browse code** opens the pinned code, first switching the pin to this pull request’s head when another commit is served. Code served on the pull request’s head follows it: when new commits are pushed, the page moves to the new head by itself, as a page on a branch does. |
| A checkout or a folder in one | Files and Commits keep showing your checkout, which may differ from the pull request, so there is no **Browse code**. When the checkout’s `HEAD` is the pull request’s head, the page says so and offers **Browse the checkout**. |

In **Changes** and **Docs**, a changed file offers **View on branch**, after its name
and line counts, which opens the file at the pull request’s head in the main view, with
the file tree, tabs, and ref selector around it, as **Browse code** opens the whole
tree. Where it opens follows the table above:

- Opened with a repository or pull-request URL, it first switches the pin to the head
  when another commit is served, as Browse code does.
  The pin is the server’s, so every tab moves with it, and a tab whose pin another tab
  switched turns its links into the switch back.
- Beside a checkout, or a folder in one, it opens your working-tree copy of the file,
  only while the checkout’s `HEAD` is the pull request’s head and only for a file inside
  the served folder. That copy includes any changes you have not committed.

A deleted file, a symbolic link, and a submodule have no View on branch, and no file
does while Changes shows an earlier head than the pull request’s, which no branch holds
any more. If the pull request moves on in the moment before the page has followed it,
View on branch and Browse code switch nothing and say that the head has moved.

### Lines Between Hunks

A code file’s diff in **Changes** and **Docs**, and on a commit’s page, shows each
change with a few unchanged lines around it.
Each hunk’s `@@` bar opens to the unchanged lines above it, back to the hunk before or
the file’s start, and the bar after the last hunk, **Rest of the file**, to the lines
after it. The bar says how many lines it holds, and opens a long run a part at a time,
the part nearest the hunk first, with a bar for the rest.
Opening a bar above the line you are reading leaves that line where it is on the screen.
The lines are read from the pull request’s or the commit’s files when you open the bar,
and stay open as you switch between **Split**, **Unified**, and **Excerpt**. Where they
cannot be read, as for a binary file or one Git converts for its diff, the file’s hunk
bars stay plain, and the file says so.
A guided review step draws a code file’s hunks with plain bars, as a patch file does.

### Comparison View

The comparison toolbar has three choices for the whole comparison.

- **Diff** shows additions and removals with surrounding context.
- **Excerpt** shows the new version around the changes.
  A source excerpt marks removals without showing the removed text.
- **Full** shows the complete new version at the reviewed revision.
  Files too large to show whole can fall back to their excerpt.
  A standalone patch offers Diff and Excerpt.

Use **Rendered** or **Source** in an individual file’s collapsible header.
It stays selected as you switch the comparison view.
Press `N` to switch between Diff and Excerpt.
Changes and commits open in Diff and remember their choice separately from Docs, which
opens in Full.

In Source, Diff can use Split or Unified.
**Default diff layout** in the Metabrowser menu sets the layout for new comparisons.
The visible layout chooser switches it for this comparison.
In Excerpt and Full it stays visible and unavailable, and returning to Diff restores
your choice.

### Rendered Markdown in Changes

**Diff**, where Changes opens a Markdown file, shows each changed block as removed and
added, with the changed words marked, and a few unchanged blocks on each side of it.
A longer run of unchanged blocks between two changes folds behind the diff’s fold bar,
the bar a code file’s long run of changed lines folds behind, which opens the run in
place. A long run’s blocks are fetched when you open it, or follow a link to a heading
inside it. **Expand unchanged sections** opens the whole rendered comparison with
removals visible. **Full** shows the entire new document, and **Source** shows the text
in whichever comparison mode you selected.

A very long file, longer than any the Docs tab opens in Full, is drawn as you scroll
near it, so the page keeps its place in the scroll bar without drawing all of it at
once. In such a file, find in page finds text only in what is drawn, and Select All
selects only that; scroll to a part, or follow a link to it, to draw it.
Printing draws the whole file first.

The rendered views show what a change does to the document as it reads, so a change that
does not show in the document appears only in **Source**: a link or image destination or
title, an image’s alt text, an HTML comment, attribute syntax such as `{#name}`, a code
fence’s language, or only whitespace and line wrapping.
A block whose destination, title, alt text, comment, attribute, or fence language
changed is never folded away.

Raw HTML, such as `<br>`, `<details>`, or a centered `<p align="center">`, renders as
the Document view renders it, through the same sanitizer; an HTML edit it does not show,
such as a class, a style, a second copy of an attribute, or words in a checkbox’s
`checked`, is a change that only **Source** shows.
A `<details>` in a changed block shows open, so the words marked inside it show; the
Document view shows it closed.
A task list draws its boxes, each ticked as the document ticks it, so ticking or
unticking one is a change that the rendered views show; so does a checkbox written in
raw HTML, such as one in a table cell.

A footnote’s reference shows its number where it is written, numbered as the Document
view numbers it, and its note shows where its definition is written rather than at the
end; an inline note shows after the paragraph that holds it.

A file with bytes that are not UTF-8, a NUL, or lines that end at a carriage return
alone renders as the Document view renders it, a byte it cannot read as `�`. Files too
large for the rendered views open in **Source**.

Mermaid fences render as diagrams in Diff, Excerpt, and Full.
Diff shows each changed diagram whole on its own side; **Source** shows the exact
textual edits. Diagrams use the shared isolated renderer, including on a trusted local
page, and a diagram that cannot render keeps its source and error.

The rendered views show math as its source text and do not highlight code blocks.
So a footnote reference written inside math, which the Document view renders as math, is
a footnote in the rendered views, and the notes after it can number differently from the
Document view’s.

A Markdown file’s front matter shows as the Frontmatter disclosure the file’s Document
view shows above it.
It stays closed when the front matter did not change, and opens with each changed key’s
old value removed and new value added when it did.
Front matter that does not load, or is too large for the rendered view, shows no
disclosure, and its change appears only in **Source**; the rest of the file still
renders. So does a value whose type changed and whose text did not, such as `false` that
became `"False"`.

### Rendered YAML and JSON in Changes

A changed `.yaml`, `.yml`, or `.json` file opens in **Rendered** as the tree its file
view draws.
An added or removed key or item is marked in the change gutter, and a changed
value shows its old row removed and its new row added.
Every mapping and list that holds a change is open, as far as the first screen’s row
budget allows; an unchanged one is closed with the file view’s preview of it, and a
click opens it. A long mapping or list draws its entries a page at a time, and its last
row, `… N more`, draws the next page and counts the changes the rest holds.
A changed value wraps, so a long string shows where it changed.
An alias (`*name`) and a merge key (`<<`) read as the values they name.

The tree shows what the data says, so a change to a comment, quoting, indentation, or
the order of a mapping’s keys appears only in **Source**, and a file whose only change
is of that kind says so above its tree.
The tree reads YAML 1.2, where `no`, `off`, and `y` are strings, so a change between
`no` and `"no"`, which a YAML 1.1 reader takes as `false` and a string, shows only in
**Source** too. A value whose type changed and whose text did not, such as a date that
became the string that spells it, or the key `1` that became `"1"`, is drawn unchanged,
and the tree says above it that **Source** shows a change it draws as unchanged.
JSON with a key twice in one object shows the key once, with its last value, as the file
view’s tree does, and a change to a value the repeated key hides, or the same value
hidden in another object, is one **Source** shows.
An added or deleted file that hides a value says above its tree that **Source** shows
it.

These files open in **Source**:

- YAML or JSON that does not parse
- YAML with a key twice in one mapping
- files too large, or too deeply nested, for the rendered view

## Find a Pull Request with Quick Search

Press `#` to open Quick Search with the pull request prefix entered and see recent pull
requests in every state.
Digits after the prefix, such as `#30`, complete pull-request numbers with the exact
number first. Words after the prefix match titles.
Ordinary text matches files and pull-request titles together.
Each result shows its title, number, and state, and Enter opens its Conversation.

Search reads the cached catalog, so it works offline.
Number completion covers the whole catalog, and a title search reads only its newest
entries.

## Staying Current

The page says when GitHub CLI fetched what it shows, as in
`Fetched 3 min ago via GitHub CLI`, at the end of the author’s line.
The page has no Refresh of its own: **Refresh**, the circular arrow at the top of the
navigation pane just before the gear, refreshes everything the page shows, starting with
what is on screen: the pull request page, and the list while the Pulls tab is in front,
then the other tabs.
It is there on every tab, and is dimmed while what is on screen refreshes.
While the Pulls tab or a pull request’s page is visible, Metabrowser rescans the
repository’s list of pull requests, so new pull requests, state changes, and edits
arrive by themselves.
A record counts as current for 60 seconds after its fetch, the freshness window, and for
as long after that as the list says GitHub has not changed the pull request; the page
still reads `Fetched 3 h ago via GitHub CLI`, one time and never two, since a check that
found nothing changed makes what is shown no newer.
The list also asks GitHub whether each open pull request can merge, for the icon on its
row: one request reads a page of the newest open pull requests’ checks, reviews,
conflicts, and merge state together, when the list’s check finds a change, when a base
branch moves, and otherwise as often as the list’s full refresh while the tab is
visible, less often as your rate limit runs low.
An open pull request’s page reads its own status again too, once a window, with each
check listed for **Checks**.

A visible page refreshes a record that has gone stale, and the Pulls tab also fetches,
behind you, the pull requests you are likely to open next, within hourly limits and
while enough of your GitHub rate limit remains.
The page names a problem only when it cannot refresh: `Offline`, a rate limit with the
time of its next check, or the last failure with **Retry**, which asks again even while
the navigation pane is hidden.
The page tries a failure again once a window while it stays open, except one you must
fix, such as GitHub CLI missing or signed out, which waits for **Retry**. **Refresh**
asks for a new check of the page and the list.

The page follows the pull request.
When new commits are pushed, the conversation and checks update, and **Changes** and
**Docs** show the new head’s diff, with the line
`Changes now show this pull request’s newer commits.` above it.
You stay in the file you were reading, at the same place in it, when the new diff still
has that file. **Show the earlier changes** on that line goes back to the diff you were
reading, which then stays, also when you move between Changes and Docs, until you choose
**Show the newer changes** or leave both for another tab.
The line and your choice outlast a reload of the page.
While the new commits are still being fetched, both tabs say
`New commits were pushed; updating.` over the diff they have.

On a repository URL, code served on the pull request’s head follows it too, as a branch
does, and the page reloads on the new head.
A commit you opened by its ID stays put; when it was the head, the foot of the
navigation pane says the pull request is now at the newer commit, with **Switch**.
Beside a checkout, only Changes moves, since Files and Commits show your working tree.
The foot of the navigation pane says separately when the repository’s mirror was
fetched; **Refresh** fetches it again before it refreshes the rest.

### Several Pull Requests at Once

One server opens any pull request of its repository, from the Pulls tab or at
`/pull/<n>`, without changing the code it serves.
To browse the code of several heads at once, run a server for each; servers of one
repository share one clone, so only the first one clones.
Each takes the first free port from `--port` up and prints it on its `Serving` line;
`--no-open` keeps the browser closed.

## Offline and Cached Reading

Pull requests, lists, and comparisons you have fetched stay readable offline, as long as
the Git objects they need are in the cache, and a mirror that borrows from a checkout
also needs that checkout.
A failed refresh keeps what was shown and says why.
A pull request, list page, or comparison never fetched needs the network.

### Private Repositories

They work through your `gh` login, and nothing else is needed.
`gh` is Git’s credential helper for `https://github.com` and for no other host, and
Metabrowser never reads or stores a token.
The clone and the records stay in your cache, and `metab` refuses a cache directory
other users can read.

### Large Repositories

A repository URL clones the whole repository, a second copy of its objects, unless you
name a checkout for it to borrow from.
Clones and records live in the cache directory that
[storage locations](reference-cli.md#storage-locations) names, and `du -sh` on it
measures them. No command removes a clone: to reclaim the space, stop every server and
delete the cache directory, and the next run clones again.

A first clone is refused before it starts when the cache’s volume has less than
`METABROWSER_CACHE_RESERVE_MB` free, whatever the repository, or when the size GitHub
reports for the repository would not fit with that reserve still free.
No size is refused for itself.
The refusal gives the volume’s free space and the reserve, and, where GitHub reports the
repository’s size, that size and what its clone can take.
Free space on the volume, point
[`METABROWSER_CACHE_DIR`](reference-cli.md#storage-locations) at a volume with more, or
lower the reserve:

```shell
METABROWSER_CACHE_RESERVE_MB=200 metab serve https://github.com/owner/repo/pull/123
```

A first clone must also finish within the acquisition deadline,
`GIT_ACQUISITION_TIMEOUT_S` in `src/metabrowser/git/process.py`: one that does not is
stopped, its message names the deadline, and nothing is kept, so running it again does
the same. To pay for a long clone ahead of time, run `metab fetch` on the same URL.

To discard everything cached of a repository’s pull requests, the list, records, changed
files, and refresh outcomes, while keeping its clone, run:

```shell
echo '{}' | metab api /api/plugin/github/cache-clear -C https://github.com/owner/repo --data -
```

In a checkout, omit `-C` (it defaults to `.`) instead, since the address would clone the
repository. The cache-related failures below name this command.

The command waits for a read or a refresh still using that data, and for another
Metabrowser that holds the store’s lock.
Where that does not end in time it clears nothing and answers `cache_busy`; run it
again.

The command clears what the running version of Metabrowser saved.
Versions that save this data in different shapes keep it apart, each in a store of its
own inside the cache, so installing another version neither changes nor clears what this
one saved.
A version new to a repository begins with a copy of what the version before it
saved, so the pull requests are shown at once, offline too, at the age they were
fetched.
Where the cache cannot be written, it shows that version’s list of pull requests
from where it is kept.
A pull request’s own page and its changed files read as not cached there until the copy
can be made, where that version went on showing the pages it had saved.
What was cleared is not copied again: after this command a repository’s pull requests
come from GitHub, in this version and in one installed later.
Clearing in one version does not clear what another has already copied, so each
installed version is cleared with its own command.

## When Something Does Not Open

A clone that fails stops the command with an `Error:` line and exit status 1. So does a
pull request not yet cached while `gh` is missing, too old, or not signed in, with the
step that fixes it, without cloning anything.
Any other pull request that cannot be read does not stop it: `metab` serves the default
branch, exits 0 in the one-shot modes, and says why on its `pull_request` line.
The page says why too, and offers **Fetch** to try again once the cause is fixed, or
**Retry** where it already shows the pull request.
`metab doctor` shows what `gh` reports: its path and version, the account, and the
account’s scopes.

| Name | What it means | What to do |
| --- | --- | --- |
| `gh_missing` | `gh` is not on `PATH` | Install `gh` |
| `gh_too_old` | This `gh` cannot report its active account | Upgrade `gh` |
| `not_logged_in` | `gh` is not signed in to github.com | Run `gh auth login --hostname github.com` |
| `not_found_or_private` | It does not exist, or the account cannot read it; GitHub does not say which | Check the URL, selected account, repository access, and token permissions with [Git and GitHub Setup](guide-installation.md#git-and-github-setup) |
| `rate_limited` | GitHub’s rate limit, with its reset time when GitHub gives one | Wait; the page tries again after the reset |
| `network_error`, `network_unreachable`, `connection_interrupted`, `timed_out` | GitHub could not be reached, by `gh` or by Git | Restore the network, then **Retry** |
| `too_large` | The first clone does not fit on the cache’s volume | See [large repositories](#large-repositories) |
| `lender_missing` | The checkout this clone borrows from has moved, gone, or can no longer lend | Run the command again with `--checkout <new path>` |
| `account_changed`, `head_mismatch` | The `gh` account changed, or the pull request kept moving, during the read | **Retry** |
| `fetch_failed`, `git_failed` | Git failed | **Retry**; for a clone, `--log-level debug` shows Git’s own message |
| `cache_unwritable` | The cache refused the write, or the saved data stayed in use while the write waited | A message that ends “Retry in a moment” means the saved data was in use: **Retry**, and do not clear the cache, which would throw away what is saved. Otherwise fix what the message names, or clear the repository’s cache |
| `newer_cache`, `unknown_cache` | The cache’s layout is a newer Metabrowser’s, or what this version saved for the repository cannot be verified | Upgrade for a newer layout; otherwise clear the repository’s cache |

A pull request’s conversation can stand while its **Changes** cannot.
The record names why in `unavailable.comparison`:

| Name | What it means | What to do |
| --- | --- | --- |
| `no_store` | A checkout has the record but no comparison yet | Open **Changes**, which prepares it |
| `base_uncertain` | The checkout’s shallow history does not settle the merge base, and Metabrowser does not guess | **Refresh** with the network, which fetches more history into the cache |
| `commits_unavailable`, `object_unavailable` | A commit or object the comparison needs is missing, as when the checkout lending objects has pruned it | **Refresh** tries to recover them from the origin |
| `object_corrupt` | An object does not match its ID | Repair the checkout or the cache, then **Refresh**; Metabrowser never writes to your checkout |
| `no_merge_base` | The base and head share no history | Read the diff on GitHub |
| `comparison_timeout`, `comparison_too_large` | Checking the comparison took too long or went past its bounds | **Refresh**, or read the diff on GitHub |

The page says each of these in one short sentence of its own.
Every reason also comes with a message that says more, in the route’s JSON that
`metab api` prints, and a rarer one, such as a failed TLS security check or a proxy that
requires authentication, is named in its message.
[GitHub pull requests](project/architecture/arch-plugin-github.md) describes how records
are prepared and how the cache refuses, and
[mirror acquisition and refresh](project/architecture/arch-mirror-acquisition-and-refresh.md)
the cases of borrowing from a checkout.

## From a Terminal or an Agent

To open the review for someone in their default browser, open its URL. Use
`--open-in app` for the installed macOS app.
To inspect the same record without opening a window, use `metab show` or `metab api`.

```shell
URL=https://github.com/owner/repo/pull/123
metab open "$URL" --open-in browser                      # ask the default browser to open the review
metab fetch "$URL"                                       # clone or reuse, and refresh the record
metab show /pull/123 -C "$URL"                           # kind, views, and counts
metab api '/api/plugin/github/pull?number=123' -C "$URL" # the whole record, with comparison_route
```

Issue the record’s `comparison_route` with `metab api` to get the diff as data.
[The command-line guide](reference-cli.md#pull-requests) is the reference, with worked
examples, and [working with agents](guide-working-with-agents.md) shows an agent handing
you the page.

## Trust

A pull request’s text and diff are untrusted and inert, beside a checkout too: nothing
in them runs, and the one thing they can make the page load from another site is an
image over `https`, as GitHub shows one, with no referrer sent; the Metabrowser menu’s
**Block remote images** turns even those into their alt text
([images](reference-files.md#markdown)). A description or comment that takes longer than
a few seconds to render stays plain text, under one line saying so; the same line says
when the renderer is busy with other texts or could not start, and reloading the page
then tries again.
A description’s or comment’s Mermaid diagrams are drawn as pictures, as
GitHub draws them, on a repository URL’s page and beside a checkout alike: they are laid
out in one hidden frame on the page that can load nothing, so a diagram that names an
image cannot fetch it.
Images in a pull request’s diagrams are not loaded: one drawn around an image, Mermaid’s
image shape, shows its source with a message saying so instead.
A repository URL is served under the untrusted profile.
Files of a local folder keep that folder’s
[content-trust](reference-cli.md#content-trust) settings; reviewing a pull request does
not change them.

A [guide](#guided-review) is the author’s too, though a guided pull request opens on it:
its steps show the files and lines its author chose, in the author’s order, and its
notes are the author’s claims about them.
Nothing says which changed files no step cites, so a guide can lead a reviewer, or an
agent reading the `guided-review` route, past the part of a change that matters.
**Changes** is the whole change.

## What It Does Not Do Yet

- **No comments on the diff.** Inline review comments are listed under **Review
  comments** on the Conversation tab.
- **No writing to GitHub.** Comment, approve, and merge on GitHub through **View on
  GitHub**.
- **Only github.com.** A pull-request URL on another host is read as a Git address and
  fails.
- **The pull request’s code beside a checkout that is elsewhere.** Files and Commits
  there show your checkout, which is the pull request’s code only while its `HEAD` is
  the pull request’s head.
  Opening the head whatever is checked out, as a read-only revision view in the same
  window, is planned in
  [Open Modes](project/architecture/arch-open-modes.md#pull-requests-in-a-repository-folder).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
