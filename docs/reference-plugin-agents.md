# Agent Sessions and Logs

Metabrowser reads local session records and transcripts to show what a coding agent did.
The session catalog summarizes runs across Claude Code and Codex homes.
Open a session’s transcript to inspect its events, tool calls, and errors.
The [Agent Session Interface](project/architecture/arch-plugin-agents.md) describes the
shared views.

## Browsing Agent History

The built-in [Agent Session Browser](plugin-sdk-reference.md#built-in-agent-support)
browses the sessions in a Claude Code or Codex home read-only.
A home is `~/.claude` or `~/.codex`, and serving a folder that holds either, such as
`~`, reaches both:

```shell
metab ~/.claude
metab ~/.codex
metab ~
```

A folder that is, or holds, a home opens on its **Agents** page, with **Sessions**
beside it. Any other folder keeps its Overview.

- **Agents:** one page for each home and the two together.
  It shows how many sessions there are, how many show signs of activity, and the size on
  disk; the sessions started per day, and a histogram of session sizes.
  **Active sessions** uses live provider signals.
  The Active count follows the same poll.
  Claude Code sessions qualify while their registered process is alive.
  Codex threads qualify when the desktop records a fresh active turn or when the thread
  was updated in the last two minutes.
  **Recent sessions** shows the newest sessions absent from Active sessions.
  Both lists separate human-started work from subagents, reviews, and other automation.
  Sessions with an unconfirmed origin appear under that label in the right column.
  Section headings use the Files Overview disclosure controls and start expanded.
  On first load the plugin discovers sessions, then reads local records to fill in
  details such as turn counts and status.
  It reuses cached results when the source is unchanged.
  The progress count tracks how many sessions have been checked.
  While the page is in front, the live strip asks again every few seconds
  (`LIVE_POLL_MS` in `poller.js`), and nothing is asked once you leave it or hide the
  tab.
- **Sessions:** the list, with the agent, title, origin, project, model, start,
  duration, turns, size, and status of each.
  Filter by agent, origin, status, project, model, and when the session started, and
  sort by any column. The list shows one page at a time (`PAGE_SIZE` in
  `session-list-state.js`). Automatic reviews, which are most Codex threads, are hidden
  until you choose their origin.
- **A session:** choose a title and its file opens on **Session**: a header with the
  agent, status, origin, project, models, times, size, and its parent and children (a
  subagent’s file links to its parent, and the parent’s lists them).
  Conversation is first, followed by Events.
  Conversation shows prompts and replies with collapsible activity.
  Assistant Markdown uses Metabrowser’s KPress formatting.
  Use the braces on a row to inspect its recorded value in the shared structured Tree or
  open its JSON source.
  Events shows the full sequence, with one of ten kinds per event and consistent colors:
  prompt, text, thinking, tool call, tool result, metering, control, context, error, and
  unknown. A tool call also names its tool, in the color of its family: shell, read,
  edit, search, web, MCP, subagent, or other.
  Events a resumed session copied from the one it continues are marked as replayed.
  A large recognized session keeps Session and Tail when the full-file preview reaches
  its budget. Conversation and Events read bounded pages through the session’s own
  routes.
- **Compressed Codex rollouts:** the rollouts Codex has compressed with zstd open too.
  The **Session** and **Log** views read thread events from Codex’s history store.
  Historical usage can also read bounded rollout records when Python provides Zstandard
  decompression.

The agent and the origin are shown as words, never as colors, so a page that mixes
Claude Code and Codex reads like a page of one.
A session file that is in no home, such as an exported transcript, opens on the same
Session tab with the Log it always had.

### Token Speedometer

The Agents page counts completed requests when their responses are recorded.
The live charts share one time axis.
The gray completed-request bars sit above the model-colored token bars, with per-minute
readings on the right.
Input rises from its zero line and output falls from its own zero line, with a small
break and narrower output bars.
Each scale grows independently to fit new peaks and stays steady as activity slows.
The bar interval chooser sets the duration of each bar and the length of the live
window. The readings alongside the chart are per-minute averages over that window.
The Live button beside the Model history range controls whether history and turn
activity keep updating.
The speedometer stays live.
Models share their colors between the live chart, the transfer diagram, and model
history. A named model appears by itself unless two providers report the same name.
The completed-requests total uses a single color.
The laptop and server diagram compares the two directions for the latest recorded
completion. Circle areas are proportional to the counts within that response, with a
minimum size for small positive values.
The diagram’s tooltip gives the exact token counts.
Input includes any reported reused input in the total.
The detailed counts for reused input, stored input, and reasoning are shown when the log
reports them. Model history uses [model colors](design-system.md#model-colors) to
distinguish the series in the charts and legend.
Use the history range chooser for older activity.

Each of these is a route, so an agent reads the same data without a browser:

```shell
metab ~ --api '/api/plugin/agents/catalog' --format json
metab ~ --api '/api/plugin/agents/sessions?agent=claude&sort=size&limit=10' --format json
metab ~ --api '/api/plugin/agents/session?path=.claude/projects/PROJECT/ID.jsonl' --format json
metab ~ --api '/api/plugin/agents/records?path=.claude/projects/PROJECT/ID.jsonl&kind=error' --format json
metab ~ --api '/api/plugin/agents/live' --format json
metab ~ --api '/api/plugin/agents/usage?range=live&bucket=10s' --format json
metab ~ --api '/api/plugin/agents/usage?range=15m' --format json
```

Add `sync=1` to wait until every session is summarized, which the page does not.
[The catalog](project/architecture/arch-views-models-routes.md#agent-catalog) says what
each route takes and returns.
Everything is read from the machine’s own files and stays there.

## Reading Agent Logs

Coding-agent session logs are JSONL files, and Metabrowser opens them as timelines.

- **Recognized agents:** the session logs of Claude Code, Codex, Gemini CLI, and Pi open
  with four views: **Session**, described above, which shows the Log for a log that is
  in no Claude Code or Codex home; **Log**, a timeline of messages, tool calls, and
  results with filter chips; **Charts**, the session’s events by kind over time; and
  **Raw JSON**. The header names the agent and the run’s state.
  - **Claude Code:** both the session transcripts under `~/.claude/projects` and the
    JSON stream a non-interactive run writes.
  - **Codex:** both the rollout files under `~/.codex/sessions` and the JSON stream of
    `codex exec`. Rollouts Codex has compressed with zstd open on their own Session and
    Log views, from Codex’s history store.
- **Other JSONL:** any other `.jsonl` file opens with Log and Raw JSON.
- **While the agent runs:** a log under a `.logs` or `.state` folder that is being
  written tails in the Log view as events arrive
  ([tailing a JSONL log](reference-files.md#tailing-a-jsonl-log)).
- **More formats:** a plugin can register an adapter for another log format
  ([plugin-owned JSONL adapters](plugin-sdk-reference.md#plugin-owned-jsonl-adapters)).

The same parse is available without a browser:

```shell
metab ./runs --show .logs/session.jsonl
metab ./runs --api '/api/file?path=.logs/session.jsonl' --format json
metab ./runs --api '/api/plugin/agents/charts?path=.logs/session.jsonl' --format json
```

The `/api/file` envelope carries the events and a summary: the agent, event, tool-call,
and error counts, and whether the run is done or failed.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
