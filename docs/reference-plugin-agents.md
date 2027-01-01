# Agent Sessions and Logs

Metabrowser reads local session records and transcripts to show what a coding agent did.
The session catalog summarizes runs across Claude Code, Codex, Antigravity, and Gemini
CLI homes. Open a session’s transcript to inspect its events, tool calls, and errors.
The [Agent Session Interface](project/architecture/arch-plugin-agents.md) describes the
shared views.

## Browsing Agent History

The built-in [Agent Session Browser](plugin-sdk-reference.md#built-in-agent-support)
browses the sessions in a Claude Code, Codex, Antigravity, or Gemini CLI home read-only.
A home is `~/.claude`, `~/.codex`, `~/.gemini/antigravity`, or `~/.gemini`, and serving
a folder that holds any of them, such as `~`, reaches all of them:

```shell
metab serve ~/.claude
metab serve ~/.codex
metab serve ~/.gemini
metab serve ~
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
  Antigravity conversations qualify while an active process holds their presence lock.
  **Latest sessions** shows the latest eight sessions by recorded activity and can
  include sessions from the live list.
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
  subagent’s file links to its parent, and the parent’s lists them), above its events.
  Every event carries one of ten kinds, which keep the same color wherever they appear:
  prompt, text, thinking, tool call, tool result, metering, control, context, error, and
  unknown. A tool call also names its tool, in the color of its family: shell, read,
  edit, search, web, MCP, subagent, or other.
  Events a resumed session copied from the one it continues are marked as replayed.
- **Compressed Codex rollouts:** the rollouts Codex has compressed with zstd open too.
  Metabrowser reads no zstd, so the page reads the thread’s events from Codex’s own
  history store, and the file has **Session** and **Log** views.

The agent and the origin are shown as words, never as colors, so a page that mixes
Claude Code and Codex reads like a page of one.
A session file that is in no home, such as an exported transcript, opens on the same
Session tab with the Log it always had.

Each of these is a route, so an agent reads the same data without a browser:

```shell
metab api '/api/plugin/agents/catalog' -C ~ --json
metab api '/api/plugin/agents/sessions?agent=claude&sort=size&limit=10' -C ~ --json
metab api '/api/plugin/agents/session?path=.claude/projects/PROJECT/ID.jsonl' -C ~ --json
metab api '/api/plugin/agents/records?path=.claude/projects/PROJECT/ID.jsonl&kind=error' -C ~ --json
metab api '/api/plugin/agents/live' -C ~ --json
```

Add `sync=1` to wait until every session is summarized, which the page does not.
[The catalog](project/architecture/arch-views-models-routes.md#agent-catalog) says what
each route takes and returns.
Everything is read from the machine’s own files and stays there.

## Reading Agent Logs

Coding-agent session logs are JSONL files, and Metabrowser opens them as timelines.

- **Recognized agents:** the session logs of Antigravity, Claude Code, Codex, Gemini
  CLI, and Pi open with four views: **Session**, described above, which shows the Log
  for a log that is in no agent home; **Log**, a timeline of messages, tool calls, and
  results with filter chips; **Charts**, the session’s events by kind over time; and
  **Raw JSON**. The header names the agent and the run’s state.
  - **Antigravity:** the JSONL transcripts under
    `~/.gemini/antigravity/brain/<id>/.system_generated/logs/`.
  - **Claude Code:** both the session transcripts under `~/.claude/projects` and the
    JSON stream a non-interactive run writes.
  - **Codex:** both the rollout files under `~/.codex/sessions` and the JSON stream of
    `codex exec`. Rollouts Codex has compressed with zstd open on their own Session and
    Log views, from Codex’s history store.
  - **Gemini CLI:** single-document JSON chats under
    `~/.gemini/tmp/<project>/chats/session-*.json` open on Session and Log views, and
    `gemini --output-format stream-json` logs open as agent logs.
- **Other JSONL:** any other `.jsonl` file opens with Log and Raw JSON.
- **While the agent runs:** a log under a `.logs` or `.state` folder that is being
  written tails in the Log view as events arrive
  ([tailing a JSONL log](reference-files.md#tailing-a-jsonl-log)).
- **More formats:** a plugin can register an adapter for another log format
  ([plugin-owned JSONL adapters](plugin-sdk-reference.md#plugin-owned-jsonl-adapters)).

The same parse is available without a browser:

```shell
metab show .logs/session.jsonl -C ./runs
metab api '/api/file?path=.logs/session.jsonl' -C ./runs --json
metab api '/api/plugin/agents/charts?path=.logs/session.jsonl' -C ./runs --json
```

The `/api/file` envelope carries the events and a summary: the agent, event, tool-call,
and error counts, and whether the run is done or failed.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
