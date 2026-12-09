# Agents Plugin Architecture

**Status:** Implemented.
The built-in `agents` plugin provides the Agents overview, the session list, and session
views for recognized logs.
The [Agents plugin reference](../../reference-plugin-agents.md) lists supported inputs
and user-visible behavior.

Shared controls, typography, and interaction rules are in the
[Design System](../../design-system.md).

## The Agents Views

The agents plugin’s home, session list, and Session view (`builtin_plugins/agents/`) are
built from the shell’s parts, and add only what a session needs.
The page’s title is `.page-heading`, a section’s title is `.section-heading` over its
rule, a statistic’s label and a table’s headers are labels, and a status is the shell’s
badge. Color is an event’s kind or a tool’s family, nothing else: an agent is a label,
bold, never a color.

The overview shows
[inline progress](../../design-system.md#loading-states-are-shapes-not-sentences) as it
reads session history to fill in details such as turn and event counts.
The checked count includes sessions whose details could not be read.

### Session Rows

The home’s **Active sessions** and **Latest sessions** share two-line rows
(`sessionRowsHtml` in `session-rows.js`), in the manner of
[The Pulls Tab](arch-plugin-github-interface.md#the-pulls-tab)’s rows.
The session title leads, with the provider in muted ink and the age at the end in
tabular numerals. A row with a session file is one entity link, with the shared hover
ground and focus treatment.
The Sessions table gives the title and provider its first two columns, and a plain click
on the row opens the title link’s destination.
The second line is muted: a status badge where the list has one, the project, then the
model, parted by the design’s separator
([Count Summaries Bold Their Numbers](../../design-system.md#count-summaries-bold-their-numbers)).
The title and the project are cut short with an ellipsis, the project first, and the
model keeps its words unless it alone runs past its cap (`.agents-row-model`’s
`max-inline-size` in `agents-views.css`), so a long path never pushes the age onto a
line of its own, and a row is two lines whatever it holds.
A row whose second line has nothing to say keeps the line’s height, so the rows of a
list stand at one height.
`tests/dom/agents-views-chrome.mjs` holds that the age stays at the end of the first
line and the row keeps its height under a long title and a long path.
Active sessions lists every row returned by the same bounded discovery that produces its
count. The rows scroll with the page and grow below the charts, where new sessions can
arrive without moving the charts above.

Recognized session links choose Session at the source file’s address.
Session opens Conversation when its underlying log or history index is readable and
loads normalized Events when requested or when the conversation source is unavailable.
A Conversation record’s source action opens its retained object in the shared structured
Tree.

An agent’s line on the home, “Claude Code · 2,202 sessions, 6.2 GB”, is a count summary:
the dot is the design’s separator, the figures are bold, and the served folder’s own
home names no path, so none is shown.

### Session Links

A session’s title is a link to its file, in every view that draws one, with the
treatment of the [Link row](arch-plugin-github-interface.md#chrome): `--link` at rest
and once visited, no underline at rest, an underline on hover, and the focus ring with
the outset offset (`a.agents-session-link`). A session with no file is plain muted text
with the same class on a `<span>`. `tests/dom/agents-views-chrome.mjs` reads every
anchor the three views render, in both themes.

### The Session List’s Table

Its columns (`COLUMNS` in `session-rows.js`) are wider than a normal pane, so the table
scrolls inside its own wrap, as a wide table does elsewhere
([Reading Width](../../design-system.md#reading-width)), and the wrap is a keyboard stop
(`tabindex="0"`, a region named “Sessions”) with the one focus ring, so a reader without
a pointer reaches every column too.
The cells that can run long, the title, the project, and the model, are capped and cut
with an ellipsis, the whole value in a tooltip, so a long model list never pushes the
columns after it out of reach.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
