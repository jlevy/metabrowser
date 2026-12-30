# GitHub Plugin Interface

**Status:** Implemented.
This document covers pull request pages, the Pulls tab, and native GitHub stacks.

Shared controls, typography, and interaction rules are in the
[Design System](../../design-system.md).

## The Pull Request Page

The page at `/pull/<n>` shows one cached pull request.
It has almost no vocabulary of its own: it places the shell’s primitives, and a text of
the pull request reads as the same Markdown does in a file.
`test_the_pull_request_page_carries_the_shells_primitives` holds what follows, with the
tests named beside each primitive.

### Layout

The page is a header, a [tab bar](../../design-system.md#the-tab-bar), and a body, in
that order; native stack navigation is part of the header.
The header is a [page header](../../design-system.md#page-headers) following the
five-tier hierarchy: the title, then the author and ages row (`.github-pull-meta`,
ending in the stack chip slot), the unified wrapping badges and labels row
(`.github-pull-labels`), the branches and Browse code row (`.github-pull-branches`), the
status line while it has something to say, the change size line, and the Diff summary.
Every text line under the title sits at the body size, one gap under the one before.
The author is the shell’s [actor identity](../../design-system.md#actor-identity), its
avatar’s box holding the person glyph where GitHub gave no usable avatar, as a commit’s
author’s does. The header, tabs, Conversation, and Checks use `.page-reading-column` and
start at the same pane gutter as the commit summary.
The first tab aligns with the content in narrow and wide panes.
The column includes the card’s insets so its text can reach the same measure as the
rendered README. Both headers use `.page-heading`. The title begins with the Pulls state
icon at the title’s font size.
The text wraps under its first line while the icon stays beside the first line, to two
lines at most, and one cut short there carries the whole of it in its tooltip.
The title is as tall as its own lines.
The author and ages row sits `--page-title-gap` below it, followed by the unified badges
and labels row and the branches row
([Page Headers](../../design-system.md#page-headers)). A two-line title puts the tab bar
one line lower. The cold page’s title is the Pulls tab’s row for the pull request where
the list has one, icon, text, and number, so it takes the record’s lines.
Where the list has none it is “Pull request #7”, held at two lines, the most a record’s
title takes, and a record that lands after the cold page was seen keeps those two lines
on that page, so it lands moving nothing; a one-line title then has an empty second line
there alone. A record that lands within the quiet period was never seen cold, and takes
its own lines. The icon and the text start at the header’s left edge, and the number,
outside the clamped text, anchors to the upper-right corner on line 1 beside the View on
GitHub button (or flush on the header’s right edge when no counterpart exists), whatever
the title’s length. Where the title leaves the View on GitHub button its room, the row
keeps that width, so the stack chip ends at the content edge.
The colored badge that leads the badges and labels row gives the state in text and the
title icon is decorative.
The header’s box is decided at first paint, on every tab, including for unlabelled pull
requests: because the unified badges and labels row always carries the state badge, it
is present on both cold and loaded headers, so both labelled and unlabelled pull
requests land with zero vertical shift unless a large set of labels wraps onto
additional chip lines.
The status line is there only while it has something to say, so the tab bar moves as a
failure, a message, or an offer comes and goes, and for nothing else: never between
tabs, nor as the age ticks, or a rate limit’s hold begins or lifts.
Otherwise every tier is decided in every state: the author and ages row
(`.github-pull-meta`) leads with the actor identity and sentence
(`<avatar> jlevy wants to merge N commits` or `<avatar> merger merged N commits`), then
`· Opened …`, any updated/merged/closed ages, the canonical `[💬 N comments]`
conversation anchor (`createDetailCommentAnchor` in `entity-presentation.js`), an
optional progress or connectivity note, and the stack chip slot (or hidden chip-height
strut) at the right end; in a narrow row, routine notes leave first (whole or gone),
then ages ellipsize while the comment tally stays whole, then the action and author give
way down to the author’s floor, and only once the lead has no width left is a stack
chip’s position cut short.
The unified badges and labels row (`.github-pull-labels`) renders the state badge, an
open pull request’s full readiness badge, and all GitHub labels side by side in one
wrapping flex row at uniform `--badge-height` sizing.
The branches row (`.github-pull-branches`) places `<head> → <base>` on the left and
**Browse code** at the right end (`justify-content: space-between; flex-wrap: wrap`),
ellipsizing long branch names inside `.merge-refs` and wrapping Browse code cleanly on
ultra-narrow panes so the two never overlap.
A cold page keeps every row, empty, at its height.
The notice is muted after a muted dot, at the sentence’s size.
In steady state the author and ages row carries no freshness note.
The navigation’s Refresh tooltip reports when the displayed record was fetched and shows
the provider and measurements when available.
A later verification of an unchanged record leaves its fetch timestamp intact.
A rate limit’s hold reads “GitHub rate limit reached.
Next attempt after 2:05 PM.”, in the failure’s ink: it begins and lifts by itself and
asks nothing of the reader, so it adds no line.
It names a time of day, in the reader’s short form, when the limit lifts today, and a
short date and time otherwise, “12/31/26, 4:00 PM”. Unlike an age, it never leaves the
line: where it cannot be whole it is cut short with its whole text as a tooltip, down to
a floor that keeps “GitHub rate limit” whole, and below that the sentence gives way, so
the page always says why nothing refreshes.
Before a record is shown the note is the page’s word on it, “Fetching the pull
request…”, so the record landing changes no line; a failure to fetch it takes that word
to the status line beside it.
The note’s slot is as wide as its widest age, so the age ticking changes its width not
at all. Beside the sentence the note is whole or not there: where it cannot be whole, it
leaves the line, dot and all, so the author and the sentence keep their natural widths
while it shows, and only then is the sentence cut short.
Alone on the row, before a record, it is cut short with its whole text as a tooltip.
The page has no Refresh of its own: the navigation’s Refresh refreshes the page, among
the first of what it refreshes while the page is in the main pane, and waits, dimmed,
while the parts on screen refresh
([Refresh, Retry, and Reload Page](../../design-system.md#refresh-retry-and-reload-page)).
The page offers its remedy where it says what it lacks or what failed: Fetch beside
“This pull request has not been fetched yet.”, or beside a saved copy another version
wrote, and Retry beside a failure to fetch or refresh it, first among the status row’s
offers, so the reader can ask again with the navigation pane hidden.
It follows Browse code, so it takes the number after Browse code’s
([Numbered Controls](../../reference-keyboard-shortcuts.md#numbered-controls)). While
the refresh it asked for is due and has not started, it waits: shown and muted,
`aria-disabled`, it keeps its place and its number, so an offer numbered after it keeps
its own, and a press does nothing.
Once that refresh runs, the status row says so in its place, and the remedy goes.
The status row is the next metadata line, a line tall, as the author’s row is, there
only while it has something to say: a failure and its remedy, a message, and the offers
at its end, its text and then its offers’ sentences cut short, never their controls.
A comparison’s refusal is said in the Changes body, beside its Retry, not on the status
row, which would then show it on Changes alone and move the tab bar between tabs.
A pull request that cannot be shown has no author and ages row, so its message and its
remedy are on the status row.
Only a failure, which says what to do, wraps the status row.
Retry or Fetch is a [text action](../../design-system.md#control-families), a line tall,
as Browse code is, so its row is no taller than its text.
A cold page holds the unified badges and labels row at `--page-header-row-height`, and
because every loaded pull request carries a state badge, both labelled and unlabelled
pull requests keep the row on landing with zero vertical shift.
A record’s labels come with it or its core, and a label’s color and tooltip, which the
repository’s label set may bring later, change no chip’s box.
A page mounted with no record in hand, as a direct load or a reload mounts it, keeps its
header and tab column out of sight for the shell’s quiet period
(`--loading-state-delay`), by opacity alone, so its rows keep their layout and the tab
keys stay live, and shows them with the first header that has a record or core.
A read that lands within the quiet period never shows the cold header.
When the conversation’s first paint then waits for its texts’ Markdown
(`DESCRIPTION_HOLD_MS`), only the body waits: the header paints the record at once, so
the title shows as soon as the record is in hand, and the body follows below the
header’s held rows (exp-099). A Pulls open whose read answers within its wait hands the
page its record, and a retained navigation keeps the page out of sight until it has one,
so neither shows a cold page.
The header’s rows are one gap apart (`.page-header`), whatever its state
([measurements](../../../explorations/performance-loop/design-rule-measurements.md#the-pull-request-header)).
A cold landing measured in place, read by read, is recorded beside `.github-pull-cold`
in `builtin_plugins/github/styles.css`, and `tests/test_github_pull_header_chrome.py`’s
`cold-landing` part holds it.
The header’s last row is the pull request’s
[Diff summary](arch-plugin-diff-interface.md#diff-summary), on every tab, so its counts
are at the page’s top and not inside Changes.
The row is held at `--page-header-row-height` from first paint, holding the
[pending placeholder](arch-plugin-diff-interface.md#diff-summary) from first paint while
the comparison is on its way and while it is read, and the summary’s header is one line,
its breakdown cut short at its end, so the summary that arrives moves nothing; opened,
its tree pushes the tabs down, as the reader asked.
How the page reads the comparison the row is drawn from, what the row holds while it
waits, and what a read that fails leaves there are the
[Diff Summary](arch-plugin-diff-interface.md#diff-summary)’s rules.
The row starts on the header’s content edge, and its toggle hangs into the gutter, as
every Diff summary’s does; a breakdown cut short carries the whole header in its
tooltip. `tests/dom/github-pull-header-chrome.mjs` holds its geometry
([measurements](../../../explorations/performance-loop/design-rule-measurements.md#the-pull-request-header)),
and `tests/dom/github-pull-page-mount-behavior.js` the row’s order, reads, failures, and
disposal. A tab switch or a poll builds again only the header’s parts whose inputs
changed: the title, the badge, the author, the branch chips, the row of ages, the
labels, and each status control are kept while what they show is the same, so a repaint
that leaves a control as it was does not take its focus, hover, or tooltip from the
reader. `test_the_header_keeps_its_nodes_and_each_avatar_loads_by_its_placement` counts
what each repaint builds.
The Changes body keeps the full pane so a diff has room for Split.
A cold page uses the same gray pulsing row skeleton as other known text layouts, in the
reading column even when Changes is selected.
Its reveal wrapper and skeleton are separate nodes, so the shared loading delay does not
replace the pulse or reduced-motion rule.
A cached page stays readable and still during refresh.
The muted “Refreshing…” notice breathes
([Refreshing Content](../../design-system.md#refreshing-content)). When a refresh cannot
run, the page can show `Offline`, `GitHub rate limit reached. Next attempt after` a
time, or the last failure with Retry.
The wording is `rateLimitText` in `builtin_plugins/github/copy.js`, which every GitHub
surface uses. The Checks tab uses the same heading and status chips for check runs and
status contexts. A check row is its chip, its plain name, its action, and its
description.
The chip (`checkBadge` in `builtin_plugins/github/pull-readiness.js`) is the
glyph and the tone of the bucket the server sorts the check into as `gh pr checks` does,
then the check’s own state, as GitHub names it: the checks’ circles of the
[status vocabulary](#pull-request-status-vocabulary), so a failing check and a verdict
of checks failing are one mark; the page sorts no check into a bucket of its own.
A check a rule on the base branch requires carries a compact outlined **Required** tag
after its name, in the row’s muted ink, as the ref chooser’s tags are
([Chip Sizes](../../design-system.md#chip-sizes)). The rows are in `gh`’s order, failing
first, then pending, then the rest, and the summary over them leads with `gh`’s headline
for them, “Some checks are still pending”.
While the server has counted the head’s checks and no read has listed them, as after the
Pulls tab’s scan, the summary is the server’s counts and a muted line says the list is
being read; a scan’s status is drawn as a read’s is.
The tab opens with the **Merge status** section
([A Pull Request’s Readiness](#a-pull-requests-readiness)), before the checks.
The action says where it opens: **View action on GitHub** for a GitHub Actions run,
**View on GitHub** for another page on a GitHub host, and **View details** for the
check’s own site, and its accessible name adds the check’s name.
A check whose address is not http(s) has no action.
A run’s app is its description, except GitHub Actions beside an Actions link, which
already says so.
A section a description preview does not have yet, Discussion or Checks,
shows the cold page’s gray pulsing blocks after the quiet period while its record is
fetched, never a spinner or a sentence; Changes with nothing cached shows the delayed
shared spinner, because its shape is unknown.
Idle and failed sections use static notices.

Native stack navigation uses the repository snapshot’s verified membership and order, in
the one stack design ([Stacks](#stacks)). A Layers icon and position/total, such as
5/23, open a menu in the reading column.
The menu shows titles, ordinals, and PR numbers, ordered from stack top to base, with
the current member marked.
Its links are created only when opened.
Arrow keys, Home, End, and focus return follow the menu pattern, and it closes as
[every menu closes](../../design-system.md#every-menu-closes-alike).
On a selected PR on macOS and iOS, Control-N opens the next member toward the stack top
and Control-P the previous one toward its base, with or without Shift; Help lists them
in its Pull request stack group.
On Windows and Linux those chords stay the browser’s, and the menu walks the stack
([Control Chords](../../design-system.md#control-chords)). A focused Pulls row keeps `J`
and `K` for its own rows.
Editors, dialogs, unknown membership, a header still held over the loading page, and
inactive pages keep their normal keyboard behavior.
Stack endpoints consume the shortcut without moving.
A member selection preserves the current PR tab and clears the previous file selection.
Unknown membership and unavailable optional tooling add no placeholder or setup notice;
known cached membership remains visible during refresh or failure.
Membership has its slot at the right end of the author and ages row
(`.github-pull-meta`), under the end of the title, and it ends the row at the content
edge, where the title’s number ends unless the title leaves the View on GitHub button
room. Its chip, which arrives from its own answer after the page, lands in the row’s
empty end and moves nothing vertically.
The chip keeps its whole width while any of the lead shows: where the row has no room
left for it, routine notes leave first, then ages, action, and author give way, and only
once the lead has no width left is a chip’s position cut short, its tip saying the whole
of it, so the row never ends past the header.
The slot’s strut holds the row at a chip’s height from first paint.
Its menu hangs from the row’s end.
Its `details` is no taller than the strut it replaces there, since the slot sets the
chip’s own size. `tests/dom/github-pull-header-chrome.mjs` holds, in Chrome, on
Conversation and on Changes, that a late chip moves nothing outside Tier 2’s trailing
content, keeps every row height and the tab bar stationary, shows whole, ends the row on
the content edge, does not overlap the lead, and cuts its position short only once the
lead has no width left
([measurements](../../../explorations/performance-loop/design-rule-measurements.md#pull-request-stacks-and-the-timeline)).

### Text

A description, comment, or review body is prose, and it reads at the document’s size
rather than chrome’s, in sans whatever the reading font, because it is a message and not
a committed document
([Serif Is for Documents](../../design-system.md#serif-is-for-documents)). The page sets
it in `article.kpress.kpress-inert > .kpress-prose` under `.metabrowser-kpress-host`,
the path a mirrored Markdown file takes, so KPress’s own rules apply: the prose size,
the heading ramp, the graded code sizes in a paragraph, a list, a table, and a heading,
and the reader’s “Max text width”.
Nothing restates a ratio.
The one rule the page adds removes the first and last block’s outer margin, because the
card’s padding is the space around a text.

A heading belongs to the section it opens, so it sits nearer what follows it than what
precedes it. Inside a text that space is KPress’s heading spacing, exactly as in a
document in either reading font.
A heading’s top margin collapses with the block before it, so the space after a
paragraph, list, code block, or blockquote is the heading’s own, or the block’s when
that is larger. The page adds no heading rule.

The top of a text is where a message departs from a document.
A document’s card has KPress’s top padding, and only an opening h1 gives up its margin
to it (`static/styles.css`); any other first block’s top margin adds to that padding.
A message card is denser, like a comment body on GitHub, which trims the first and last
margins. The text’s padding is `--content-padding-y` above and below, and at the sides
the card head’s inset, which is `--boxed-prose-padding-inline`
([Boxed Prose](../../design-system.md#boxed-prose)). Since the trim leaves a heading
that opens a text only that padding above it, the padding is at least any heading’s
space below, so an opening heading is never nearer the card head than its own paragraph.
`test_a_heading_is_nearer_its_section_than_what_precedes_it` holds the rule, and
`tests/test_github_pull_text_chrome.py` measures it in Chrome against a document’s
frame.

The fallback `md-body` path is not used, because it is a different ramp: one flat code
size and its own heading steps, which would make the same text read differently from a
file.

A text stays inert. The server and `static/inert-html.js` reduce it to the allowlist, no
KPress script loads, and every class in the article is the page’s, chosen by element.
The route’s answer names KPress’s stylesheets, and that list is the same for every text,
so a comment does not choose what the page loads.
Until its render arrives, a text in or near the view holds the loading blocks’ gray rows
in the box its plain text would take, shown after the quiet period and pulsing unless
the reader asks for reduced motion, so it first shows rendered and never as Markdown
source. A text farther than `MARKDOWN_AHEAD` (`pull-page.js`) from the view stays plain
until it nears the view, so find in page reaches it.
A text whose render will not come shows as plain text in the same face and size, with
the line that says why.

### Conversation Timeline

The Conversation is a timeline of events: the description, then its comments, reviews,
and commits, in the order the page places them
(`tests/dom/github-pull-timeline-session.js` holds the order).
A commit is an event of the same weight as a comment, so it is not set smaller for being
a commit. It is said the way a card head says a comment:

- **Type:** a commit row is set as a card head is.
  It is set at `--body-font-size` on the head’s line, and its box is that line, with no
  room of its own above or below, in a frame as wide as a card’s that draws nothing.
  Its subject is bold in text ink where a head’s author is, with a conventional-commit
  prefix regular ([Titles](#titles)), and starts where the author’s name does after the
  avatar, the shell’s `--actor-avatar-size`, and the identity’s gap,
  `--actor-identity-gap` ([Actor Identity](../../design-system.md#actor-identity)). A
  card head whose author has no usable avatar keeps the avatar’s box, holding the person
  glyph and hidden from assistive technology, as the header’s author does, so every
  head’s name and every commit’s subject start at one x. Pulls rows draw no such box.
  “committed” and the age read as a head’s “commented” and age do, with no quieter ink
  or size. The hash is the [GitHub action](#chrome) at the size of the text beside it, as
  a [short commit ID](arch-interface-git-history.md#short-commit-ids) is everywhere.

- **Headings:** every event’s heading reads alike: the author, a plain verb in the
  heading’s own type, and the age, “jlevy opened 4d ago”, “jlevy commented 4d ago”,
  “jlevy reviewed 4d ago”, and a commit’s “committed 4d ago”.
  A boxed chip follows the age only where it says a state the verb does not: a review’s
  Approved, Changes requested, or Dismissed, in its status ink, as GitHub marks them.
  A plain review is all in its verb, and a pending one in its “(pending)”, so neither
  has a chip; a chip on every review read “Reviewed” as a status where a comment’s
  “commented” was plain text.

- **Spacing:** one rhythm.
  Every two consecutive events are `--github-pull-rhythm` (20 px) apart, card to card,
  card to commit, commit to card, and commit to commit alike, and so are two review
  comments under Review comments, whose heading sits over the first at the sections’ own
  gap, as every section’s does.
  The space is what the reader sees: a card’s border, and a commit’s text, whose row is
  its line. 20 px is the space between two commits’ text that the owner called good; the
  12 px between cards read as crowded.
  The rhythm is the Conversation’s alone, the space above each of its events, whatever
  stands before it. The Files and Checks tabs keep `--github-pull-gap` (12 px) between
  their notices and what they show, and a section or note below an event, such as Review
  comments, keeps that gap and its own margin.

- **The line:** one 2 px line in `--border` joins every two adjacent events, down the
  center of the card heads’ avatars and the glyphs in the boxes of authors with none.
  Each commit has a solid `--muted` dot on the line at its first line, the shape of the
  history graph’s [commit nodes](arch-interface-git-history.md#commit-nodes).
  The line starts at the first event, ends at the last, and breaks wherever something
  that is not an event, such as Review comments or a note, stands between two events.
  Commits that answer after the conversation has painted go after everything, so their
  run has a line of its own.

This is the structure of GitHub’s own pull request page, a line down the timeline with a
mark at each commit, drawn in the shell’s tokens and none of GitHub’s assets.
Its tokens are the rhythm and the avatar’s two: the commit row’s start, the line’s x
down the avatars’ centers, and an absent avatar’s box are derived from the avatar’s size
and the identity’s gap, and the rest of its geometry is the card head’s.

`tests/test_github_pull_timeline_chrome.py` measures it in headless Chrome, in both
places the page puts commits, in both themes and a narrow pane, from the boxes laid out
and the pixels painted, with one head drawn with the person glyph in its box.
Its measurements in Chrome and the app’s WebKit are in
[Design Rule Measurements](../../../explorations/performance-loop/design-rule-measurements.md#pull-request-stacks-and-the-timeline).

### Chrome

| Element | Primitive | Why |
| --- | --- | --- |
| Title | `--page-title-font-size`, `--weight-bold` in normal text ink, sans | A pull request’s title is bold in normal text ink wherever it appears ([The Pulls Tab](#the-pulls-tab)), and a conventional-commit prefix that starts it regular ([Titles](#titles)). The number beside it uses normal text ink at the same size, bold ([Pull Request Numbers](#pull-request-numbers)) |
| State, review, and check badge | `.file-header-badge`, in the state’s status ink; a review’s only for a state its verb does not say ([Conversation Timeline](#conversation-timeline)) | Static badges stay square (`--radius-chrome`), while the clickable readiness link and stack trigger take `--radius-tag` ([Clickable and Static Chips](../../design-system.md#clickable-and-static-chips)). Sentence case, like all chrome, so the badge centers its capitals: `text-box` trims its line to them and the baseline, in a box sized to `--badge-height`, which `test_badges_center_their_capitals_in_the_box_they_had` holds |
| Username | The shell’s [actor identity](../../design-system.md#actor-identity): an avatar’s box, then `.actor-name`, bold in normal text ink at the surface’s normal text size | Applies to the author, merger, comments, and reviews; a small circular avatar belongs to that same actor, and the person glyph stands in its box where there is none, as on a commit’s page |
| Head and base branch | `mb.mergeRefs`, head → base on a line of its own under the author’s sentence: “forker wants to merge 2 commits”, then “forker:count-to-two → octo:topic” | [Merge Direction](arch-interface-git-history.md#merge-direction): two standard remote solid-inverse [ref chips](arch-interface-git-history.md#branch-chips) (`.git-ref-standard`), and the one arrow the list uses too |
| Label | Hairline box with `--radius-chrome`, in GitHub’s color for it, its description its tooltip ([Label Colors](#label-colors)) | A name the pull request carries, colored as github.com colors it so a label reads as the same label in both places. It is a static square chip ([Clickable and Static Chips](../../design-system.md#clickable-and-static-chips)): nothing under the pointer |
| Opened, updated, commented | `metabrowser.ageLabel` with relative style, exact time in the tooltip | [Age](../../design-system.md#age); condensed navigation uses compact style |
| File of a review comment | Sans, bold, at the card head’s size | A path is chrome, and in the main view it reads at the body size, as a diff file bar’s does ([Type Scale](../../design-system.md#type-scale)) |
| Link, including a check’s action off GitHub | `--link`, underline on hover, the focus ring | The link color distinguishes the action from the muted description after it. A link whose content is a chip, the readiness badge’s, is a [clickable chip](../../design-system.md#clickable-and-static-chips) instead and is never underlined |
| View on GitHub | The [View on GitHub](../../design-system.md#view-on-github) button directly after the title’s number, the page’s own counterpart on github.com | One button in one place on every page that has a counterpart, so it is never a link in the metadata |
| GitHub action: a check’s action on GitHub | `.github-pull-external-action`: `--muted`, with the leading GitHub mark in the same ink; `--link` on hover and focus | Quiet beside the metadata it follows. A check is GitHub’s by the rule that gives a link the GitHub mark, so its look and its mark agree |
| Conversation commit row & hash | Leading compact author avatar (`.github-pull-commit-actor` via `authorLabel`), bold subject linking in-app to `/pull/<n>/commits/<oid>`, and `.git-commit-sha` at the row’s size linking in-app to `/pull/<n>/commits/<oid>`, in the commit-ID gray at rest, on hover, and on focus; hover underlines it | A [short commit ID](arch-interface-git-history.md#short-commit-ids) is the same gray and the size of the sans beside it wherever it appears, a commit row is set at `--body-font-size` ([Conversation Timeline](#conversation-timeline)), and inline commits route straight into the pull request’s Commits tab |
| Browse code, and a review comment’s file | [Text action](../../design-system.md#control-families): a link, or `.github-pull-text-action` on a button where it first serves the pull request’s head | The look of the Link row in both forms, so moving the pin never looks like something else |
| Section title | [`.section-heading`](../../design-system.md#section-headings) |  |
| Note about the content | [`.notice`](../../design-system.md#notices) | `warning` when a text, list, or hunk was cut or a part could not be read; `error` when Changes cannot be drawn; no severity for the offer of newer changes, which carries its own control |
| A review comment’s earlier lines | [`.fold-expander`](../../design-system.md#fold-expanders) on a native `summary` | States its count, and the inverse when open |
| A review comment’s hunk | `--font-mono` at `--mono-block-font-size` | The user’s code, with the diff view’s row tints |
| Empty state | `--muted`, sentence with a period |  |
| Retry, Fetch | [Text action](../../design-system.md#control-families): `.github-pull-text-action` on a button | The status line’s remedy, first among its offers, so it looks as a link does and is a line tall, where a bordered `.btn` is taller than a metadata line |

Author, action, and relative age share one metadata size and baseline in a header or
discussion card. The bold username uses the normal text ink wherever it names an actor.
The avatar centers independently beside that text baseline.
In the navigation column an age reads at its row’s list size, and a branch chip keeps
its ratio.

Author avatars are decorative circles with fixed dimensions so image arrival or failure
does not move the text.
The Pulls sidebar gives the author’s login in the row’s accessible name.
Images load at low priority and decode asynchronously, and when they load depends on
where they are
([A Repaint Keeps Its Images](../../design-system.md#a-repaint-keeps-its-images)). The
header’s avatar is eager: it is at the top of the page, and it is a new image whenever
its actor changes. A Pulls row’s is eager, because only mounted catalog rows can create
images, which bounds what the Pulls tab asks for.
The conversation’s are lazy: its sections are kept across tabs and polls, and an avatar
far down a long conversation waits until the reader nears it.
A missing or unsupported image URL gives the page and Pulls sidebar the person glyph.
A failed image leaves the same fallback in its box.
A stack menu row gives a missing image’s space to the login
([Actor Identity](../../design-system.md#actor-identity)). Use the avatar of the named
actor: a merged header naming the merger shows the merger’s image, while the description
shows its author’s image.
Only normalized HTTPS URLs on `avatars.githubusercontent.com` are accepted, checked
again before assigning the browser image source.
Anonymous CORS and a no-referrer policy omit credentials and the local page URL. The
browser’s HTTP cache owns image bytes; PR metadata caches retain only URLs.
Document image sanitization remains independent; see
[Content Trust](../../../SECURITY.md).

### Guided Review

**A guide names every place the same way, in one vocabulary, from one module.** The
names, the badge, and the place labels are constants at the top of `guided-review.js`
(`GUIDE`, `OVERVIEW`, `placeName`, `groupedPlace`, `stepName`, `guideBadge`), and every
part below takes its words from them, so the step list, the arrows’ tips, the way on and
back, and a step’s card never disagree.
The [Guided Review reference](../../spec-guided-pull-requests.md#guided-review) says
what a reader does with it.

| Part | What it shows | Drawn as |
| --- | --- | --- |
| Name | “Guided Review”: the tab, the badge, and the list’s label | `GUIDE` |
| Step 0 | “Overview”: the description, as Conversation renders it | `OVERVIEW` |
| Place | “Overview”, or “Step 3 of 9”: where the reader is, never the count alone | `placeName` |
| A step by name | “Step 3: Inspect the request path”: the list, the tips, the way on and back | `stepName` |
| Badge | A state badge’s outlined box leading a head, 8px from its label, as a page header’s state badge leads its line | `guideBadge`, `.github-pull-guide-card-head` |
| Step list | A card above the step: the badge, the arrows around the place, then each step, numbered, the one shown marked as a table of contents marks its section. A row outside any group is not indented: it starts on the edge a group’s heading starts on, the overview’s title with no number before it, and a step’s number read from that edge, in a column as wide as the widest such number, so those steps’ titles line up | `.github-pull-guide-outline`, `--highlight-bg`, `--highlight-bar`, `--github-pull-guide-loose-digits` |
| Group | In the step list, the group’s title as the shell’s [group heading](../../design-system.md#groups-in-a-menu), on the edge a row outside any group starts on, with no number and nothing to press, above its steps, which keep their numbers in a column of their own that starts on that edge, each number set to the column’s end; on a step’s card, its title before the place, “Decisions · Step 2 of 12” | `.group-heading`, `.github-pull-guide-steps-heading`, `.github-pull-guide-steps-members`, `groupedPlace` |
| Group note | The group’s note above its first step’s card at the card text’s inset, its Markdown rendered as a step’s note is, or as typed when the render did not come, with a refused render’s line under it as a step’s note has | `.github-pull-guide-group-note`, `.github-pull-guide-note-refused` |
| Arrows | Icon buttons, `arrowLeft` and `arrowRight`, centered in an icon button’s box, with no label of their own | `.github-pull-guide-arrow` |
| Way on and back | Worded buttons below a step that name the step they go to | `.github-pull-guide-pager` |
| Step | A page card, as Conversation draws a comment: the badge and the place, the title as text and the note’s Markdown rendered as the description is, at the description’s inset, then its excerpts; a note whose render did not come, as typed, and, when it was refused, the warning a description’s refusal has under it, in its words | `.github-pull-guide-card`, `.github-pull-text`, `.github-pull-guide-commentary`, `.github-pull-guide-note-refused`, `textRefusalNote` |
| Reference block | One comparison chooser immediately above the step’s file cards. Full appears when a whole-file reference can use it. | `guidePatchDrawer`, [Diff Toolbar](arch-plugin-diff-interface.md#diff-toolbar) |
| Excerpt | A collapsible file card with the cited side and inclusive range, source hunks, their fold bars, and Open full diff. A presentation change stays within the cited range. | `mountFilePatch`, `fileDisclosure` through `guidePatchDrawer`, `referenceBar` |
| Document | A whole file in the same collapsible card as Changes or Docs, with Rendered and Source where available. A failed read keeps the file name and Open full diff above its notice. | `mountRenderedFile`, `DOCS_DRAWING`, `CHANGES_DRAWING` |
| Out of date | One warning notice above the guide and its one remedy, or a quiet line when no file it cites changed; a step that cites a changed file is marked “changed” in the list and on its card, in muted text | `OUTDATED`, `CHANGED`, `.github-pull-guide-stale`, `.github-pull-guide-step-changed` |
| Another pull request’s file | An excerpt or a document, as a file of this pull request is drawn, under a bar that names that pull request’s number before the path, in a pull request number’s weight and muted ink; its Open full diff opens the file in that pull request’s Changes | `referenceBar`, `.github-pull-guide-reference-pull` |
| Pull request | One row in an excerpt’s card, a stack’s [member row](#stacks) in its order: the state icon, the wrapping middle column with the title, stack position (when in a stack), and author separated by muted dots, and the bold PR number anchored upper-right on line 1; the place is bare in the guide’s own stack, “1/3”, names any other stack by the Layers glyph and its number, “⧉300 2/2”, and says its stack in its tip and its accessible name, “Stack #71, position 1 of 3”; one in no stack has no place, and one this copy has not read keeps the icon’s slot empty and names itself by its number | `pullRow`, `stackMemberRow`, `namedStackPositionNodes`, `stackPlaceHint`, `.github-pull-guide-row`, `.github-pull-stack-member` |
| Commit | One such row, as the Commits tab lists a commit: its [short ID](arch-interface-git-history.md#short-commit-ids), its subject, and at the row’s end when it was committed, the age in its freshness ink ([Ages End the Row](../../design-system.md#ages-end-the-row)); a plain link to the commit’s page; one the store lacks says it is unavailable beside its ID, and one this checkout cannot open says so after its subject | `commitRow`, `COMMIT_UNAVAILABLE`, `.github-pull-guide-commit` |

A new part of the guide takes its words from these constants and its look from an
existing part of the design system.
It does not get a new name or a new look of its own.

**A step shows whole, and nothing in it moves.** A step is drawn out of sight and
replaces the one shown in a single change once everything its layout depends on is in
hand: its answer, the text’s stylesheets, what draws its excerpts and documents, each
document’s first screen with its rendered layer (`GUIDE_DOCUMENT_HOLD_MS` in
`guide-reads.js`), and on the overview the description’s Markdown
(`GUIDE_INTRODUCTION_HOLD_MS`, past which the overview shows with its placeholder).
Until then the step the reader left stays as it was, and the arrows move on from the
step the reader went to, with their waiting mark beside them, out of the flow, as a
delayed loading state.
A page loaded on the tab shows the delayed loading block until the guide’s first step
shows.

**What a reader is about to see is read ahead.** A pull request’s page reads its guide’s
first step and module when it is idle on another tab, and on Guided Review’s own tab
beside the module’s import; a stack’s page does the same at the comparison Docs or
Changes draws.
The guide reads the steps next to the one shown when the page is idle, and
keeps what it reads for the document (`guide-reads.js`), so moving one step, leaving the
tab and coming back, or opening the tab shows a step at once, with no loading state.
A step that cites a file whole still draws that document as it shows, so the arrows’
mark may show while it does.
A step that cites what is not read yet, as another pull request, is read again each time
the reader goes to it, so it fills in once that is read, and every step is read again
once GitHub reports newer commits, since the guide may then be out of date.
`tests/dom/github-guided-review-motion-chrome.mjs` samples every frame from a press, or
a page load, to the settled step and holds that nothing moves, on a pull request’s page
and a stack’s, cold and warm; `tests/dom/github-guided-review-session.js` pins what is
read ahead and kept.

### Label Colors

**A label is colored exactly as github.com colors it, in a standard status badge’s
box.** GitHub gives each label a color, six hex digits, and a description, and a reader
who knows a repository’s labels by their colors on github.com should find the same
colors here. Colored and neutral detail-page labels share `.file-header-badge`’s
[standard badge box](../../design-system.md#chip-sizes) (`--badge-height`,
`--badge-padding-inline`, `--weight-bold`, `--radius-chrome`) and
`--ui-small-font-size`, and sit beside the state badge (and readiness or issue type
badge) in the unified wrapping badges and labels row (`.github-pull-labels`) directly
below the author and ages row on pull request, issue, and stack headers.
Pull request, issue, and stack headers reserve `--page-header-row-height` for
`.github-pull-labels` from first paint.
Dense `/pulls` and `/issues` overview rows opt into `.github-pull-label-compact`
(`--compact-chip-height`).

The colors are github.com’s own formula, read from its stylesheets (its global
`.hx_IssueLabel` and Primer React’s `.prc-Token-IssueLabel`, which agree, on
2026-11-15). The page sets the label’s red, green, and blue, 0 to 255, and its hue,
saturation, and lightness, each rounded to a whole number, as github.com does, on the
chip as `--github-label-r`, `--github-label-g`, `--github-label-b`, `--github-label-h`,
`--github-label-s`, and `--github-label-l`; `github/styles.css` states the formula once.
The formula’s custom properties are github.com’s under the plugin’s `--github-label-`
prefix, so none shares a name with the shell’s label register (`--label-color`,
`--label-font-size`); the stylesheet maps each to github.com’s name.
Its perceived lightness is (0.2126 R + 0.7152 G + 0.0722 B) / 255.

| Part | Light theme | Dark theme |
| --- | --- | --- |
| Ground | The color | The color at 0.18 alpha |
| Text | Black when the perceived lightness is above 0.453, white otherwise | The label’s hue and saturation, its lightness raised by (0.6 − perceived lightness) × 100 points when the perceived lightness is under 0.6 |
| Border | The label’s hue and saturation 25 points darker, at alpha (perceived lightness − 0.96) × 100, clamped to 0 to 1, so it shows only on a very pale label | The text’s color at 0.3 alpha |

The dark theme’s ground and border are translucent over Metabrowser’s own `--bg`, not
over github.com’s canvas, so beside github.com a dark chip’s ground looks a little
different, though every color the chip computes is github.com’s.

A color that is not six hex digits, or none, is kept as none, and its chip is the
neutral one: `--muted` text on no ground in a `--border` box.
A label’s description is its chip’s tooltip, since it says what the name does not
([Tooltips Add Information](../../design-system.md#tooltips-add-information)); a label
with no description has none.
The name is the label’s meaning and is always there, so color is never the only signal.

These are the one place the stylesheet writes `rgb()` and `hsl()`
([Color and Theming](../../design-system.md#color-and-theming)): the color is GitHub’s
sRGB data and the formula is github.com’s, so stating it in `oklch` would paint other
colors than github.com does.
`test_colors_are_declared_in_oklch` takes out the formula’s two rules alone and holds
that every color they write is computed from a `--github-label-` property.
`tests/test_github_label_colors.py` holds the properties to the ones github.com set on
112 colors of six public repositories’ labels.
`tests/dom/github-pull-header-chrome.mjs` (its `labels` part) holds each chip’s computed
ground, text, and border in both themes to the formula and to what github.com’s own
stylesheet computed for a pale, a dark, a very pale, a white, an indigo, and a gray
label, a colorless or malformed one to the neutral chip, and every chip to the neutral
chip’s box.

**A chip is colored on first paint once its repository’s label set is cached.** A record
or a core cached before label colors names its labels alone.
Such a record is fetched again once, but only after its page has painted it, and a core
in that shape is drawn until its record arrives.
The repository’s whole label set is cached beside its pull requests; the pull envelope
carries the set’s entry for each label its record or core names without a color, and the
chip takes its color and description from it.
A label with its own color keeps it.

The first view of such a page after an upgrade, before the set is cached, draws the
chips neutral and asks for the set at once.
The page polls fast while the set is read, and each chip takes its color when the set is
cached. A label the set does not hold, one deleted or renamed on GitHub, stays the
neutral chip, since no read of the set can color it; a later visit asks again, and the
set is read at most once in its age.

A color’s arrival moves no chip and no row, which the same Chrome check holds; it also
holds that a record of bare names, with the set cached, paints every chip as the
record’s own colors do.
`tests/dom/github-pull-labels-behavior.js` holds the ask, the fast poll, and a repaint
that changes only the chips’ colors and tooltips.

## The Pulls Tab

The list beside Files and Commits, on a GitHub repository, shows every pull request
newest first. Like the page it opens, it has almost no vocabulary of its own.
`test_the_pulls_tab_carries_the_shells_primitives` holds what follows.

A pull request is one item, its link, with one hover, one selection, and one keyboard
stop: a run and a last line.
The first part shows the state icon and title, followed by a muted dot and the author’s
avatar. The title and avatar wrap in the text column past the state icon.
The second part starts in that same column with the brief change line and its chevron,
followed by the age with a small gap.
A muted dot, the readiness glyph, and the PR number sit at the right edge.
For example, “+1,234 −567 › 3d” sits opposite “· ⊗ #455”. The accessible name also
includes the author and any stack position.
The item holds the pull request’s changed-files tree, which hangs under it, is owned by
the row’s link through `aria-owns`, whose `aria-expanded` alone says whether it is open,
and starts collapsed.
The lines and the chevron after them are the toggle, the summary the chevron expands
([Diff Summary](arch-plugin-diff-interface.md#diff-summary)): clicking them toggles the
tree and opens no page, and clicking anywhere else on the item opens the page
([A Click on the Toggle’s Line Toggles](../../design-system.md#a-click-on-the-toggles-line-toggles)).
A press on the toggle, or Space, Right, or Left on the item, keeps the row where it is,
under the pointer or the focus, even above a row a reveal placed, whose place gives way
to it. No row expands on its own: not when it opens, not when it is selected, and not on
a key’s walk, so Up, Down, J, and K walk the pull requests and each row shows its line
totals. A walk or a reveal brings the whole item into view, and the focus ring round it,
clear of the sticky filters.
An address naming a changed file opens its owner’s tree if needed
([Navigation Reveals the Item](../../design-system.md#navigation-reveals-the-item)).
Moving to another PR closes a tree opened only for that address; trees the reader opened
stay open.

The lines changed are what the pull request’s own cached list of changed files sums to,
the list its tree shows, summed as a stack’s members are, so a stack of one pull request
shows on its heading the line its row shows (`pull_change_sums.py`). The tab reads it
for the rows it draws, in one request when the browser is idle, from the cache alone
(`GET pull-files-summary`): it asks GitHub for nothing, and the lists are the ones the
tab already reads behind the reader, the changed files of the rows in view, and those of
trees the reader opens.
A row’s line is read again only when something says its list changed: the list of pull
requests names a new head commit for it, the prefetch lane reports it listed the row’s
files, or the row’s tree reads a list of another refresh
(`builtin_plugins/github/row-lines.js`). While a line is read, or for a minute at most
while the row’s files are being listed, the last line holds the shell’s pending
placeholder where the lines will be, after the quiet period; a row whose files are not
cached and not being listed shows no lines, its last line the chevron alone.
The last line is one line tall whatever it holds, so the row keeps its height as the
prefetch lane lists its files and its lines are read after all; only the chevron moves,
following the lines.
The toggle is the pointer’s alone: never focused, and hidden from assistive technology
(`aria-hidden`), since a tree’s item may own only items and groups.
Its words, hidden too, say the lines, “Changed files: 1,234 lines added, 567 deleted”,
and only “Changed files” while there are none, and the row’s link, the item’s one stop,
describes itself by them (`aria-describedby`). The link’s own name says the state and,
for an open pull request, the readiness’s label after it, then the title and the place,
and then the number, the author, and the age, in text that is out of view but read
(`rowSaid` in `pulls-panel.js`, and the run’s readiness words in `stack-member-row.js`),
since the number, the author, the age, and the readiness’s column, which show them, are
hidden.

A pull request’s title is always bold in normal text ink, wherever it appears: the
page’s heading, a Pulls row, the page’s stack menu, and a search result.
A conventional-commit prefix that starts it is regular ([Titles](#titles)). A row or
menu item is a link, so the title sets its own ink and weight, and no visited, hover,
focus, selected, or current state changes them.
A pull request’s number is bold wherever it names the pull request
([Pull Request Numbers](#pull-request-numbers)), in a row at the run’s size and in text
ink. Usernames use the same small metadata size and bold normal text ink; the repository
summary above the list is the
[navigation metadata line](../../design-system.md#navigation-metadata-line).
A row names no branches: the pull request’s page names them, head → base, as
[Merge Direction](arch-interface-git-history.md#merge-direction) sets them, and the
row’s room goes to its title.
A row’s run starts on the list’s row inset with the state icon, in the tree’s icon slot,
then the title in the text column, then, for a stack member, the stack menu’s muted dot
and its place in its stack, bold, “· 14/15”, as [Stacks](#stacks) sets the place, then
the dot and the number, “· #455”, then the dot and the author, “· jlevy”: the stack
menu’s member line’s order, the title, then the place, the number, and the author
([Authors Follow Pull Requests](#authors-follow-pull-requests)). A row not in a stack
has no place and no dot before one: the icon, the title, the number, and the author.
A dot keeps to the part before it, so a line breaks after a dot and never starts with
one; the place, the number, and the author never break, and only a word of the title
longer than the line breaks anywhere.
The run is never cut short, so it always ends with the author.
At the nav’s default width a typical title’s run takes three lines, so its row is four
with its last; a short title’s run takes two, as most do at a wider pane, and a long one
four or more. The list places each row by its measured box, so a title’s length moves no
row.
A row in no stack is flush on the list’s inset; only a stack’s members are indented,
one level in, under their stack’s row, beside its Stack Overview row, so the indent
itself says which rows are a stack’s. The changed files hang one tree level under the
state icon. The author’s name ends in an ellipsis only where the author is wider than a
line. The age never gives way: its column at the last line’s end is one width
(`--github-pulls-age-column` in the GitHub plugin’s `styles.css`), the room of the
longest compact age, “12mo”, and neither does the readiness’s column before it; where
the line has no room for the lines as well, at the narrowest panes, the lines give way
whole to an ellipsis, and the chevron, the readiness, and the age stay.
A typical row’s lines give way only at the narrowest panes, whose room the readiness’s
glyph and its gap take; `tests/dom/github-pulls-row-lines-chrome.mjs` holds the lines
whole wherever the line has their room beside the column.
The author’s avatar in a row is a tenth smaller than the shell’s `--actor-avatar-size`,
`--github-pull-row-avatar-size` in `builtin_plugins/github/styles.css`, which a stack
menu’s member and a guide’s pull request row take too, since the author is secondary to
the title it follows.
The Pulls column has no tooltips
([Tooltips Add Information](../../design-system.md#tooltips-add-information)). Stack
membership comes from one shared repository snapshot, indexed once by PR number; rows
make no stack requests, and enrichment updates retain the row and any focused
changed-file tree.

Changed files use the Files tree’s row height, indent, chevron, and inline change stats.
A one-letter change badge replaces the file icon.
A folder chain is one row, and every folder row ends with the line counts of the files
under it, rolled up, open or closed, as in a diff’s
[Diff summary](arch-plugin-diff-interface.md#diff-summary), which draws its tree on the
same model. Up, Down, J, and K move through the visible rows, with one Tab anchor per
file tree. A file step calls the diff’s public jump API; a held key replaces the address
once it stops, while Enter and a click push it.
A hand-scrolled diff reports its current file through the same public page handle, so
the tree follows without moving the address.
Only the active PR’s file carries the page-selection mark.
Leaving a PR clears that mark while preserving its reader-expanded tree and roving
keyboard anchor. Repeated notices for the same page retain the observed diff file;
explicit file addresses remain selected while their jump is temporarily unavailable.

Expanding a row shows its changed files.
A tree waits up to `FILES_OPEN_HOLD_MS` for the cached list before it paints open, so a
cached list opens in one step at its height; past that, it shows its loading line,
“Listing changed files…” with the shared delayed spinner, until the files arrive, and
draws its first rows whenever they come.
Once rows are drawn, every later page, refreshed file list, emptied list, or unavailable
state updates the tree automatically in place
([Automatic Live Updates](../../design-system.md#automatic-live-updates)).
`pull-files-view.js` wraps row-window updates in the SDK’s `preserveScrollAnchor` so
growing or shrinking a tree above the reader’s scroll position never shifts the visible
rows, and marks newly arrived or stat-changed rows with `highlightChange`.
`test_a_tree_opens_once_and_updates_automatically` holds the opening and live-update
invariants.

The tree draws a viewport window, keeping its focused anchor mounted.
Counts name the files fetched and say when the list is partial or capped; the rows do
not depend on hydrated diff documents.
The measured expansion and overscan choices are beside `AUTO_EXPAND_FILES` and
`FILE_ROWS_OVERSCAN` in the GitHub plugin.

The tab also has ready, behind the reader, the comparison of each pull request it is
likely to open next, so its page draws the
[Diff summary](arch-plugin-diff-interface.md#diff-summary) at once: the open pull
request, the two rows the pointer or focus last rested on, the open pull request’s
neighbours in its stacks, which Control-N and Control-P reach, and the rows above and
below the one that takes Tab, at most `WARM_COMPARISONS` an ask
(`createComparisonWarmer` in `builtin_plugins/github/comparison-prefetch.js`). They are
read one at a time when the browser is idle and only once no page is reading one, each a
record from the cache and a comparison from the repository store, with no GitHub request
and no rendered Markdown, at most `WARM_PER_HOUR` an hour, each counted before its
record is read. A comparison already kept or on its way is not asked for again, and no
outcome is looked up again within the record’s freshness window: a record that names no
comparison, a refusal, and an answer too large to keep included.
The tab warms only while it is shown, visible, and online; hidden, parked, or offline,
it empties the queue.
A warm’s record read is not a view, so it adds nothing to the records the server’s
prefetch lane refreshes after a scan.
Its cost is beside the constants.
`tests/dom/github-pulls-files-prefetch-behavior.js` holds which pull requests the tab
names, and `tests/dom/github-pull-prefetch-session.js` what the warmer reads.

### Pull Request Status Vocabulary

Every mark that says something about a pull request’s status speaks one vocabulary: its
state, its readiness verdict, each row of its Merge status, and each of its checks.
A reader learns it once, in the Pulls tab or on the page, and reads it the same
everywhere.

- **One glyph for each meaning.** Two meanings never share a glyph, and one meaning is
  never drawn two ways.
- **The full-size chip is the glyph and its label; the compact form is the glyph
  alone.** The compact form is an abbreviation of the chip, never another code: a Pulls
  row’s column, a stack member’s cell, and the header’s narrow form draw the same glyph
  the chip leads with, through the same function (`shape` in
  `builtin_plugins/github/pull-readiness.js`).
- **Checks are circles.** A check’s mark is a circle with a mark inside, as GitHub draws
  a check run’s, and a verdict about the checks takes the same circle.
  Every other requirement has a shape of its own, so a circle with a mark inside always
  means the checks; the empty, dashed circle is an answer GitHub has not given yet, as
  its empty circle is a run that has not started.
- **A mark’s color is its tone alone**, Primer’s functional role for the meaning, which
  the server gives each verdict and each requirement and the module each check.

#### GitHub’s Vocabulary

GitHub is the reference, and the vocabulary departs from it only where the rules above
require. What GitHub draws, read on 2026-11-26:

- **Color roles.** Primer gives each meaning a functional role
  ([color roles](https://primer.style/foundations/color/overview)): success, attention
  for warnings and what waits (“queued PRs and tests in progress”), danger for errors,
  done for merged, neutral, and severe, “high-priority warnings, more urgent than
  attention”
  ([Primer’s semantic key](https://unpkg.com/@primer/primitives@11.10.0/DESIGN_TOKENS_SPEC.md),
  [its theme values](https://unpkg.com/@primer/primitives@11.10.0/dist/css/functional/themes/light.css)).
- **State labels.** Primer React’s
  [`StateLabel`](https://primer.style/product/components/state-label) draws open with
  `git-pull-request` in open (success), draft with `git-pull-request-draft` in neutral,
  merged with `git-merge` in done, closed with `git-pull-request-closed` in closed
  (danger), and queued with `git-merge-queue` in attention.
- **Checks.** A check run is a circle with a mark: `check-circle-fill` in success when
  it passed, `x-circle-fill` in danger when it failed, a ringed dot in attention while
  it runs, and an empty circle while it waits
  ([the workflow graph](https://docs.github.com/en/actions/how-tos/monitor-workflows/use-the-visualization-graph));
  a skipped run is `skip`, a slashed circle, and a cancelled one `stop`, both neutral
  ([Octicons](https://primer.style/octicons/)), and a stale one `issue-reopened`
  ([checks](https://docs.github.com/en/rest/guides/using-the-rest-api-to-interact-with-checks)).
  The commit list and the pull request list draw a head’s rollup as a bare `check` in
  success, `x` in danger, or `dot-fill` in attention
  ([status checks](https://docs.github.com/en/pull-requests/reference/status-checks)).
- **The merge box.** Each row leads with a filled circle: all checks passed, a check in
  success, and review required, an `x` in danger
  ([auto-merge](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/automatically-merging-a-pull-request));
  conflicts
  ([resolving a conflict](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/resolving-a-merge-conflict-on-github))
  and an out-of-date branch
  ([keeping a branch in sync](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/keeping-your-pull-request-in-sync-with-the-base-branch))
  both an `alert` triangle in neutral gray; and queued, `git-merge-queue` in attention
  with an attention ring
  ([the merge queue](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue)).
  The merge button is success green when the pull request can merge.
- **Reviews.** A reviewer who requested changes is a `file-diff` in danger
  ([requesting a review](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/requesting-a-pull-request-review)),
  and an approval a `check` in success.
- **The command line.** `gh pr checks` marks a check passing, failing, pending, or
  skipped and cancelled with a green `✓`, a red `X`, a yellow `*`, or a muted `-`, and
  `gh pr status` prints review required, not up to date, and an unknown mergeability in
  yellow
  ([the readiness plan](../specs/active/plan-2026-11-26-pull-request-merge-readiness.md#how-github-classifies-each-state)).

The drawings are Lucide’s, the app’s icon source
([Icon Catalog](../../design-system-icons.md)), so where GitHub’s mark is an Octicon the
vocabulary takes Lucide’s drawing of the same shape: `circle-check`, `circle-x`,
`circle-slash`, `file-diff`, and the state glyphs.
Lucide has no `git-merge-queue`, no filled circles, and no ringed dot that is not
already the app’s mark for an issue (`circle-dot`); the rows below say what stands in
for each.

#### The Vocabulary

`VERDICT_GLYPHS`, `MET_GLYPHS`, `REQUIREMENT_VERDICTS`, and `CHECK_GLYPHS` in
`pull-readiness.js` hold the glyphs, `requirement_tone` in `pull_readiness.py` the
tones, and `pullStateIcon` in `pull-state.js` the states’ glyphs.
A requirement’s row draws the glyph of the verdict it heads at its status, and a check
that passed, failed, or is pending draws the checks requirement’s glyph at met, unmet,
or waiting, so each pair below is one meaning by construction.
The full form is a chip unless the row says otherwise: the header’s chip, the Merge
status section’s chip for its verdict, a requirement’s row, or a check’s row.
The compact form is the glyph alone: a Pulls row’s readiness column, a stack member’s
cell, and the header’s narrow form.
A draft with no other blockers explains in Merge status and the header tooltip that it
must be marked ready for review on GitHub before merging.
The state’s badge is the one chip without its glyph, because the state’s glyph leads the
title on the line above it, at the title’s size: the header draws the state’s glyph
once, as GitHub’s header does in its state label, and a second copy in the badge would
take another glyph and its gap from the ages in the row’s narrowest case, the 18 px the
readiness chip’s glyph measured in Chrome ([Layout](#layout)).

| Meaning | Verdict, requirement, or bucket | Label | Glyph | Tone | Full form | Compact form | GitHub | Departure |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Open | the `open` state | Open | Lucide `git-pull-request` | `--github-pull-open` | The state’s badge, after the title’s glyph | A Pulls row’s and a member’s state icon, the title’s glyph | `StateLabel` open | None |
| Draft | the `draft` state | Draft | Lucide `git-pull-request-draft` | `--github-pull-draft` | As open | As open | `StateLabel` draft | None |
| Merged | the `merged` state | Merged | Lucide `git-merge` | `--github-pull-merged` | As open | As open | `StateLabel` merged | None |
| Closed | the `closed` state | Closed | Lucide `git-pull-request-closed` | `--github-pull-closed` | As open | As open | `StateLabel` closed | None |
| GitHub reports no pending merge requirements | `ready`, `ready_for_review` | Ready to merge, No other blockers on a draft | Lucide `check-check` | success | Header and verdict chips | Yes | The merge button and badge, `git-merge` in success | Glyph: a circled check is a check’s, and `git-merge` is the merged state’s; every requirement checked off |
| Merge conflicts | `conflicts`; conflicts unmet | Merge conflicts; Unmet | Lucide `git-merge-conflict` | severe | Header and verdict chips, its row | Yes | `alert` in neutral | Glyph: GitHub draws an out-of-date branch with the same triangle, and a triangle reads as a warning about checks. Color: severe, so a conflict never reads as failing checks |
| No merge conflicts | conflicts met | Met | Lucide `merge` | success | Its row | No | A check in success | Glyph: a check is the checks’; the merge’s arrow, never the merged state’s glyph |
| Checks failing | `checks_failing`; checks unmet; bucket `fail` | Checks failing; Unmet; the check’s own word | Lucide `circle-x` | danger | Header and verdict chips, its row, a check’s row | Yes | `x-circle-fill` in danger | None |
| Checks pending | `checks_pending`; checks waiting; bucket `pending` | Checks pending; Waiting; the check’s own word | Lucide `clock` | attention | Header and verdict chips, its row, a check’s row | Yes | A ringed dot or `dot-fill` in attention | Glyph: Lucide’s ringed dot is an issue’s, and the clock keeps the circle |
| Checks passed | checks met; bucket `pass` | Met; the check’s own word | Lucide `circle-check` | success | Its row, a check’s row | No | `check-circle-fill` in success | None |
| Check skipped | bucket `skipping` | The check’s own word | Lucide `circle-slash` | neutral | A check’s row | No | `skip` in neutral | None |
| Check cancelled | bucket `cancel` | The check’s own word | Lucide `circle-stop` | neutral | A check’s row | No | `stop`, an octagon, in neutral | Glyph: a circle, as every check’s mark is |
| Changes requested | `changes_requested`; reviews unmet | Changes requested; Unmet | Lucide `file-diff` | danger | Header and verdict chips, its row | Yes | `file-diff` in danger | None |
| Review required | `review_required`; reviews waiting | Review required; Waiting | Lucide `eye` | attention | Header and verdict chips, its row | Yes | The merge box’s `x` in danger; `gh`’s yellow | Glyph: a circled x is a failing check’s. Tone: `gh`’s and Primer’s attention, as nothing has failed |
| Approved | reviews met | Met | Lucide `file-check` | success | Its row | No | A `check` in success | Glyph: a check is the checks’; the reviewed file, as changes requested is |
| Merging blocked by a rule | `blocked`; rules unmet | Blocked; Unmet | Lucide `shield-ban` | danger | Header and verdict chips, its row | Yes | The merge box’s “Merging is blocked” | Glyph: a protection rule’s shield, since the slashed circle is a skipped check’s |
| Queued | `queued`; queue waiting | Queued; Waiting | Lucide `list-ordered` | attention | Header and verdict chips, its row | Yes | `git-merge-queue` in attention | Glyph: Lucide has no merge queue; a numbered list |
| Leaving the queue | `queue_failing`; queue unmet | Leaving queue; Unmet | Lucide `list-x` | danger | Header and verdict chips, its row | Yes | Removed from the queue | Glyph: its own, as leaving the queue is not waiting in it |
| Not up to date | `behind`; up to date waiting | Not up to date; Waiting | Lucide `arrow-up-to-line` | attention | Header and verdict chips, its row | Yes | `alert` in neutral; `gh`’s yellow | Glyph: GitHub’s triangle is its conflicts’ too |
| GitHub has yet to report mergeability | `checking`; any requirement unknown | Mergeability pending; Unknown | Lucide `circle-dashed` | attention | Header and verdict chips, its row | Yes | “Checking for ability to merge”; `gh`’s yellow | Glyph: an empty circle, not yet decided |
| No observation for the current commit and base | `status_unavailable` | Status unavailable | Lucide `circle-question-mark` | attention | Header and verdict chips, with an explanation | Header only |  |  |

Each tone is one ink, the same for a glyph and a chip:

| Tone | Ink | Primer role | Its meanings |
| --- | --- | --- | --- |
| `success` | `--status-success-text` | success | Nothing blocks; a requirement met; a check passed |
| `attention` | `--github-pull-attention` | attention | What waits: checks pending, a review, the queue, an update, an answer |
| `severe` | `--status-warning-text` | severe | Merge conflicts |
| `danger` | `--status-error-text` | danger | Checks failing, changes requested, a rule’s block, leaving the queue |
| `neutral` | `--muted` | neutral | A check skipped or cancelled |

- **Success and danger** are the shell’s status inks, which carry GitHub’s green and
  red. The lifecycle’s `--github-pull-open` and `--github-pull-closed` stay the
  lifecycle’s, since a color has one meaning.
- **Attention** is a token of the plugin’s, Primer’s `fgColor-attention` in light with
  its hue held in dark; GitHub shows what waits, and every unknown, in yellow.
- **Severe is the shell’s warning ink.** Primer’s severe and the warning ink’s light
  value are too close to be told apart, so a token of its own would be a second token
  for one orange; a merge conflict is a high-priority warning, and a degraded result
  ([Empty and Failed Loads](../../design-system.md#empty-and-failed-loads-in-the-navigation-column))
  a warning. The comment beside the tone rules in the plugin’s `styles.css` has the
  measurements: its contrast on each ground and its distance from danger and attention.
- **Neutral** is the muted ink, as `gh pr checks` mutes a skipped or cancelled check.

`tests/test_github_pull_readiness_js.py` runs the module over every verdict,
requirement, status, tone, and bucket the server names, and holds that a chip’s glyph is
its compact glyph, that no glyph means two things, and that its copies of the server’s
vocabulary are the server’s.
`test_a_requirements_tone_is_its_statuss_but_a_conflict_is_severe` and
`test_a_verdict_always_comes_in_one_tone` in `tests/test_github_pull_readiness.py` hold
the tones, and `test_a_readinesss_color_is_its_tones_alone_and_reads_where_it_is_drawn`
that one rule for each tone colors every mark, that this table is the stylesheet’s, that
each ink reads where it is drawn in both themes, and that the four readiness tones are
`MIN_TONE_DISTANCE` apart.

### A Pull Request’s State

Four states, each with the shape GitHub gives it and a color token in GitHub’s hue:

| State | Glyph | Token | Hue |
| --- | --- | --- | --- |
| Open | Lucide `git-pull-request` | `--github-pull-open` | Green |
| Draft | Lucide `git-pull-request-draft` | `--github-pull-draft` | Gray |
| Merged | Lucide `git-merge` | `--github-pull-merged` | Purple |
| Closed | Lucide `git-pull-request-closed` | `--github-pull-closed` | Red |

The tokens are the plugin’s, in its stylesheet, as a domain’s tokens are, and each is
one color seen against two backgrounds: the hue is GitHub’s and the same in both themes.
The shapes differ. In the list, the icon’s accessible name gives the state.
On the page, the same glyph sits beside the title and the text badge below names the
state. Everything goes through `pullStateIcon` and `displayState` in
`builtin_plugins/github/pull-state.js`, so a row and its page cannot disagree: the ref
selector’s rows, in the shell, draw the same icon through the plugin’s exported
`pullStateIcon` ([The Ref Selector](../../design-system.md#the-ref-selector)).
`test_pull_state_colors_keep_their_hue_and_read_on_both_grounds` holds the hue and a
4.5:1 contrast on both grounds, because a badge sets its word in that color.

### A Pull Request’s Readiness

An open pull request’s readiness says whether it can merge and, when it cannot, what
stands in its way. The server decides it, its verdict, its tone, and its label
(`readiness` in `builtin_plugins/github/pull_readiness.py`), so every surface that shows
it and `metab` say the same.
A closed or merged pull request has no readiness, since its state is the answer, and
draws no mark.

The server decides each requirement’s tone too, its status’s, but severe for a merge
conflict (`requirement_tone`), and a verdict’s tone is the tone of the requirement that
heads it: the first, in `REQUIREMENT_ORDER`, at the worst status, success when none
stands in the way. So a verdict always comes in one tone, and its mark draws one meaning
in one color. The browser draws them in the
[status vocabulary](#pull-request-status-vocabulary), a glyph for each verdict and each
requirement, and holds no label and no tone of its own.

The module draws a readiness in two forms:

- **The glyph**, `readinessIcon`, the compact form, at the app’s one glyph size.
  It is named by default, by the label, as a state icon is; beside text that says the
  label it is hidden (`named: false`), as it is on a row, whose words say the label
  after the state ([In the Pulls Tab and on Stacks](#in-the-pulls-tab-and-on-stacks)).
- **The chip**, `readinessBadge`: the same glyph, then the label, in the outlined form
  of the state’s badge, `file-header-badge github-pull-badge`, so a state and a
  readiness side by side read as one vocabulary.
  The glyph is hidden from assistive technology, and the chip is named by its label.
  It is the app’s one glyph size, centered on the label’s capitals, the band the badge
  centers in its box (`.github-pull-badge-glyph` in the plugin’s `styles.css`).

Each carries `data-verdict`, for what reads the page, and `data-tone`, which alone sets
its color, through the one rule for each tone that colors every status mark
(`.github-pull-tone`).

Color is never the only signal: the glyph says what stands in the way, and the label,
the chip’s text or the glyph’s accessible name, says the verdict.

#### On the Pull Request Page

The page says an open pull request’s readiness twice, from the envelope’s `readiness`
(`readinessModel` in `builtin_plugins/github/pull-page.js`), and draws nothing for a
closed or merged one, or before a record or core is shown.
The server judged the verdict with the pull request in its record’s or core’s state, so
the page draws it only beside that state (`readinessForState` in `pull-readiness.js`,
which every surface that draws a verdict goes through): where it shows the list of pull
requests’ state instead, fresher than its record’s, as once the list has learned of a
merge or a draft first, it draws no badge and no Merge status section until a read
judges the state it shows.

- **The header’s chip** follows the state’s badge in the unified wrapping badges and
  labels row (`.github-pull-labels`): `[ Open ] [ Merge conflicts ] [ label1 ] …`, the
  chip leading with the conflict’s glyph.
  It is the verdict’s chip, a link to the Checks tab, which the Merge status section
  opens, and so a [clickable chip](../../design-system.md#clickable-and-static-chips):
  the pointer, the chip’s hover ground, and no underline.
  Because it sits on the wrapping chip row rather than sharing a single line with ages
  and stack chips, it always renders its full legible badge across all viewport widths
  without collapsing to an unlabeled icon.
  Its accessible name adds auto-merge’s sentence while auto-merge is on, “Checks
  pending. Auto-merge enabled (squash).”, and its tooltip, also its accessible
  description, lists the requirements that are not met, which the badge abbreviates.
  Both the state badge and the readiness badge size naturally to their own label and
  glyph with no invisible sizers stretching shorter labels.
  `SLOT_LABELS` in `pull-readiness.js` remains the module’s copy of the server’s
  readiness labels (`LABELS` in `pull_readiness.py`), checked by
  `tests/test_github_pull_readiness_js.py`, and
  `tests/dom/github-pull-header-chrome.mjs` (its `readiness` part) checks full-badge
  rendering, chip height parity, and zero overflow across viewport widths.
- **The Merge status section** opens the Checks tab: the verdict’s chip and the sentence
  of the requirement that heads it, the first at the worst status, then a row for each
  requirement and one for auto-merge while it is on.
  A row is its requirement’s chip (`requirementBadge` in `pull-readiness.js`): the glyph
  of the verdict it heads at its status, or its met glyph, then the server’s word for
  the status with a capital, in the outlined form of a check’s, in the tone the server
  gave the requirement; then the server’s sentence and its link.
  So the requirement that heads the verdict draws the header chip’s glyph, in its tone.
  The chips sit in a column as wide as the widest, so the sentences line up.
  A met requirement links nowhere.
  Checks links to the first failing or running check in the list below, by its place in
  the list, since two checks can share a name, which it brings into view and focuses;
  Reviews that asked for changes to the Conversation tab when it shows a review that
  did; and every other requirement, and Checks with no list yet, to the page on GitHub
  the server names, as a check’s action does.

`tests/dom/github-pull-page-mount-behavior.js` builds both browserlessly on the
production page, and `tests/golden/cli-ui-github-pull-readiness.tryscript.md` pins what
each says for five answers GitHub could give and beside each state the list could say;
`tests/dom/github-pull-header-chrome.mjs` holds the slot’s width in Chrome at every
header width.

#### In the Pulls Tab and on Stacks

A row that names an open pull request shows its readiness as its glyph, as a row shows
its state: the glyph in the list, the word on the page.
`row-readiness.js` reads it, from the server’s verdict on each pull request the row
draws (`GET pull-statuses`), and `stackMemberRow` in `stack-member-row.js` draws it, so
a Pulls row and a stack’s member draw one thing one way.

The readiness glyph sits immediately before the upper-right PR number aligned with the
first line of the title across the Pulls sidebar, `/pulls` overview rows, stack menu
members, and the Pulls list on Stack Overview.
An unread, closed, or merged PR keeps the glyph’s slot empty so the number stays put
when readiness arrives.
A Guided Review reference uses the wider row’s field order and has no readiness slot.

The row’s accessible name includes the verdict after the state icon.

A row is read in one request for the rows a surface draws, when the browser is idle and
behind any comparison a page is reading, from the cache alone: its slot shows no
placeholder, unlike a row’s change line, which is read as it is drawn.
Its answer is kept for the document, the server’s alone, with the head and the state it
judged and nothing of the surface that asked, so a remounted Pulls tab and a stack menu
draw what the list read in their first paint, every surface that draws a pull request
holds one answer of it, and one read settles it for all.
A verdict is drawn only beside the head and the state it judged (`readinessForState` in
`pull-readiness.js`, the page’s rule too), so a pushed row, or one marked a draft or
ready, draws none until the server judges it anew.
It is read again when the list’s ask says the scan of every open pull request’s status
started, when the ask or a read says a scan ended later than the document had heard of,
however it started (`status_scan_at`), when a pull request page reads a newer status of
its own, when the head or the state a surface draws it with moves, and, on a stack’s
member rows, which no ask reaches, once a minute at most as the menu opens or the
stack’s page polls (`ROW_READINESS_RETRY_MS`), and on the stack’s page as a member’s
record moves to a new head; at most once for each, whichever surface reads it.
`tests/golden/cli-ui-github-pulls-readiness.tryscript.md` pins what each row and member
draws and says, from the server’s recorded answers, and
`tests/dom/github-pulls-readiness-chrome.mjs` holds the column, its label’s bound, and
the inks in Chrome.

### Pull Request Numbers

A pull request’s or issue’s number, “#455”, is bold in normal text ink (`--text`) with
tabular numerals wherever it identifies the pull request or issue, at the weight of a
stack’s position, “1/6”, so the two identifiers read alike.
Never render `#N` in muted gray and never prefix `#N` in front of a row’s title: titles
lead, and list rows right-align `#N` consistently across navigation, overview, activity,
and highlight surfaces.
One token sets its weight, `--pull-number-weight` in the shell’s stylesheet, and every
surface that shows a number takes it:

| Surface | Class |
| --- | --- |
| The pull request or issue page’s title | `.github-pull-number`, upper-right aligned on line 1 beside View on GitHub |
| A Pulls nav row | `.github-pulls-number`, upper-right aligned on line 1 after the readiness glyph |
| An Issues nav row | `.github-issue-row-number`, upper-right aligned on line 1 |
| A `/pulls` or `/issues` overview wide row | `.github-pull-wide-number` / `.github-issue-wide-number`, upper-right aligned (preceded by the readiness glyph on pull requests), with `+N −M` right-aligned directly below it on pull requests |
| An Activity feed row or associated child row | `.folder-activity-entity-ref` / `.folder-activity-child-entity-ref`, upper-right aligned on feed rows and trailing on associated child rows |
| A Repository Overview Recent Activity row | `.pulse-digest-entity-ref`, trailing at the right end of the row |
| A stack menu’s member | `.github-pull-stack-member-number`, upper-right aligned on line 1 after the readiness glyph |
| A Quick Search result | `.search-palette-pull-number` |
| The ref selector, on a pull request’s head | `.source-ref-selector-pull-number`, after “Pull request:” |
| The ref selector, on a branch’s row | `.source-ref-selector-pull-number`, after the state icon |
| A guide’s pull request row | `.github-pull-stack-member-number`, as a stack menu’s member has it |
| A guide’s file of another pull request | `.github-pull-guide-reference-pull`, before the path |

A number in prose, a commit subject, or a tooltip is text, and keeps its line’s weight.
A count’s numeral, such as a heading’s tally, is not a pull request’s number and takes
its own token, `--count-numeral-weight`
([Heading Tallies](../../design-system.md#heading-tallies)). A stack’s own number, in
“Stack #286”, is part of the stack’s label, in the label register ([Stacks](#stacks)).
`test_count_summaries_bold_their_numbers_through_one_token` holds every listed selector
to `--pull-number-weight`, and `tests/dom/github-pulls-stacks-chrome.mjs` and
`tests/dom/github-pull-header-chrome.mjs` read computed weights in Chrome.

### One Order for a Pull Request’s Fields

The Pulls sidebar mirrors the Issues sidebar and the `/pulls` overview wide rows.
Row 1 places the state icon, wrapping title, and upper-right readiness glyph plus bold
PR number on line 1. Row 2 starts in the text column with the icon-only author avatar,
age, and compact comment tally (`[💬 N]` via `renderCommentTally`, shown whenever
`comments_count > 0` and hidden when zero), and right-aligns the change summary and
chevron toggle directly below `#N`.

The stack menu, the expanded Pulls list on Stack Overview, and Guided Review references
have more room. After the state icon, the middle column shows the title, stack position
when applicable, and author, while readiness (when available) and the bold PR number
anchor to the upper-right corner on line 1. All four surfaces use `stackMemberRow` in
`stack-member-row.js`.

### Unified Issue and Pull Request Presentation Across Densities

`builtin_plugins/github/entity-presentation.js` owns the canonical
`GitHubEntityDescriptor` (`describeGitHubEntity`), `pullCommentsCount`,
`pullCommentBreakdown`, `formatCommentBreakdown`, and the shared `renderCommentTally` /
`createDetailCommentAnchor` primitives so Issues and Pull Requests present one coherent
vocabulary at every density (`tests/test_github_entity_presentation.py` holds the
contract):

- **Faithful discussion comment counts (`pullCommentsCount`).** Issues report
  `comments_count` (or `record.comments.length`). Pull Requests report total discussion
  comments from loaded `PullRecord` objects as
  `issue_comments.length + review_comments.length + nonEmptyReviewBodies` (falling back
  to the catalog’s `comments_count` during core preview, and taking the larger of the
  loaded sum and catalog count when a record’s comment lists were truncated at the
  server bound). Loaded PR records include non-empty formal review summary bodies even
  when GitHub’s catalog `totalCommentsCount` omits them; empty-body wrapper `Review`
  records are never counted as raw `len(reviews)`; reviews surface strictly as semantic
  verdict indicators (`Approved`, `Changes requested`, `Review required` on `/pulls`;
  header readiness and per-reviewer verdicts in `metadata-rail.js` on `/pull/<n>`). When
  multiple GitHub discussion object types contribute to a loaded pull request’s total,
  `formatCommentBreakdown` names them in `aria-label` and `data-tip-text` (for example,
  `5 comments (2 conversation, 2 inline review, 1 review summary)`).
- **Per-density zero and label policy (`DENSITY_COMMENT_POLICY`).**
  - **Compact nav (`nav`), overview wide rows (`overview`), and event rows (`event`):**
    `showZero: false`, `verbose: false` — render the Lucide `message-square` glyph plus
    a tabular numeral (`[💬 N]`) only when `N > 0`, hidden when `N === 0`.
  - **Full detail page headers (`detail` on `/issue/<n>` and `/pull/<n>`):**
    `showZero: true`, `verbose: true` — always render `[💬 0 comments]`, `[💬 1 comment]`,
    or `[💬 N comments]` on its own dark-font `.github-pull-comments.page-header-line`
    row (`color: var(--text)`, bold `.summary-number` numeral matching `N commits`
    below) directly above `.github-pull-size` on `/pull/<n>` and directly below
    `.github-pull-labels` on `/issue/<n>`, wired as a smooth-scroll conversation anchor
    (on `/pull/<n>`, switching to the `Conversation` tab first when invoked from
    `Changes`, `Commits`, `Checks`, `Docs`, or `Guided Review`). Tier 2
    (`.github-pull-meta`) stays focused on who opened and when, and on `/pull/<n>`,
    **Browse code** sits at the right end of Tier 4 (`.github-pull-branches`).
- **Consistent row layout across nav, overview, and activity (`issues-panel.js`,
  `pulls-panel.js`, `issues-page.js`, `pulls-page.js`, `activity-view.js`, and
  `pulse-digest-rows.js`).** Every multi-line Issue and Pull Request row places the
  state or event icon and title on Row 1 with bold `#N` anchored to the upper-right
  corner (preceded by assignees on overview rows and the readiness glyph on pull
  requests), and follows one Row 2 metadata sequence: author (icon-only avatar in
  compact sidebars; avatar and name on wide rows), optional context (branches,
  milestone, review decision, sub-issues, ref chips, commit SHA, or stack chip), bare
  age (with opened/closed/updated detail in the tooltip), and `[💬 N]` comment tally when
  `N > 0`. On pull request rows (`pulls-panel.js` and `pulls-page.js`), `+N −M` (with
  its changed-files chevron toggle in the sidebar) sits lower-right directly below `#N`.
  Compact single-line rows (Overview’s `Recent Activity` and expanded Activity
  associated child rows) keep the same trailing `[Actor] [Age] [💬 N] [#N]` order.
  Sidebar updates patch `[💬 N]` in place without rebuilding the author avatar `<img>`.
- **No scroll-triggered headroom bar.** `/pull/<n>` and `/issue/<n>` keep their full
  page header without a sticky scroll context bar, matching documents, source files,
  commits, stacks, Overview, and Activity (the navigation column holds active page
  context).
- **Activity and Overview event rows (`activity-view.js` and `pulse-digest-rows.js`).**
  Issue and pull request rows on the `Activity` (`Y`) tab and Repository Overview’s
  `Recent Activity` panel follow the exact same title-first, right-aligned bold dark
  `#N` convention (`mb.titleNodes` for titles, `--pull-number-weight` in `--text` for
  `#N`) and consume `detail.comments_count` / `comment_count` (and clumped
  `IssueCommentEvent` / `PullRequestReviewCommentEvent` / non-empty
  `PullRequestReviewEvent` comment counts) using the same `messageSquare` glyph and
  zero-hidden compact `[💬 N]` cue linking straight to `#conversation` (while landed
  stack rows link directly to `/stack/<n>`), keeping formal review verdicts (`Approved`,
  `Changes requested`) as distinct Tier-1 event verbs rather than inflating comment
  counts with empty wrapper reviews.

### Authors Follow Pull Requests

The sidebar shows the avatar after the title and includes the login in the row’s
accessible name. The wider rows can show the avatar and login inline.

### Titles

A commit’s or a pull request’s title that starts with a conventional-commit prefix sets
the prefix at regular weight and the rest of the title at the title’s own weight, so in
“feat(ledger): chart strategies, range bands and Extended default” only “feat(ledger):”
is regular. The prefix is a type, an optional scope in parentheses, an optional `!`, and
the colon:

- The type is lowercase ASCII letters, as commitlint’s conventional config holds types
  to. A capitalized word before a colon, as in “Docs:” or “WIP:”, is the title’s own
  text.
- The scope is one or more characters other than parentheses, so a list such as
  `fix(ui, git):` counts, as conventional-changelog’s parser reads one, and an empty
  `()` does not.
- It counts only up to `TITLE_PREFIX_MAX_CHARS` in `static/formatters.js`, colon
  included, counted in code points, set from the prefixes of real commit subjects as
  `tests/dom/title-prefix-session.js` records: `feat(view-on-github):` counts, and a
  parenthetical sentence such as
  `note(this is how the cache and the scroller keep a row):` is part of the title.
- Whitespace and more of the title follow the colon.
  `fix:keep` and a title that ends at its colon have no prefix.

A merge commit, a `Revert "…"` title, and every title that does not match have no
prefix: the same element holds the same text, all of it at the title’s own weight.

One function splits a title, `titlePrefix` in `static/formatters.js`, and `titleNodes`
and `titleHtml` beside it draw the prefix in a `span.title-prefix`; plugins draw with
`metabrowser.titleNodes`. One rule, `.title-prefix` in the shell’s stylesheet, sets the
prefix’s weight from `--weight-normal`, so no surface sets a weight or writes markup of
its own, and the prefix keeps the title’s face, size, and ink.
The title’s element still holds the whole title, so an ellipsis, a two-line clamp, and a
tooltip that gives the whole of a title cut short all work on all of it.

| Surface | Title element | The rest |
| --- | --- | --- |
| A Pulls row | `.github-pulls-title` | Bold |
| The pull request page’s title | `.github-pull-title-text` | Bold |
| A stack menu’s member | `.github-pull-stack-member-title` | Bold |
| A Conversation commit | `.github-pull-commit-subject` | Bold |
| A Quick Search pull request | `.search-palette-label` | Bold; a match in the prefix is marked bold, as a match in a path is |
| A branch’s pull request in the ref selector | `.source-ref-selector-pull-title` | Bold |
| A Commits tab row | `.git-graph-subject` | Bold, as every title is; the row keeps its 22 px, and a long subject is cut short a little sooner |
| A commit’s page | `.git-commit-subject.page-heading` | Bold |
| A commit’s tooltip | `.git-commit-summary-compact .git-commit-subject` | Bold |

A plain-text tooltip, such as the whole of a title cut short, has no weights.
`tests/dom/title-prefix-session.js` pins the split, and
`tests/test_title_prefix_chrome.py` reads each surface’s computed weights in Chrome and
holds the one helper and the one rule in source.

### Rows

| Part | Primitive | Why |
| --- | --- | --- |
| Tab | `.tab-btn` in the nav’s `.tab-bar` | [The Tab Bar](../../design-system.md#the-tab-bar) |
| Row | The item, `.github-pulls-entry`, around its link, the run and the last line: the link’s `min-height: --ui-row-height`; one `--hover-bg` under it all, the -2px focus ring round it, and `--highlight-bg` when current, with the 2px `--highlight-bar` down the link’s edge, as on a Files row (`.tree-item`) | [One Row Contract](../../design-system.md#one-chevron-one-row-contract) |
| State icon | The tree’s icon slot, `--tree-icon-slot`, around `--icon-glyph`, on the row’s inset, in the run’s start padding, centered on its first line, so every line of the run starts in the text column past it | [One Glyph Size](../../design-system.md#one-glyph-size) |
| Readiness | The verdict glyph immediately before the upper-right PR number on line 1. The row’s accessible name includes the verdict. | [In the Pulls Tab and on Stacks](#in-the-pulls-tab-and-on-stacks) |
| Lines and chevron | The lower-right end of Row 2, `.github-pulls-change` in `.github-pulls-tail`, directly below `#N`, and one line tall whatever it holds: the [brief change line](arch-plugin-diff-interface.md#brief-change-line) of the line totals alone, or the pending placeholder (`.tally-pending` in `.mb-delayed-loading`) while it is read, then the registry’s chevron, a space’s width on; with no lines, the chevron alone; no ground or stop of its own, and hidden from assistive technology, its words describing the link: under the pointer its chevron stands on a `--border` plate in `--text` ink, the inner target’s hover inside the item’s | The toggle, the summary the chevron expands, so a click on it toggles the changed files, and a click elsewhere on the item opens it ([A Click on the Toggle’s Line Toggles](../../design-system.md#a-click-on-the-toggles-line-toggles)); a diff summary’s toggle ends with its chevron ([Diff Summary](arch-plugin-diff-interface.md#diff-summary)) |
| Title | `--nav-font-size`, `--weight-bold` in `--text`, set on the title itself; the middle column of Row 1, after the state icon and before `#N`, wrapping cleanly and never cut short (`.github-pulls-heading`) | It is the row’s identity, and a pull request’s title is bold wherever it appears, with a conventional-commit prefix regular ([Titles](#titles)) |
| Updated time | `metabrowser.ageLabel`, in its freshness ink, on Row 2 after the author avatar (and before `[💬 N]` when comments exist) with the Files tree’s age gap. The page gives the exact time | [Age](../../design-system.md#age), with no tooltip ([Tooltips Add Information](../../design-system.md#tooltips-add-information)) |
| PR number | `--nav-font-size`, text ink, bold (`--pull-number-weight`), upper-right aligned on line 1 after the readiness glyph, never breaking | Shares the title’s primary navigation size, and names the pull request ([Pull Request Numbers](#pull-request-numbers)) |
| Author | Icon-only avatar at the start of Row 2 (`.github-pulls-tail`), aligned with the title’s text column, mirroring `.github-issues-row-author`. The accessible name includes the login. | [Authors Follow Pull Requests](#authors-follow-pull-requests) |
| Stack place | `.github-pulls-place` adds the stack position to the accessible name. | [Stacks](#stacks) |
| Stack group | A row of the tree: the chevron, then “Stack #N” in the label register (`.group-heading.github-pull-stack-label`), with no icon, the stack’s size as a count summary, “· 4 pulls” ([Heading Tallies](../../design-system.md#heading-tallies)), and its age just after the count; its Stack Overview row and its pull requests one icon slot and gap in, that row’s Layers glyph and each state icon under the label’s start, and each title under “Stack Overview” | [Stack Groups in the Pulls Tab](#stack-groups-in-the-pulls-tab) |
| Open, Closed, All | `metabrowser.filterControls.groupHtml`, joined and exclusive, the tab’s toolbar in the navigation’s toolbar slot; Open is the default | Small, muted tallies show each filter’s exact catalog total. Zero is visible and unknown is distinct. See [Choosing Among Values](../../design-system.md#choosing-among-values). |
| Count | The first line of the [navigation metadata line](../../design-system.md#navigation-metadata-line). Open and All read “31 pull requests · 3 open,” and Closed reads “31 pull requests · 28 closed.” Both numbers are bold, the words are regular, and the dot is muted ([Count Summaries Bold Their Numbers](../../design-system.md#count-summaries-bold-their-numbers)). The total ellipsizes before the state tally, and the line stays one line tall | The total counts the repository, and the tally counts the selected state. Known counts stay while a new filter loads. A missing state count leaves just the total, and an unknown total reserves the line. |
| Refresh | The navigation’s Refresh, `.icon-btn`, right-aligned at the top of the navigation pane immediately left of Cloud Status (while the Metabrowser menu’s gear sits beside Info on the left), on every page and under every tab, from the first paint, so the header never moves; a circular arrow with a spinner in its place after a press ([Every Icon-Only Control Is the Same Control](../../design-system.md#every-icon-only-control-is-the-same-control)) | With Pulls in front it refreshes the list and the pull request page beside it first, then the rest of the page ([Refresh, Retry, and Reload Page](../../design-system.md#refresh-retry-and-reload-page)). The tooltip gives the time and duration of the last completed list refresh. |
| Connection | The shared operational status shows actionable copy when a load is incomplete or fails. The list reserves breathing rows during the first load and uses the Files-scan spinner when more rows arrive. | Cached rows stay visible. See [Loading States Are Shapes, Not Sentences](../../design-system.md#loading-states-are-shapes-not-sentences). |
| Progress below the rows | The delayed Files-scan mark while more results arrive. “~N pull requests fetched” when the scan has a count. | The mark clears when the filter’s last row arrives. |

A pull request is a heading row and a metadata row, one item, and two targets, because a
pane is narrower than its parts.
The state icon, wrapping title, and upper-right readiness glyph plus PR number share the
heading row aligned to line 1. Under the heading, Row 2 starts in the text column with
the author avatar, age, and comment tally, and places the diff summary and chevron
toggle at the lower-right edge directly below `#N`. A click elsewhere opens the PR. The
keyboard treats the entire item as one row.
The keys see the item as one row of the list.
The title is the link’s first shown text, so the row’s accessible name gives the state,
from the state icon’s label, and the readiness’s label after it, out of view, then the
title, stack position, author, PR number, and age in words.
It is one link, so a new tab and a copied address are the browser’s own, and all of its
text is text: GitHub’s users write it, and none of it reaches markup or a style.
A closed row is one height whatever its lines hold, so nothing moves when they arrive:
`ROW_ESTIMATE_PX` with a run of three lines, and a line shorter or taller for each line
fewer or more.
The list places each row by its measured height (`createPullsWindow`), and
a row not yet drawn at `ROW_ESTIMATE_PX` in `builtin_plugins/github/pulls-panel.js`, a
row with a run of three lines, which `tests/dom/github-pulls-row-lines-chrome.mjs` holds
the measured rows to and holds within half a line of this repository’s own rows at the
default pane.

### Pulls Live Changes

New pull requests and changed visible PR data use the
[shared highlight](../../design-system.md#live-row-arrivals).

A retained Pulls row flashes when its title, state, author, known line totals, or known
readiness changes. The selected PR marks changed header fields, description, discussion
cards, and individual check rows.
It keeps the rest of the page in its regular presentation.
`pull-live-changes.js`, loaded with the PR page, compares the content those regions
draw.

Initial snapshots, first metadata hydration, a full record replacing its preview,
identical refreshes, cache revisions, ages, and navigation or paging remounts are quiet.
An update outside the Pulls viewport is consumed without a deferred flash when the row
returns.
The browserless live-change session and the header Chrome suite’s `live-changes`
part cover classification, retained controls and layout, cleanup, and reduced motion.

PR arrival classification uses a conservative timestamp cutoff.
A machine clock ahead of GitHub can suppress the tint.
The new catalog row still appears with its regular controls and selection behavior.

See [Navigational Row Collections](../../design-system.md#navigational-row-collections)
for the rows’ keys.

### The `/pulls` Wide-Row Page

Navigating to `/pulls` mounts `mountPullsPage` (`builtin_plugins/github/pulls-page.js`),
and navigating to `/issues` mounts `mountIssuesPage`
(`builtin_plugins/github/issues-page.js`). Both pages share one list-page chrome
contract in `builtin_plugins/github/github-list-chrome.js` (`createListPageShell`,
`createListStateTabs`, two-row `mountListToolbar`, `renderListPageEmpty` onto
`.mb-object-empty`, and `renderListHeaderLine`), while both sidebar panels share
`renderListNavTotalLine` for their `.nav-metadata` total line
([Cross-Tab Visual Stability and Shared List Pages](../../design-system.md#cross-tab-visual-stability-and-shared-list-pages)).
Each page shares its sidebar tab’s live controller for unfiltered default-sort queries
(falling back to a standalone session on a direct cold load and creating a page-owned
filtered controller when search, facets, or non-default sort are active) and implements
the staged `{ ready, activate, cancelPending, dispose }` handoff lifecycle through
`static/pull-route.js` and `static/issue-route.js` so switching across tabs produces no
blank frames or redundant reloads.

Each page renders the standard `.view-header` frame (`mb.mountViewHeaderFrame`) with a
clickable `owner/repo` eyebrow crumb linking to `/view/`, sentence-case title
(`"Pull requests"` or `"Issues"`), live Open / Closed / All `.tab-btn` filters (carrying
the canonical counts so unfiltered `.view-header-line` stays non-duplicative and speaks
only for filtered matching counts or delayed refresh status), and the View on GitHub
button after the title, and mounts its rows through `mb.objects.mountList`
(`static/object-list.js`, relying on the delayed skeleton during pending loads).
Whenever `/pulls` or `/issues` holds the main pane,
`url.state === page.state === sidebar.state` holds across both surfaces: toggling
`Open`, `Closed`, or `All` in either the sidebar toolbar or `.view-header-tabs`
preserves active `?q=`, facets, sort, order, and `?density=` query parameters.
Detail pages (`/pull/<n>`, `/stack/<n>`, and `/issue/<n>`) mount the shared
`.view-header-eyebrow` breadcrumb (`detailEyebrow` in `github-ui.js`:
`[↑] owner/repo / Pull requests /` or `[↑] owner/repo / Issues /`) outside
`.github-pull-cold` so its divider rule aligns with `.app-header` on frame 0 and `U`
(`header.parent`) navigates up to the matching overview list even when the navigation
pane is hidden. Each `/pulls` wide row displays the state icon, title (`mb.titleNodes`),
pull request number, actor identity (`mb.actorIdentity`), `head → base` merge refs
(`mb.mergeRefs`), labels (lazily enriched from `GET labels` when uncolored labels
appear), updated age (`mb.ageLabel`), and reserved trailing slots for `changes`
(`mb.changeLineNodes`) and `readiness` (`readinessIcon`) facets that fill in place
without moving layout or replacing avatar DOM nodes
([Object Data Model](arch-object-model.md)).

**Under a filter the page shows a window of the saved list, read beside the list.** With
a search, a facet filter, or an order the reader chose, its rows are the server’s answer
to that query (`GET /api/plugin/github/pulls`), while the shared controller goes on
reading the list itself.
One answer speaks only for the rows saved when it was read, so
`builtin_plugins/github/filtered-pulls.js` holds two rules apart from the page:

- **When the window is read** (`createFilteredPulls`). The reader’s query, **Load
  more**, and **Retry** read it, and so does a change of the list it came from, which
  `catalogKey` in `pulls-panel.js` names: rows added or changed, the list completed, or
  every row read again for a field an earlier version’s rows lack.
  One read runs at a time, under the deadline of the list’s own reads
  (`operational-requests.js`), and what changed during one that is answered is read once
  it ends. One that fails is followed by none at once: it waits for the reader, for the
  list to move after that, or for a list that had stopped answering to answer again.
  A route that raises has failed too, though its dispatcher answers with a 200
  ([Data Hooks and Plugin Files](arch-plugin-system.md#data-hooks-and-plugin-files)).
- **What is said of it** (`describeFilteredPulls`). “No pull requests match” and a count
  of zero are said of a whole list only, and of a stale one only once nothing is
  refreshing it. Until then a window without rows is pending, as a loading list is, and a
  count of what has matched so far is a lower bound, “34+ matching pull requests”.
  Once nothing is running that would bring the rest, a sentence says what is missing:
  the pull requests not fetched yet, or the field that `unknown` names in the answer.
  Under a failure, the list’s or the window’s own, what was last loaded stands, also
  while the list is tried again and where only Cloud Status tells of the failure.
  A failure of the window’s own read is what the status says, whatever the list says of
  itself, since only its **Retry** reads the window again; where the list’s refresh
  failed too, the same press asks for it.
  It says that the pull requests last loaded are shown only where some are, or where
  none is known to match.

`tests/dom/github-filtered-pulls-session.js` runs both over random walks of a list that
grows, changes, fails, and comes back, and compares each count and sentence with what
that list holds.

## Stacks

**A native GitHub stack is named, placed, and listed one way wherever it appears:** the
pull request page’s stack button and menu, a Pulls row’s place, the Pulls tab’s stack
groups, and the stack’s own page ([The Stack Page](#the-stack-page)). The words come
from one place, `builtin_plugins/github/pull-stacks.js` (`stackLabel`, `STACK_OVERVIEW`,
`stackPosition`, `stackPositionHint`, `stackCaption` for a Pulls row’s place,
`stackGroupHint`, `stackPullsCount`, and `stackUpdatedAt` for a stack group’s row,
`wholeStackHint` for its Stack Overview row, `stackMenuOrder`, and `stackEntries` for
where the Stack Overview row goes among the members), and the look from one set of
classes in the GitHub plugin’s stylesheet on the shell’s tokens, so no surface keeps a
copy of either.

| Part | Primitive | Where |
| --- | --- | --- |
| Label, “Stack #N” | `.group-heading.github-pull-stack-label`: the shell’s [group heading](../../design-system.md#groups-in-a-menu), so the label register (`--label-color`, `--label-font-size`, `--label-font-weight`, `--label-letter-spacing`, `--label-text-transform`): gray, all caps, and tracked | The stack menu’s heading; a stack group’s row in the Pulls tab |
| Position, “2/4” | `.github-pull-stack-position`, tabular, at the pull request number’s weight (`--pull-number-weight`); on the stack button, after the Layers icon, `.github-pull-stack-icon`, at `--counterpart-icon-size` (matching View on GitHub’s `--view-header-counterpart-height` pill), and after its stack’s number when the pull request is in another stack too, “⧉300 2/2” | The stack button on the page, on line 1 in `.github-pull-title-row` beside View on GitHub; a Pulls row’s place, after its title and a muted dot, before the number, as a stack menu’s member line has it, with no icon; Activity PR rows, directly below `#N` in the trailing column as a clickable `[Layers] 1/3` pill |
| Member row | The PR state icon, wrapping middle column (title, stack position, author avatar and login), and upper-right trailing column (readiness glyph and bold PR number aligned to line 1). The current PR has `aria-current="page"` and the same highlight and bar as a Pulls row. | The stack menu and the Pulls list on Stack Overview |
| Stack Overview row | The stack’s Layers glyph, `.github-pull-stack-icon`, in normal text ink, in the state icon’s slot, and “Stack Overview” where a member’s title starts, in a member row’s gap. In the Pulls tab, `.github-pulls-whole-row`, after its words and a muted dot is the stack’s [brief change line](arch-plugin-diff-interface.md#brief-change-line) and then the registry’s chevron, the two the toggle of the stack’s changed files (`.github-pulls-whole-change`), as a pull request’s row’s last line ends | The first of a stack’s rows, above its members, in the stack menu and under an open stack in the Pulls tab; each opens the stack’s page |
| Stack group row | The registry’s chevron and the label, with no icon, the Stack Overview row under it being the stack’s own; then, after a muted dot, the stack’s size, a count summary with its number bold, “· 4 pulls” ([Heading Tallies](../../design-system.md#heading-tallies)); then the age of the stack’s newest update with the Files tree’s age gap | The Pulls tab |

- **Label.** A stack is “Stack #N”, with GitHub’s number for it, in the label register:
  the register the menu’s heading has, so the menu’s heading and a stack group’s row are
  one class, and nothing in the GitHub plugin restyles its type or ink.
  In a menu it starts on the menu’s row inset, as every group heading does; in the Pulls
  list a stack’s row starts on the list’s row inset, where every first-level row starts,
  and with no icon after its chevron its label starts where its pull requests’ state
  icons do, one tree level in.
- **Position.** A member’s place is its position counted from the stack’s base, as
  GitHub numbers it, over the stack’s size: “2/4”. A pull request in more than one stack
  shows each position, separated by a middle dot, and names every stack but its own by
  the Layers glyph and its number before its position, `.github-pull-stack-other` at the
  text’s size: “3/4 · ⧉300 2/2”, where ⧉ is the glyph.
  A number alone, “#300”, would read as the pull request number on the same row.
  Its own stack is its only stack, the one a group places it under, or else the first
  GitHub lists. On a guide’s pull request row the stack that goes without saying is the
  guide’s own, the one its pull request is in or the one it was written for, so the row
  names any other, since nothing around it says which stack a bare position counts in.
  On the page a pull request in more than one stack has a stack button for each, and
  each names its stack, “⧉286 4/4” and “⧉300 2/2”, since no button is the page’s own
  stack; two bare positions told the stacks apart only by their tips
  (`namedStackPosition` in `pull-stacks.js`). In one stack the button is the glyph and
  the bare position, “⧉3/4”.
- **Ink.** The position is in normal text ink wherever it appears: in a Pulls row’s
  place, the ink of the title it comes before, with only its dot muted, on the stack
  button, and in a member row.
  A member row is a link, so its position and title each set their own ink, and no link,
  visited, hover, focus, or current state changes them; a part that set none would take
  the link’s blue.
- **Member row.** Stack members use the shared
  [PR field order](#one-order-for-a-pull-requests-fields).
  The title, stack position, and author wrap in the middle column beside the state icon,
  while the readiness glyph and bold PR number stay together in the upper-right trailing
  column aligned with line 1. The icon is the state the page shows for its own pull
  request, and for each other member the state the Pulls list last read for it
  (`stackMemberState` in `pull-page.js`); a member the list has not reached keeps the
  icon’s slot empty. The author is the page’s own for its pull request, and for each
  other member the one the stacks route reads with its title from the repository’s
  cached list of pull requests (`authors` and `avatars` beside `titles`,
  `pull_stacks_route.py`; `stackMemberAuthor`), so a member the list does not hold has
  no author and no dot before one.
- **Stack Overview.** The menu’s first row opens the stack’s page.
  It is in a member row’s grid: the stack’s Layers glyph, in normal text ink, the ink of
  the stack page’s title glyph, in the state icon’s slot, the glyph the stack button
  shows, and “Stack Overview” at a member row’s gap from it, so its words start where
  every member’s title does.
  It had a menu item’s gap, 2px wider than a member row’s, and an empty slot, so its
  words started past the titles.
  A list’s answer forgets what was noted of a pull request it no longer holds when the
  list holds the noted state and it is not a merge, so a member the Open list left out
  once it merged or closed is not drawn open; and a page notes its own record’s state
  back over an older list’s (`noteListed` and `noteRecord` in `pull-state.js`). The menu
  reads the states again each time it opens and each time the page repaints.
  The row this replaced wrapped a long title onto lines of its own and marked the
  current member with a check before its position and its number after its title.
- **Order.** A stack’s rows are its Stack Overview row, then its members, top of the
  stack first, the order of `stackEntries` and `stackMenuOrder`: the menu’s rows and a
  stack group’s rows in the Pulls tab are one order, so the Stack Overview row is first
  in both, and one of the stack’s rows in both: its members are beside it, never under
  it.
- **Links, hover, and focus.** A member row is a link to its pull request and a menu
  item, with the menu’s hover.
  The current member is marked as the Pulls list marks its current row, `--highlight-bg`
  and the 2px `--highlight-bar`, drawn inset since a menu row has no border, and keeps
  that mark hovered or focused; focus on any member shows as the header’s link ring.
  The menu’s keys are [Keys in a Menu](../../design-system.md#keys-in-a-menu)’s: every
  way it opens, a press, Enter, Space, `↓`, or `↑`, puts focus on the current member,
  and Escape gives it back to the button.
  A stack group’s row is a row of the Pulls tree, not a link, since a press opens and
  closes it: it hovers, takes the focus ring, and takes the pointer as a pull request’s
  row does, and a press opens or closes it as a folder’s does.
- **Tips.** The position’s tip names the stack and the place: “Stack #286, position 3 of
  4”, every stack of a pull request in two, joined by semicolons.
  The stack button carries it, as its glyph and position do not name the stack, and its
  accessible name is “Navigate” before it.
  In the Pulls column, which has none
  ([Tooltips Add Information](../../design-system.md#tooltips-add-information)), the
  glyph in a row’s place has no words of its own, and the place’s accessible name names
  each stack, “Stack #300, position 2 of 2”. A stack group’s row’s accessible name says
  its size, the count its heading shows (`stackPullsCount` writes both), how many the
  list holds when that is fewer, how many of those sit under an earlier stack, and its
  age as drawn: “Stack #286, 4 pull requests, 3 in this list, 1 under Stack #290 · 2h”.
  Its Stack Overview row’s name says the stack’s change line in words once it is shown,
  as the Diff summary’s does after its file count: “Stack Overview, Stack #286: 1,234
  lines added, 567 deleted”.

### The Stack Page

**A native stack’s page, `/stack/<n>`, is a pull request’s page for the whole stack:**
the same header, tab bar, and body, made of the same parts in the same order, each part
saying of the whole stack what a pull request’s says of one pull request, with what a
stack does not have left out and nothing added but its members.
It shows the stack’s combined comparison, from the bottom member’s merge base to the top
member’s head (`GET stack`, `pull_stack.py`), and is reached from the stack menu’s Stack
Overview row. `builtin_plugins/github/stack-page.js` draws it with the pull request
page’s own builders, exported from `pull-page.js`: `pageHeaderParts`, `titleHeading`,
`stateBadge`, `agesLine`, `rowStrut`, `actorSentence`, `actionWords`,
`offlineFetchNote`, `showNote`, `labelChip`, `statusLine`, `summaryPlaceholders`, and
`holdDiff`; and `builtin_plugins/github/stack-member-row.js`, the stack menu’s builder,
draws its members.

```text
 [Layers] Stack Overview  #70                              ( [GitHub] View on GitHub | v )
 (o) maintainer wants to merge 2 commits · Last opened 2mo ago · Last update 2mo ago
 [1 Pull Draft] [1 Pull Merged] [enhancement]
 wip -> main
 #8 joined the stack.  Show the new comparison
 2 commits · 1 file changed · 741 B compressed (289 B raw diff)
 2 Pulls v
 +--------------------------------------------------------------+
 | [state] WIP: draft the next page       2/2 · #10 · maintainer |
 | [state] Say more in the guide           1/2 · #8 · maintainer |
 +--------------------------------------------------------------+
 1 A · +1 >
 DOCS   CHANGES
```

The members’ card is shown open; it is closed at first paint, as the Diff summary is.

Each part of a pull request’s page, and what the stack’s page does with it:

- **Eyebrow:** shared `.view-header-eyebrow` breadcrumb.
- **Title:** adapted. The pull request’s title heading,
  `.page-heading.github-pull-title`, with the Layers glyph in the state icon’s slot,
  since a stack has no one state, “Stack Overview” in the title’s place, and the number
  in the number’s.
- **View on GitHub:** kept.
  The shared button after the stack’s number, from `mountCounterpart`; it opens GitHub’s
  page of the whole stack, `stack/<n>`
  ([Where It Appears](../../design-system.md#where-it-appears)), not the top member’s
  pull request.
- **Who and when row (`.github-pull-meta`):** adapted.
  The pull request’s sentence (`actorSentence`), said of the stack (`stackSentence`):
  every member’s author, top first, each once and a comma between, then “wants to merge”
  or, for several, “want to merge” the commits the top contains, “maintainer, forker
  want to merge 12 commits”; once every member is merged, each one’s merger and
  “merged”, and with no merger known, as list rows alone leave it, “merged 12 commits”
  alone, crediting no one (`headerSentence`). Directly after it on the same line, when a
  member was last opened and when one was last updated, “· Last opened 3d ago · Last
  update 1h ago”, in freshness ink and told again as time passes (`pullAge`,
  `retellAges`). In a narrow pane, ages give way first, and then a sentence of several
  names gives way in its names and its action together, each name down to a pull
  request’s author’s floor (`sentenceActor`). If a member needs refreshing while
  offline, the notice names the oldest cached record’s fetch as “Offline · fetched 3d
  ago via GitHub CLI” (`offlineFetchNote`). The row ends in the stack chip’s hidden
  strut (`rowStrut`) so its height matches a pull request’s.
- **All badges and labels row (`.github-pull-labels`):** adapted.
  Unites the tally of members’ states (`stateTally`) and every union label a member
  carries, top first, each once by name (`labelChip`), on one wrapping chip row.
  Each state badge (`stateBadge`) appears in stack order—drafts, open ones, merged ones,
  then closed ones (`STACK_STATE_ORDER` in `pull-state.js`)—saying how many, “5 Pulls
  Draft”, in that state’s ink.
  A tally of all four states in a narrow row (`@container github-pull-stack-labels`)
  leaves out each badge’s noun first, “12 Merged”, so the four stay legible on one line
  and differ by words rather than ink alone (`tallyBadge`). Because every stack with
  members carries state tally badges, the row is held from first paint and stays present
  even when members carry no GitHub labels, avoiding vertical shift on landing.
- **Browse code, Refresh, and the stack chip:** dropped.
  No one branch holds a stack, the page reads the stack on its own poll, and the page is
  the stack the chip would open.
- **Branches:** kept. The merge the stack makes, the top member’s head → the stack’s
  base, in the shell’s merge refs, held a line tall until the stack’s answer names the
  head.
- **Status notices:** adapted.
  Each condition has its own [notice box](../../design-system.md#notices): a failed
  read, a quiet change note after auto-following a newer comparison (with Show earlier
  comparison when retained) or an offer of a newer comparison while the reader pinned an
  earlier one, members the top does not contain, and members being fetched or that could
  not be. An omitted pull request’s number links to its Changes.
  Retry and Show the new comparison (or Show earlier comparison) sit beside their own
  messages in a wrapping `.notice-row`, numbered in that order (`numberHeaderControls`).
  Fetching has a neutral indeterminate
  [progress bar](../../design-system.md#loading-chrome) after the quiet period; a failed
  fetch and its Retry remain visible while other members load.
  Polls keep the loading node and its quiet period.
  Pending members between attempts or while offline have a waiting notice without an
  animated bar; reconnecting waits for a fresh read before claiming activity.
  One live region announces only changed messages.
  The omission warning belongs to the comparison on screen and stays with it while a
  replacement is pending, unavailable, held, or pinned
  ([A New Comparison](#a-new-comparison)).
- **Size line:** adapted.
  The pull request’s [change size line](arch-plugin-diff-interface.md#change-size-line),
  said of the comparison drawn (`stackSizeInput`): the commits the sentence counts, the
  comparison’s files, and the comparison’s own size, “12 commits · 3 files changed · 6.5
  KB compressed (30.4 KB raw diff)”, so the size and the file count describe one diff.
  The size is measured where the comparison is built and read where the cache keeps it
  (`size`, `kept_change_size`: no Git runs for it), and only for a comparison that is
  the plain diff of its two commits: one restricted to its layers’ files, or larger than
  `MAX_SIZED_STACK_FILES` in `pull_stack.py`, leaves the bytes out, as it does the
  commits it cannot count.
- **Members:** the one part a pull request’s page lacks, built from existing components.
  A toggle, “**2** Pulls”, a
  [count summary](../../design-system.md#count-summaries-bold-their-numbers) with its
  number bold, after the size line and directly above the Diff summary, the shell’s
  summary toggle (`.summary-toggle`) as the Diff summary’s header is: its words, then
  the registry’s chevron after them
  ([One Chevron, One Row Contract](../../design-system.md#one-chevron-one-row-contract)),
  the tree rows’ hover and focus, and its words and hover ground at the summary’s edges.
  The row is there from first paint, the toggle held out of sight and empty where the
  Pulls tab does not know the stack, until the answer names its members.
  It is closed at first paint, as the Diff summary is, and opens and closes with
  [Disclosure Motion](../../design-system.md#disclosure-motion), the stack menu’s
  contents one press away.
  Under it, the stack menu’s member rows, top first, in a page card, each row inset as a
  card’s head is ([Spacing](#the-stack-pages-spacing)) and ending as the menu’s does,
  “2/4 · #455 · jlevy”, the author the shell’s actor identity with a 16 px avatar; no
  row is the page, so none takes the current-row mark.
  A member’s author is the one the stack’s answer gives it (`author` and `avatar` on
  each member of `GET stack`), its record’s or else its cached list row’s, and before
  the answer the one the stack menu draws, the stacks route’s `authors` and `avatars`. A
  reader who opened the card keeps it open across the page’s polls.
- **Diff summary:** kept.
  The header’s last line, drawn from the stack’s comparison, closed at first paint as
  every Diff summary is.
  Its rows carry the tree’s marks alone, as every Diff summary’s do; which members
  change a file is each member’s page’s to say.
  A read of it that fails leaves its row empty, and Changes’s read or Retry draws it
  again, as a pull request’s Changes does.
- **Tab bar:** adapted.
  The pull request’s tabs and keys, Guided Review (only when a member’s description
  carries the stack’s guide), Docs, and Changes; Conversation and Checks are each
  member’s, and there is no Files tab, since the Diff summary lists the files, as on a
  pull request’s page.
- **Guided Review, Docs, and Changes:** kept.
  A pull request’s tab bodies and drawings, in its columns, held out of sight until the
  first screen is ready, with the loading block under the hidden diff, and Docs’ Show
  every change when it has no documents.
  Docs or Changes that could not load say so in a pull request’s error notice, with
  Retry.
- **Body notice and the cold hold:** kept.
  A stack that cannot be shown as one comparison says so in the pull request’s body
  notice, and the page is held out of sight for the quiet period until the stack’s
  answer, as a pull request’s with no record is, since the tally, the ages, the
  sentence, and the labels come with the answer alone: an answer within the quiet period
  is the first header the reader sees.
- **Details for a late or failed read:** dropped for now.
  The page offers no Details; its failures are said in notice boxes.

Every header row but the notices is decided at first paint (`stackHeader`): the author
and ages row, the unified badges and labels row, and the branches row stand empty at
their heights until the stack’s answer fills them, the members come from the
repository’s stack snapshot before it, and the size line and the Diff summary hold the
shell’s pending placeholder until theirs, so the answer lands moving nothing under the
title. `tests/dom/github-stack-page-session.js` runs the header’s rows, from first paint
to settled, with the tally, the ages, the sentence, the note, and the labels each answer
gives; the sentence of a merged stack, of several authors, of uncounted commits, and of
no members; the size line’s input in each state; and the drawings the page asks for,
against the stack route’s recorded answers.
`tests/dom/github-stack-guide-mount-session.js` mounts the page and holds that the rows
of its first paint are its settled rows, that the page is held cold until the answer,
that the Diff summary and the members are closed, and that the members’ toggle opens,
stays open across a poll, and closes.
`tests/test_github_stack_page_chrome.py` measures in headless Chrome that, on a stack
whose members’ records are read, nothing on the page moves from the first paint the
reader sees, opening the page or its tabs, a frame held out of sight for the quiet
period not being one; that every member names its author; that the members’ toggle is
closed at first, opens its card under it with the Diff summary below, and closes again,
its words and hover ground at the Diff summary’s edges; that the tally’s badges are a
pull request’s state badges in their states’ ink; that the size line says the commits
and the files; and that View on GitHub opens the whole stack.
A stack still being fetched names its pending members in a delayed notice with a
progress bar, then removes it when they arrive.
`github-stack-status-chrome.mjs`, run by the same test module, checks the bar’s native
progress semantics and lifetime across polls, its quiet period, reduced motion, boxed
messages and action links, and wrapping in both themes at desktop and phone widths.
A member row is not measured either: the page draws it with the stack menu’s builder,
`stackMemberRow` in `stack-member-row.js`, so it is the menu’s row by construction.
The guide’s ages are a pull request’s page’s, `pullAge` in `pull-page.js`, in their
freshness ink.

#### A New Comparison

**A stack page follows new comparisons automatically through `resolveLiveComparison`**,
matching single-PR Changes (`filesAction` in `pull-page.js`). One rule decides each
answer (`answerAction` in `stack-page.js`, delegating to
`window.metabrowser.resolveLiveComparison`):

- **One that looks the same**, the same two commits and the same files with the same
  totals (`comparisonLook`), is no change: Docs, Changes, and the Diff summary are drawn
  from those alone, so the page keeps drawing the one it has while the server retains it
  (`since` / `MAX_RETAINED_STACK_PAIRS`), and adopts silently if it was evicted.
- **While a member it waits on is fetched** and the drawn pair is still retained, the
  update is held briefly with the progress bar so the page does not repaint twice
  mid-refresh.
- **Once settled (or if the drawn pair was evicted)**, the new comparison is adopted
  automatically in place, accompanied by a quiet change note naming what moved and a
  **Show earlier comparison** button when the server retained the prior pair.
- **Only when the reader explicitly clicks Show earlier comparison (`pinned: true`)**
  does `answerAction` return `"offer"` with **Show the new comparison**, keeping the
  chosen earlier comparison until the reader asks to return to the latest.

The notice says what became of each member since the comparison drawn, top first, in one
sentence (`changeText`): “#845 has 2 new commits, #843 was merged, and #848 joined the
stack.”, naming at most `CHANGES_NAMED` changes, or one fewer and a count of the rest,
“and 2 more pull requests changed”.
A member whose branch no longer holds the head drawn “was rewritten”; one that moved
where no count is known “was updated”; one whose new head the comparison drawn already
shows, its record catching up, is named nowhere; and when only the order changed, the
notice says so. The answer an unchanged-looking comparison came in becomes the one the
notice counts from, so a record that caught up while the page kept its comparison is not
named later.
The new commits, those the comparison drawn did not show, are counted by the
stack route, which the page asks `since` the comparison it draws (`moved` on
`GET stack`); the rest it reads from the two answers’ members.
The notice names no commit and no branch; a title or an author in it would take the
shared order of a pull request’s fields, and it has neither.

#### The Stack Page’s Spacing

**Every part the stack’s page shares with a pull request’s stands at the same edges with
the same padding.** No shared part sets a padding, margin, or inset of its own: each
carries the pull request page’s classes inside its `.github-pull` scope, which declares
the card inset, `--github-pull-text-inset`, and the page’s gap and rhythm, so the same
component looks the same on both pages.
The members’ rows, which only the stack’s page has, take one rule of their own,
`.github-pull-stack-members .github-pull-stack-member` in `github/styles.css`, which
insets them by that same card inset; their toggle and the tally take the rest of that
stylesheet’s stack page section.

| Part | Spacing, as on a pull request’s page |
| --- | --- |
| Header | `.page-header` in the reading column, `.page-reading-column`, at the pane’s gutter, `--content-padding-x`, with the header’s own top and bottom padding |
| Members | Under their toggle, the shell’s summary toggle, pulled left and padded back in as the Diff summary’s header is (`--summary-toggle-pull`), so the two toggles’ words start at one edge and their hover grounds at another; on the page’s ground with no card or border, as the Diff summary’s files under its toggle are (the bordered card is the stack popover menu’s alone); each row the stack menu’s, at the menu’s height and size, inset by `--github-pull-text-inset` where the menu insets it by `--menu-row-inset` |
| Tab bar | In the reading column, its first tab on the header’s content edge |
| Body | `.github-pull-body`’s padding and gap; in the reading column on Guided Review, for a notice, and before anything is drawn, and across the pane on Docs and Changes, so a diff has room for Split (`bodyInColumn` in `stack-page.js`, as `diffTab` decides it in `pull-page.js`) |
| Guided Review | `guided-review.js`’s step list and step card ([Guided Review](#guided-review)), their heads, a step’s note, and its references inset by `--github-pull-text-inset` |
| Notices | `.notice.github-pull-notice`, in the header, body, or diff’s host; action buttons beside their own message in `.notice-row` |

The stack’s page before it was rebuilt as a pull request’s was outside the
`.github-pull` scope, so every part that reads the card inset had none: Guided Review’s
heads, a step’s note, and its references stood on their card’s border, and its header
and body sat inside a second gutter, 24 px in from a pull request’s. The rebuilt page,
until its body took a pull request’s columns, set Guided Review across the whole pane,
its cards 233.75 px wider than a pull request’s in a 1280 px window with the navigation
pane shown (Chrome 152, 2026-11-25). `tests/dom/github-stack-page-layout-chrome.mjs`,
which `tests/test_github_stack_page_chrome.py` runs on the stand-in with guides,
measures each shared part against a pull request’s, its edges, padding, border, and
ground within that module’s `NEAR`, in both schemes at a desktop width and a phone’s, on
each tab loaded and after the reader switches tabs in place; a part a pull request’s
page pads cannot lose its padding on the stack’s. It holds the members’ card to the step
list’s border and ground, and each member’s state icon to the badge’s edge, measured in
the card’s closed body, whose boxes are laid out as when it is open.
`tests/dom/github-stack-page-session.js` runs which column the body takes in each state.

### Stack Groups in the Pulls Tab

**The Pulls tab always groups by stack** once the repository’s stacks are known; there
is no option to turn it off, because a Group by stack chip, worded or a glyph alone, did
not fit the Pulls toolbar beside the Show group and Refresh at the default pane width,
when Refresh stood in that toolbar.

- **Rows.** Each stack with a pull request in the list has a row, open by default, and
  under it, one tree level in, its Stack Overview row and then the stack’s pull requests
  that the list holds, in the stack’s order, the stack menu’s (`stackEntries`): all
  siblings, at one level.
  No pull request is ever under the Stack Overview row.
  Each pull request keeps its own change line and changed files, a level further in, and
  the Stack Overview row has the stack’s, in the same place.
- **Heading.** A stack’s row is its chevron, its label, the stack’s size, and its age:
  “Stack #286 · 4 pulls” followed by “2h”. It draws no Layers icon: its Stack Overview
  row carries the stack’s. The size is how many pull requests the stack has
  (`stackPullsCount`), not how many the list holds, so it is the stack’s own figure
  under every filter, and it shows whether the stack is open or closed.
  It is a count summary
  ([Count Summaries Bold Their Numbers](../../design-system.md#count-summaries-bold-their-numbers)):
  the number bold in the text’s ink and “pulls” regular, “1 pull” for a stack of one,
  after a muted dot. The accessible name says the same count first, in words, and then
  how many the list holds when that is fewer.
  The age uses the most recent known update of any member, including members outside the
  current filter. GitHub updates this time on pushes, reviews, comments, and changes to a
  pull request’s state, base, or title.
  The age follows the count with the same gap used for ages in the Files tree.
- **Order by activity.** Open, Closed, and All show the newest updates first.
  Stacks use their most recent member update and share the same order as standalone pull
  requests. When a stack ranks within the visible window, it can use a member from
  further down the current filter to represent it.
  If a higher-ranked stack holds that member, the next available member can represent
  the later stack.
- **Shared membership.** A pull request in two stacks sits once, under the first of them
  by the snapshot’s activity, with equal times keeping GitHub’s stack order.
  Its place names the other.
  A list update can move the headings before the next stack snapshot assigns their
  shared members again.
  A later stack’s row’s accessible name still counts it among the pull requests the list
  holds and says where it sits.
  A stack all of whose listed pull requests sit under earlier stacks has no row; their
  places name it.
- **Unknown stacks.** Stacks are optional and arrive on their own; nothing waits for
  them. Until a snapshot is known for the list’s own GitHub account, while none of the
  list’s pull requests is in a stack, or when the stacks cannot be read, the list stays
  flat: the rows and the pull request page say nothing of stacks either.
  A snapshot kept through a failed or expired refresh still groups, as the places and
  the stack menu still show it.
- **Stack Overview.** The first row under an open stack, one level in, is its Stack
  Overview row, a link to the stack’s own page, `/stack/<n>`
  ([The Stack Page](#the-stack-page)), as the stack menu’s first row is.
  It is one line in a member’s row grid: the stack’s Layers glyph, in normal text ink,
  in the state icon’s slot; then “Stack Overview” at the tree’s icon gap from it, where
  the members’ titles start; then, after a muted dot, the stack’s change line; then the
  registry’s chevron, after the summary it expands, exactly as a pull request’s row’s
  last line ends with its change line and its chevron.
  It is the one row of a stack that carries the glyph: the stack’s row above it has
  none, so a stack reads as its label, then the row that opens it whole, then its pull
  requests beside that row.
  It is one of the stack’s set, so the rows’ places count it (“1/4” under a stack of
  three), and a closed stack hides it with its pull requests.
  While the address is the stack’s page, it is the current row, with a pull request’s
  current-row mark, `--highlight-bg` and the 2px `--highlight-bar`; a key or a press
  that opens a pull request takes the mark from it at once, before the address follows,
  so one row holds it.
  It is shown as a current pull request’s row is: an address that names the stack’s page
  opens the stack if the reader closed it and scrolls the row into view, or, where the
  list does not draw the row yet, as before the stacks are known, once it does
  (`setCurrent`’s `stack`, `pullAddress` in `pulls-nav.js`).
- **The whole stack’s files.** The Stack Overview row’s change line and the chevron
  after it are one toggle, a pull request’s row’s own (`.github-pulls-change`): the
  pointer’s target, with the chevron’s hover plate, hidden from assistive technology,
  its state the row’s `aria-expanded`. A press on it opens or closes the whole stack’s
  changed files under the row, one level in, as a pull request’s change line opens that
  pull request’s, and opens no page, though it is in the row’s link; a press anywhere
  else on the row opens the stack’s page.
  Closed by default, as a pull request’s files are.
  That is the only thing the row expands: no pull request is ever under it, and its
  toggle hides none. The files are the stack’s combined ones, the list the stack’s page
  shows in its [Diff summary](arch-plugin-diff-interface.md#diff-summary): the same two
  reads, the stack and then its comparison through the diff view, whose own rows of that
  comparison they are (`builtin_plugins/github/stack-files.js`, `summaryRows`), in the
  one tree a pull request’s files are drawn with (`pull-files-tree.js`,
  `pull-files-view.js`), so they are the same files in the same order, with the same
  rows, folders, keys, loading line, and notices.
  Nothing is read until a reader opens them, as a pull request’s list is read when its
  row opens, and the diff view’s assets load then, on demand, never as the list mounts.
  A file’s row opens the stack’s Changes at that file.
  A stack whose pull requests are not all fetched has no comparison yet: the tree asks
  for each one, as the stack’s page does, and holds its loading line until it is there;
  one that cannot be shown as one comparison says so, with Retry.
  The change line counts each member’s own lines summed (**Change line**, below), and
  the files are the combined comparison’s, as on the stack’s page, so a line two layers
  change is counted twice in the line and once in the file’s own count.
  Where the row has no room for the change line, the toggle goes with it, whole; Space
  and Right still open the files.
- **Keys.** A stack’s row is a row of the tree, as a folder is: `J` and `K` stop on it
  and open nothing; Enter and Space open or close it; Right opens it, or goes to its
  first row, the Stack Overview row; Left closes it, or returns to it from a row inside
  it. `J` from an open stack’s row goes to its Stack Overview row first, then its pull
  requests. The Stack Overview row’s keys are a pull request’s row’s: `J` and `K` stop on
  it and open the stack’s page, and Enter and a press open it; Space opens or closes the
  stack’s changed files in place; Right opens them, or, open, goes to the first; Left
  closes them, or, closed, goes to the stack’s row.
  Left on a pull request in a stack, its files closed, goes to the stack’s row.
  An address that names a pull request in a stack the reader closed reveals it by
  opening the stack. The same holds for a row that arrives after its address was named,
  when the list moved to a filter that holds it or read the window it is in: every
  reveal unfolds in one place (`unfoldOver`). Only an address that names the pull
  request unfolds: the tab shown again, a landing that keeps the list’s place, and a
  filter picked ask for the list, not the item, and leave a stack the reader closed as
  it is. A grouped list’s Tab stop, until the reader moves it, is its first row.
- **Scroll.** A grouping that arrives at the top of the list keeps the top, so its first
  stack’s row shows; elsewhere the row the reader is reading keeps its place, and a
  stack’s row can be that row, so opening one keeps its header still.
  A row a reveal scrolled to stays the row being read until the reader scrolls, at the
  top too: stacks that arrive after the list’s first window regroup the list around it,
  as far as the list’s top allows, rather than around the first row in view, which moved
  the revealed row out of view.
  It stays so across a trip to another tab, as the Pulls tab’s button brings the list
  back where the reader left it: stacks that arrive while the reader is away, or just
  after the return, regroup the list around it too.
- **Read ahead.** An open reads ahead the pull requests a key reaches next as drawn, a
  stack’s row and a Stack Overview row passed over, and the first pull requests drawn.
- **Change line.** A stack’s Stack Overview row shows the lines of the stack’s combined
  change as its [brief change line](arch-plugin-diff-interface.md#brief-change-line) of
  its line totals alone, after its words and a muted dot: “Stack Overview · +1,234
  −567”, a total of zero left out as a row’s is.
  The line was the stack’s heading’s until the heading took the stack’s size and age: it
  says what the whole stack changes, on the row that opens the whole stack.
  A stack is the accumulation of its pull requests, merged or open, so its change is
  theirs: each member’s own changed files, the list its expanded row shows, bottom
  first, every file once with a status composed from what the members did to it (removed
  if the last one removed it, else added if the first one added it, else renamed or
  modified), and every member’s lines summed (`pull_change_sums.py`). The server
  accumulates them from the cache (`GET stack-change`); it never asks GitHub, fetches,
  or runs Git. Some totals are estimates because a member’s list could not count lines
  for a file. The tooltip gives the estimated totals and the accessible name says
  “estimated”. The compact line gives its space to the counts.
  The line and its chevron are one unit that never wraps, laid out as a pull request’s
  row’s lines and chevron are (`.github-pulls-change`). The chevron follows the line.
  Where the row has no room for the counts, an ellipsis stands in for them while “Stack
  Overview” and the chevron stay.
  It is read for the stacks the list draws, one at a time when the browser is idle,
  within the lines’ own hourly cap, apart from the comparison warms’, and read again
  never on a timer but when what it is made of may have changed: when a member moves or
  the members change, as the list’s rows report them, a member the list holds no row of
  taken as unchanged; when a member’s list arrives or is refreshed, as the prefetch or a
  row’s own read sees it; and, silently, while its answer names members not yet settled,
  a list missing or one its row would refresh, a minute on and less often each time.
  The prefetch asks for those members’ lists after the reader’s own rows, in a few
  places kept for them, so a closed stack’s line fills in too.
  The answer is kept for the document under its stack and its revision, so a row drawn
  again has it in its first paint, and a line stays shown while its stack is read again
  and when that read fails (`builtin_plugins/github/stack-lines.js`). It is read for a
  stack whose heading is drawn, open or closed, so a stack that opens later has its line
  in the paint that draws its Stack Overview row.
  While its stack’s first read is on its way, the row holds the shell’s pending
  placeholder where the line will be, after the quiet period, and its accessible name
  says “change pending”, in the filter chips’ words; a row whose read is queued behind
  another’s does not wait.
  A stack whose change cannot be had yet, a member whose changed files are not cached,
  shows neither, and a read again of it, or of a stack still settling, shows no
  placeholder, so its row never pulses and goes blank twice.
  The line follows the row’s words, and the chevron follows the line, so the line
  arrives and moves the chevron alone, as a pull request’s does.
  The row stays one line at every pane width: its words are never cut for the line, and
  where the totals have no room, never cut short with an ellipsis, the whole line goes,
  and its chevron with it.

`tests/dom/github-pulls-stack-groups-session.js` runs the grouping, the keys, and what
an open reads ahead against the production code on the server’s recorded answers, and
mounts the panel and the page’s stack menu to hold the tree’s roles, levels, places,
expansion, and order: each open stack’s Stack Overview row first among its rows, which a
key or a press opens and an address of the stack’s page marks, its members beside it at
one level, its change line and chevron the toggle of the stack’s files, which Space,
Right, Left, and a press open and close with no pull request hidden and no page opened,
an address that names a member opening a stack the reader closed, the heading’s time the
newest of its listed members’, and its accessible name saying the count it shows.
`tests/dom/github-pulls-stack-files-session.js` runs the stack’s list of files against
the production tree on the `stack` route’s recorded answers, with the diff view’s own
`summaryRows` on the recorded comparison: what each read asks for, that a comparison is
read once, and what a pending stack and one that is no single comparison show.
`tests/test_github_stack_page_chrome.py` holds in headless Chrome that the row is the
current row and in view on the stack’s page, that a press on it and `J` onto it from the
stack’s row open the page, and that a press on its change line lists under it the files
the page’s Diff summary lists, the same rows in the same order.
`tests/dom/github-pulls-stack-lines-session.js` runs what each stack shows of its change
line, and when it is read, against the production code on the route’s recorded answers,
and mounts the panel to print a Stack Overview row waiting, with its line, with none,
and with estimated totals.
Each stack’s heading stays the same through every step.
`tests/test_github_pulls_stack_lines_chrome.py` measures in headless Chrome, at every
width down to the pane’s minimum in both themes, that nothing in a Stack Overview row
but its chevron, which follows the line, or in its stack’s row moves when the line
arrives, that each stays one line with its first part whole and the line whole or out of
view, never cut short, and that the line’s inks and weights are the component’s.
`tests/test_github_pulls_stacks_chrome.py` measures the same design in headless Chrome
against a running server with two native stacks: the shared label tokens, a stack’s row
that shows its label, its size, and its age, with the count in its accessible name,
where rows start, hover and focus, the toolbar’s fit, real keys and presses, a row’s
toggle among them, the scroll, a pull request’s row with the state icon centered on its
heading’s first line, readiness and `#N` anchored upper-right on line 1, and Row 2
showing `[Avatar] [Age] ([💬 N])` on the left with `[+N −M ▾]` lower-right below `#N`, a
member’s place and dot after its title and its missing icon, and the menu’s order and
ink, each member’s author after its stack position in the wrapping middle column (on its
baseline and cut short at a third of the line for GitHub’s longest login) with readiness
and `#N` anchored upper-right on line 1, and the menu’s Stack Overview row’s glyph and
words where the members’ icons and titles start.
`tests/dom/github-pull-header-chrome.mjs` lays out members’ rows at every width down to
the pane’s minimum and holds that a place sits after the title with its dot before it,
and the row stays inside its pane with nothing scrolling sideways; that one stack’s
place shows whole; that every line of the heading starts in the text column, the icon
centered on line 1 with `#N` upper-right on line 1, and Row 2 sits under it with
`[Avatar] [Age]` in the text column and the diff toggle lower-right below `#N`.
`tests/dom/github-pulls-row-lines-session.js` runs what each row’s heading and Row 2
show, when it is read, and what a press and each key do, against the production code on
the summary route’s recorded answers, and `tests/test_github_pulls_row_lines_chrome.py`
measures in headless Chrome, at every width down to the pane’s minimum in both themes,
that nothing in a row moves when its lines arrive, that every line of its heading starts
in the text column with `#N` upper-right on line 1, that Row 2 shows `[Avatar] [Age]` on
the left with the lines and chevron aligned lower-right (and stays inside the 180 px
minimum pane even on an indented stack member with a comment tally), that its inks and
weights are the component’s, and that a press, Right, and Left keep the row in place.
`tests/test_github_stack_design.py` holds the source to one label class and one place
for every stack word.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
