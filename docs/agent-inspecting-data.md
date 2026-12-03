# Inspecting Data

Use the local `metab` command or the
[zero-install invocation](agent-workflows.md#choose-the-invocation).
[Inspecting Data in the CLI reference](reference-cli.md#inspecting-data---api) explains
how to query a route without a server.
Use `--show` for one selection, `--walk` for a file inventory, and `--diff` for a change
set.

## Inspect and Clean the Cache

Run `metab --doctor` to find the cache location and check available space.
Use the same cache override as the app or server being investigated.
The default cache is `~/.cache/metabrowser`. It holds Git mirrors, cached pull-request
data, and caches owned by individual plugins.
The configuration directory is separate.

If `metab --help` lists `--cache-list` and `--cache-clean`, start with the inventory:

```shell
metab --cache-list --format json
metab --cache-clean --older-than 30d --min-size 100m
metab --cache-clean --store STORE_KEY
metab --cache-clean --all
```

Use exact keys from the inventory or select by age, size, or both.
Both thresholds must match when used together.
Review the preview with its scope and trade-offs.
Pass `--apply` only when the user authorizes permanent deletion.
Stop sessions using the cache and follow the command’s guidance if it refuses an older
layout. After cleanup, Open Recent can reopen a repository by cloning it again.
Check free space with `df` on the cache’s volume before and after the apply.

For a build without these modes, use the read-only inventory:

From a local checkout, `metab . --api /api/cache/sources --format json` lists sources,
and `metab . --api /api/cache/stores --format json` lists Git stores and the sources
that reference them.
For a paged listing, pass `next_after` as the next request’s `after` query parameter
until the response has no next page.
Use `fdu` or `du` on the resolved cache path to measure allocation.
File timestamps show when cached content changed.
A repository can still have readers between writes.

Use the inventory to explain what is taking up space.
Confirm that the original repositories and any pinned revisions the user needs remain
available. Check any installed plugins’ cache contents before moving the whole root.
With the user’s authorization, quit the app and stop servers using that cache before
moving the cache root to Trash on macOS. Reopening a repository recreates its cache and
fetches the data again.
Offline access and cached comparisons are lost until rebuilt, and a ref that moved
upstream may no longer resolve.

The read-only routes can identify individual candidates.
Leave targeted removal to a build with `--cache-clean`. If ownership or recovery is
uncertain, report the candidate and leave it in place.
A move to Trash on the same volume leaves its allocation on that volume.
[Storage locations](reference-cli.md#storage-locations) and the
[repository cache layout](project/architecture/arch-repository-cache.md) describe the
paths.

## Measure Performance

Start with
[Short HTTP Rounds](../explorations/performance-loop/README.md#short-http-rounds) in the
checkout under test.
Register one hypothesis and its deciding metric before changing a build.
Use a golden-backed request through the server for data and fetch latency.
Record startup preparation separately.
Use a browser when measuring useful paint or continuity, and its rendering fixtures to
isolate the cost of rendering.

Retain each round’s protocol and evidence in the existing Softschema experiment ledger.
Record failed or refused runs with their limits so they stay visible in the chart
export.
The runbook links the acceptance rules and the tbd workflow applies to the owning
branch and its review.

## Read Logs

- Open any log as a file (`/view/<path>`). The session logs of the coding agents
  Metabrowser recognizes open as a timeline with Log, Charts, and Raw JSON views; other
  JSONL opens with Log and Raw JSON
- A JSONL log in a `.logs` or `.state` folder that a process is writing tails live in
  the user’s page, so hand them its address and they can watch the run
- For yourself, read the parsed log with
  `<invocation> <root> --api '/api/file?path=<log>' --format json`: its `summary` names
  the agent and counts events, tool calls, and errors, and its `.summary.is_done` and
  `.summary.is_error` say whether the run ended and how.
  Read the file itself for its newest lines
- Do not issue the two streaming routes.
  `--api` refuses `/api/events` as soon as it answers.
  `/api/stream?path=<log>` sends a log’s new lines for as long as the request lasts, so
  `--api` waits out its request bound and then fails; without `path` it answers 404

## Read Commits and Diffs

The **Commits** tab (`H`) shows the history graph when the served folder is a
repository’s root; `/commit/<full-id>` shows one commit’s changes against its first
parent. From a terminal:

- `<invocation> <repo> --diff <rev>`: one commit against its first parent
- `<invocation> <repo> --diff <base>..<target>`: any range
- `<invocation> <repo> --diff <file>.patch`: a patch file under the root
- Add `--diff-patch <path>` for one file’s hunks, and `--format json` for the data the
  page draws
- Add `--diff-check` to verify that the change set rebuilds the target tree.
  It can take more than a minute in a large repository, whatever the size of the change,
  so give the command a long timeout or run it in the background
- `<invocation> <repo> --show /commit/<rev>` reports the comparison behind a commit
  page, and accepts any revision Git resolves, `HEAD` included.
  The page address and `/api/git/commit/<id>` take only a full commit ID and refuse
  anything else (`revision_not_full`), so resolve the ID with `git rev-parse <rev>`
  before you hand the user `/commit/<full-id>`
- `<invocation> <repo> --api '/api/git/log?limit=<n>' --format json` lists commits with
  their refs

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
