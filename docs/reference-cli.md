# Using the Metabrowser Command Line

Run `metab --help` for commands and `metab docs` to list the manuals bundled in the
installed build. `metab docs cli` prints this reference.
The [documentation index](README.md) links the same source documents.

`metab` serves a folder, a file, or a repository to your browser, opens targets in the
macOS app or a browser, and answers the same data questions from the terminal.
`metab api`, `metab show`, and `metab check` run the server the browser talks to in
process, and `metab walk` and `metab diff` print the data the browser draws, so what a
command reports is what the browser would show.
`metab` and `metabrowser` are the same command.

`metab --help` and `metab <command> --help` list every command and option of the build
you have, with its defaults.
This guide says what each command and option is for.

For a first run, follow [Installation](guide-installation.md), also available as
`metab docs installation`. Local files need no Git or GitHub account; Git history and
public repository clones need Git.
Private GitHub URLs and fresh pull-request data also need GitHub CLI (`gh`) signed in
with access to the repository.
Use `metab doctor` to check the installation and the tools it finds.

## The Shape of a Command

```shell
metab [GLOBAL OPTIONS] COMMAND [ARGS]... [OPTIONS]
```

Every operation is a subcommand.
`metab` with no arguments prints its help.
Bare resource groups (`metab config`, `metab cache`, `metab font`, `metab recent`,
`metab plugins`, `metab logs`, `metab skill`) print concise subcommand help and exit
`0`. Incorrect usage exits `2` with the failing command’s usage line, the error, and
`Try '<command> --help' for help.`.

Target commands (`open`, `serve`, `walk`, `check`) require an explicit `<target>` such
as `.` or a path or URL. Inspection commands (`show`, `api`, `diff`) take their primary
argument first (`<selection>`, `<route>`, or `<spec>`) and default `-C`/`--root` to the
current directory `.`.

Global options (`--format text|json|yaml`, `--json`, `--yaml`,
`--color auto|always|never`, `--log-level LEVEL`, `--config-dir DIR`, `--cache-dir DIR`)
are accepted before the subcommand or after it, except where a command forbids an option
(`serve`, `remote`, `check`, `help`, `recent add|forget|clear`, and `logs serve` are
text-only and reject format flags; `metab open` refuses `--config-dir`; `metab docs`,
`metab help`, and `metab skill` refuse `--config-dir` and `--cache-dir`). `--json` and
`--yaml` are shorthands for `--format json` and `--format yaml`, and conflicting format
flags exit `2`. Structured output (`json` and `yaml`) is always ANSI-free.

### What ROOT Names

Commands that take a `<target>` or `-C`/`--root` accept a directory, a file, or a Git
source. A clone URL (`https://…`, `ssh://…`, `git@host:path`, or `file://…`) or a GitHub
web URL is a Git source, not a local path.
`https://` and `file://` sources are cloned into the cache and served or inspected at
the commit their URL selects; `ssh` sources are refused.
Two rules decide between a path and a source, in this order:

1. An argument that starts with `scheme://` is always a source, whatever exists on disk.
   No path is written that way, so a pasted URL opens the same thing in every working
   directory. To serve a folder with such a name, write `./https://host/x`.
2. Any other argument that names an existing path is that path.
   A folder called `file:notes` or `me@host:dir` is served, and a symbolic link is
   followed. Only an argument that names nothing on disk is read as anything else: an
   scp-like address, such as `git@github.com:owner/repo`; a GitHub URL without its
   `https://`, such as `github.com/owner/repo`, which opens as the full URL; or a
   malformed source, which is refused.
   `owner/repo` alone is a path.
   So `github.com/owner/repo` is a folder of that name when one exists; write the
   `https://` to open the repository whatever is on disk.

A path that exists but cannot be read is a usage error.
An empty argument is refused; write `.` for the current directory.

A path is served exactly as named: a folder as itself, and a file’s folder with the file
selected. Opening a path inside a Git repository at the repository’s root is planned in
[Open Modes](project/architecture/arch-open-modes.md#resolving-a-target-to-a-root).

To inspect or serve Metabrowser’s [own event log](#metabrowsers-own-event-log), use the
`metab logs` group (`list`, `path`, `open`, `serve`) or pass `--event-log` to `walk`,
`show`, `api`, `check`, `serve`, or `open`.

### Exit Status

| Status | Meaning |
| --- | --- |
| 0 | Success |
| 1 | A refusal or failure; `metab api` when the route answers outside 2xx; `metab diff` when a comparison cannot be computed; `metab open` when the server it started exited first; `metab cache clean` when an apply is incomplete |
| 2 | A usage error, such as an unknown command or option |
| 3 | `metab open`: TARGET cannot be presented, and the refusal says why |
| 4 | `metab open`: no app takes the target under `open_in` `app`, browser delivery in non-interactive or structured mode needs `--detach`, or `present_browser` is false, so nothing was sent; the report’s `code` says why |
| 5 | `metab open`: LaunchServices could not be asked or did not take the target, as in a sandbox |
| 129, 130 | Stopped by a terminal hangup or Ctrl-C |
| 143 | Stopped by `SIGTERM` while cloning |

## Commands

| Command | What it does |
| --- | --- |
| `metab open TARGET` | Open a folder, file, or GitHub URL in the [macOS app](guide-macos-app.md) or a browser |
| `metab serve TARGET` | Serve a folder, file, or Git source in the foreground |
| `metab remote HOST PATH` | Serve a directory on another machine through an SSH tunnel |
| `metab fetch URL` | Clone or reuse a Git source in the cache without serving |
| `metab show SELECTION` | Report the route, kind, views, and model for one selection (`-C ROOT`) |
| `metab api ROUTE` | Issue one `/api/` route and print the answer (`-C ROOT`) |
| `metab walk TARGET` | Print the file inventory of `TARGET` |
| `metab diff SPEC` | Print a change set between two revisions, or a patch file (`-C ROOT`) |
| `metab check TARGET` | Run the navigation scenario as a pass or fail check |
| `metab config …` | Inspect or change [global settings](#global-settings) (`show`, `get`, `set`, `reset`) |
| `metab cache …` | Inspect or clean the [repository cache](#repository-cache-cleanup) (`list`, `clean`) |
| `metab font …` | Inspect, pull, validate, export, or remove [configurable font themes](#font-themes-and-local-font-cache) (`list`, `show`, `pull`, `validate`, `export`, `remove`) |
| `metab recent …` | Inspect or change [recent targets](#recent-targets) (`list`, `add`, `forget`, `clear`) |
| `metab plugins …` | Inspect plugins (`list`, `show NAME`) |
| `metab logs …` | Inspect or serve Metabrowser’s [event log](#metabrowsers-own-event-log) (`list`, `path`, `open`, `serve`) |
| `metab skill …` | Install, inspect, or remove the bundled [agent skill](#agent-skill-metab-skill) (`install`, `status`, `uninstall`, `show`) |
| `metab doctor` | Diagnose the installation, tools, plugins, and storage |
| `metab updates` | Check for [newer `metab` CLI and macOS app releases](#checking-for-updates-metab-updates) |
| `metab docs [TOPIC]` | List or read bundled manuals |
| `metab help [COMMAND...]` | Show help for `metab` or any subcommand |

A command that opens a Git source can populate its cache.
`metab api` writes when the route it names does, as a refresh writes to the cache and
`/api/kpress/export` writes a file under `ROOT`. Serving records `TARGET` among the
[recent targets](#recent-targets), which `metab recent` also changes.
`metab cache clean` changes the cache only when given `--apply`.

## Serving

```shell
metab serve ./notes                              # browse a directory
metab serve ./notes/report.md                    # open one file
metab serve ./notes --path documents/report.pdf  # open at a path under TARGET
metab serve ./notes --no-open                    # serve, and leave the browser closed
```

The server prints `Serving <ROOT> at <address>` and the loaded plugins, then serves
until Ctrl-C.

- **`--port`:** the first port to try, 8411 by default.
  When it is taken, the server tries a bounded run of the ports after it and prints the
  one it took.
- **`--host`:** the address to bind, the loopback address by default.
  Do not bind a served folder to an untrusted network; see the
  [security policy](../SECURITY.md).
  The bound name is allowed by the server’s Host-header check, and
  `METABROWSER_ALLOWED_HOSTS` adds others.
  An IPv6 address works too, bare or in brackets: `--host ::1` serves at
  `http://[::1]:<port>/view/`. A wildcard, `0.0.0.0` or `::`, prints a loopback address,
  and `::` accepts IPv4 connections as well as IPv6.
- **Content trust:** `--untrusted`, `--no-active-content`, and `--allow-edits` set how
  far served content is trusted; see [Content Trust](#content-trust).
- **`--plugins-dir DIR`:** load the plugins in `DIR` too; see
  [plugins](plugin-sdk-reference.md).
- **`--log-level LEVEL`:** log verbosity; `DEBUG` also traces the inventory walker.

### Stopping When the Parent Exits

```shell
metab serve ./notes --no-open --exit-on-eof   # serve until stdin closes: Ctrl-D in a terminal
```

`--exit-on-eof` stops the server when its stdin closes, and anything written to stdin is
discarded. It is for a program that starts `metab` and holds its stdin open, as the
[macOS app](guide-macos-app.md) does: however that program ends, even by crashing, the
pipe closes and the server stops itself.
The server prints `Stopping Metabrowser: stdin closed.` and exits with status 0, and it
stops the Git and `gh` processes it started.
Without the flag stdin is ignored, so `metab serve ./notes < /dev/null` serves as usual.
The flag also turns off compression toward clients on this machine; see
[Compression](#compression).
[The CLI architecture](project/architecture/arch-cli.md#stopping-when-stdin-closes)
describes how the stop works and what it covers.

### Compression

The server gzips its answers for any client that accepts gzip, with one exception: a
server started as the [macOS app](guide-macos-app.md) starts it sends clients on this
machine its answers uncompressed, since nothing crosses a network and gzip costs the
server time on every answer.
That is a server started with `--exit-on-eof` on a loopback address (`127.0.0.1`, the
default, `::1`, or `localhost`), outside an SSH session, a Codespace, or a Dev
Container. It says so as it starts, on a line after its address:
`Compression: off for loopback clients of this machine`. Even then, a request from
another address, or one carrying a header a proxy or CDN adds, is sent gzip.

Every other server compresses for every client, including the one `metab remote` starts
and one behind an SSH tunnel, a port forward, or a proxy: such a client reaches the
server from its own loopback, and the server cannot tell it from a local one.
For the same reason, a client that reaches the app’s server through a forward on the Mac
itself, such as an `ssh -L` into it, is sent uncompressed answers; that costs bytes on
that link only, and the answers are the same.
`metabrowser/delivery.py` names the environment variables and headers that decide it.

### Serving a Git Source

```shell
metab serve file:///path/to/origin.git
metab serve https://github.com/owner/repo --path docs/guide.md --no-open
```

A Git source is cloned once into the cache as a **mirror**, a bare repository with no
working tree, and later runs reuse it.
The server pins one commit, the default branch’s unless the URL selects another, and its
banner prints a `Revision:` line with the commit and the branch.
`--path` names a file or folder within that commit.
Every page reads from the mirror, so the pinned commit stays readable when the origin is
gone or offline.

A pinned source always runs under the untrusted profile: `--untrusted` is implied, the
`METAB_*` enables are ignored, `--allow-edits` is an error, and HTML files show only
their source.

The mirror refreshes from its origin in the background.
While a page on a branch is visible, the server asks the origin every few seconds
whether that branch moved and fetches at once when it did, so a push shows within
seconds; with no page visible it fetches every few minutes.
A served branch or tag follows the origin: when a refresh moves it, the server serves
its new commit, and an open page follows it there.
A commit the URL names by its ID stays put.
The [history guide](reference-git-history.md#branches-and-tags-of-a-repository-url)
shows how to switch branches.
[Mirror acquisition and refresh](project/architecture/arch-mirror-acquisition-and-refresh.md)
covers the refresh cadence, the `/api/source/…` routes, and what a clone prints.

### A Branch or Tag of a Local Checkout

A folder that is a repository’s root opens on its working tree, and `--ref` opens it on
one of its branches or tags, read from the repository’s own Git objects:

```shell
metab serve ~/src/repo --ref release-1.2
metab show README.md -C ~/src/repo --ref origin/main
metab api '/api/tree?depth=1' -C ~/src/repo --ref v2.0
```

- **What it takes:** a branch, a tag, a remote-tracking branch such as `origin/main`, or
  a commit ID, looked up in that order and never as revision syntax, so `HEAD~2` is
  refused.
- **What it shows:** that commit, as a repository URL’s page shows one.
  Nothing is checked out, fetched, or written, so the working tree, the index, and
  `HEAD` are untouched.
  The revision is read-only and runs under the untrusted profile, whatever
  `--allow-edits` and the environment say of the folder.
- **Where it applies:** `metab serve`, `metab api`, `metab show`, and `metab check`.
  ROOT must be the repository’s root.
  A Git source names its branch or tag in its URL, so `--ref` is refused there.
- **What it needs:** a Git as recent as cloning needs
  ([installation](guide-installation.md#git-and-github-setup)), and a newer one in a
  partial clone. With an older one `--ref` stops with the release it needs, and
  `metab serve ROOT` without it opens the working tree.

While serving, the page’s button switches to any other branch or tag and back to the
working tree; the
[history guide](reference-git-history.md#branches-and-tags-of-a-local-checkout) shows
it.

### Metabrowser’s Own Event Log

```shell
metab logs list --json
metab logs path
metab logs serve
metab logs open
metab api '/api/plugin/event-log/errors?path=events-20261119T210201Z-p4242-000.jsonl' --event-log
```

A served `metab` writes a structured log of the requests it answered and the work it
did, and `metab logs` operates on it: the directory is under `METABROWSER_STATE_DIR`,
else `$XDG_STATE_HOME/metabrowser`, else `~/.local/state/metabrowser`. `metab logs list`
lists the directory and its segments (`--json` reports `state: "present"` or `"absent"`
with the directory and segments), and `metab logs path` prints the configured directory
path without starting a server.
`metab logs serve` serves the directory at its newest segment, which opens as Timeline,
Latency, By kind, and Errors; `metab logs open` presents it to the macOS app or a
browser. Pass `--event-log` to `metab walk`, `metab show`, `metab api`, `metab check`,
`metab serve`, or `metab open` to inspect or open the log directory as a root (and
`--path` on `serve`, `open`, or `walk` selects a specific segment).
A state directory with no log yet says where one is written.
The server that shows the log writes none of its own, which its Details and
`metab doctor` say. [Browsing the Log](dev-realtime-debugging.md#browsing-the-log)
describes the views.

### GitHub URLs

A GitHub URL copied from the browser opens the repository it names, pinned where it
points:

```shell
metab serve https://github.com/owner/repo
metab serve 'https://github.com/owner/repo/blob/release/v1/docs/guide.md#L10-L20'
metab api /api/tree -C https://github.com/owner/repo/tree/v1.0
metab show README.md -C https://github.com/owner/repo/commit/1a2b3c4
metab open https://github.com/owner/repo/pull/123
```

- **One source per repository:** `.git`, a trailing slash, `www.`, any letter case, and
  `git@github.com:owner/repo.git` all name one source and one mirror.
- **Refs:** a `/tree/` or `/blob/` URL may name a branch containing `/`; the mirror
  decides where the ref ends, preferring a branch, then a tag, then a commit ID.
- **Lines:** a server opens a `#L10-L20` anchor with those lines highlighted.
- **Selection lines:** `metab fetch` prints what the URL selected (`selection`, `pin`,
  `path`, `lines`, `tab`, and `file`), and `metab show` and `metab api` print the same
  lines on stderr.
- **Ignored:** query parameters other than `?plain=1`, and fragments other than a line
  anchor and a pull request’s file anchor.
- **Refused:** `http://` URLs and other github.com pages, with a message that offers the
  repository URL.

A one-shot command reads the mirror as it is, so a ref, commit, or path it does not hold
is `ref_not_found`, `commit_not_found`, or `path_not_found`, with exit status 1. A
server instead serves the default branch, fetches once, and moves to the selection if
that fetch brings it.

Public repositories are cloned anonymously, and a private one opens once `gh` is signed
in to an account that can read it.
Use [Git and GitHub Setup](guide-installation.md#git-and-github-setup) for installation
and sign-in. Metabrowser’s GitHub cache transport uses HTTPS and `gh` credentials,
independently of SSH keys or your ordinary Git credential helpers.
GitHub-specific failures, private repositories, and large repositories are in
[reviewing pull requests](reference-plugin-github.md#offline-and-cached-reading).

### Pull Requests

This is the reference for the commands; for the workflow in a browser, see
[reviewing pull requests](reference-plugin-github.md).
A repository URL and a checkout whose `origin` is on github.com both offer the Pulls
tab. A pull-request URL pins the pull request’s head commit; a `/pull/<n>/changes`,
`/pull/<n>/files` (GitHub’s older spelling of Changes), or `/pull/<n>/checks` URL opens
that tab, and `/pull/<n>/commits/<id>` pins that commit.

A Changes tab URL copied from a file’s header, `/pull/<n>/changes#diff-<hash>` or
`/pull/<n>/files#diff-<hash>`, opens that file at `/pull/<n>/files/<path>`. GitHub’s
`<hash>` is the SHA-256 of the file’s path, so `metab` names the file from the pull
request’s changed files, from the cache and the mirror alone, once the pull request is
open; the `file` line says which.
Where nothing cached names it, or the Changes tab has no address for its path, the URL
opens the Changes tab and the line says why, which is not an error.
A line in the anchor, such as `R12`, is reported on a `diff_line` line, and the page
opens at the file, not the line.
`metab open --dry-run` reads no cache, so its `page` for such a URL is null, and its
`handoff` keeps the anchor for the server the app starts.

```shell
URL=https://github.com/owner/repo/pull/123
metab fetch "$URL"                                       # clone or reuse, and refresh the record
metab show /pull/123 -C "$URL"                           # kind, views, and counts
metab show /pull/123/files -C "$URL"                     # the Changes tab
metab show README.md -C "$URL"                           # one file at the head
metab api '/api/plugin/github/pull?number=123' -C "$URL" # the whole record
```

The first `metab show` or `metab api` of a pull request reads it through `gh` and caches
the record; later ones answer from the cache, offline too, and `metab fetch` refreshes
it. The record’s `comparison_route` serves the Changes diff as a
[File Diff Format](project/architecture/file-diff-format/file-diff-format.md) document,
and `--json` prints the answer alone, for a tool such as `jq`:

```shell
ROUTE=$(metab api '/api/plugin/github/pull?number=123' -C "$URL" --json |
  jq -r .comparison_route)
metab api "$ROUTE" -C "$URL" --json |
  jq -r '.manifest.files[] | "\(.kind) \(.new.path // .old.path) +\(.additions) -\(.deletions)"'
```

To read a file at the head, run Git in the mirror with `pin` and `location` from
`metab api /api/source/status -C "$URL"`, expanding a leading `~` in `location`:

```shell
git -C <location> show <pin>:README.md
```

A refresh and the catalog job are POST routes that take a JSON body through `--data`;
the command waits for a refresh and exits 1 when it failed:

```shell
echo '{"number": 123, "retry": true}' > refresh.json
metab api /api/plugin/github/pull-refresh -C "$URL" --data refresh.json
echo '{"state": "open", "target": 500}' > catalog.json
metab api /api/plugin/github/pulls-refresh -C https://github.com/owner/repo --data catalog.json
metab api '/api/plugin/github/pulls?state=open&limit=100' -C https://github.com/owner/repo
```

[GitHub Pull Requests](project/architecture/arch-plugin-github.md#routes) lists every
route, the stack routes among them, which need the optional
[gh-stack extension](guide-installation.md#git-and-github-setup); each handler’s
docstring holds its contract.
A pull request that cannot be read does not fail the command, so a script reads the
`pull_request` line or the route’s `state`, not the exit status.
The exception is a pull request not yet cached while `gh` is missing, too old, or not
signed in: the command stops with exit status 1 and the step to take, without cloning
anything.
[When something does not open](reference-plugin-github.md#when-something-does-not-open)
lists the reasons and what to do.

### Beside a Checkout

If you already have the repository checked out, name that checkout once and the mirror
borrows its objects instead of cloning them:

```shell
metab serve https://github.com/owner/repo/pull/123 --checkout ~/src/repo
metab serve https://github.com/owner/repo/pull/124   # remembered from then on, from anywhere
```

`--checkout` applies to a Git source in `metab serve`, `metab api`, `metab show`,
`metab check`, and `metab fetch`. The path is a checkout, a linked worktree of it, or a
bare clone of the repository, and only what it lacks is fetched, into the mirror.
Nothing is written to the checkout and no Git runs in it.
`metab` prints `borrowing objects from <path>`.

Only a checkout you name lends.
Run `metab serve <url>` inside a checkout with no mirror yet, and it clones a full
mirror and prints the `--checkout` command that would have borrowed instead.
If the checkout later moves or is deleted, `metab` refuses with `lender_missing` until
you name its new place with `--checkout`.
[Mirror acquisition and refresh](project/architecture/arch-mirror-acquisition-and-refresh.md)
lists every case: a partial or shallow checkout, a full mirror already in the cache, and
a remote that names another repository.

This is a pinned view of the URL. `metab serve ~/src/repo` instead serves your
checkout’s working tree, which can review pull requests too.

## Acquiring a Git Source (`metab fetch`)

```shell
metab fetch file:///path/to/origin.git
metab fetch https://github.com/owner/repo/pull/123
```

`metab fetch` clones an `https://` or `file://` source into the cache, or reuses the
mirror already there, and prints the source, its slug, its store, and the revision its
URL selects, without serving.
It is the way to pay for a long first clone ahead of time, and for a pull-request URL it
also refreshes the record.
While a clone runs, stderr says where it goes and how far it has got.

A refusal prints one `Error:` line and exits 1, and publishes nothing; an interrupted
clone leaves nothing behind.
The reasons a clone can fail are in
[reviewing pull requests](reference-plugin-github.md#when-something-does-not-open).

## Inspecting Data (`metab api`)

`metab api` issues one route through the real application, with the same middleware,
routing, and serialization the browser gets, without binding a port.
`-C`/`--root` chooses the served root (default `.`). Start with the route index:

```shell
metab api /api/routes -C ./notes
```

```shell
metab api '/api/tree?depth=2&types=.md' -C ./notes         # a query string as the browser sends it
metab api /api/identity -C ./notes                         # what the window is called
metab api '/api/counterpart?page=/view/README.md' -C ./notes  # where View on GitHub goes
metab api /api/cache/sources -C ./notes                    # repositories in the cache
metab api /api/git/refs -C ./notes --json                  # the answer alone, as JSON
metab api /api/kpress/render -C ./notes --data request.json   # a POST body
```

Output is the route, the HTTP status, and the answer:

```console
$ metab api '/api/file?path=README.md' -C ./notes
api: /api/file?path=README.md
status: 200
{
  "type": "text",
  "kind": "markdown",
  "views": [ ... ]
}
```

- **`--format json|yaml`, `--json`, or `--yaml`:** stdout is the answer alone, so it
  parses (default `--format text` prints the transcript headers above the body).
- **`--data FILE`:** sends `FILE`, or stdin for `-`, as a POST body.
  A body larger than any route accepts is refused before anything is sent.
- **Following work:** a POST that starts background work, such as a refresh, waits for
  it and prints how it ended under `after:`.
- **Exit status:** non-zero when the route answers outside 2xx.
- **Paths:** paths under the served root print as `<ROOT>`.
- **Streams:** `/api/events` and `/api/stream` never end, so `metab api` reports that
  instead of waiting.

Each command runs its own server in process for the life of the command, so nothing is
left running and a `metab` already serving the folder is neither needed nor consulted.
Routes whose answer depends on the whole file inventory, such as `/api/tree`, wait for
the scan to finish, at most `--index-timeout` seconds; the rest answer at once.
To script several such routes over a large tree, one `metab walk` is cheaper than
repeated `/api/tree` calls, because each command scans again.

## Understanding a Selection (`metab show`)

`metab show` answers “what would the browser do with this path” without opening one:

```console
$ metab show README.md -C ./notes
show: README.md
route: /view/README.md
object: file README.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=13386 content_bytes=13386 content_truncated=False
```

The five lines after `show:` are the layers a selection passes through: its browser
route, its object identity (`<type> <id>`, or `none` for list addresses such as
`/pulls`), its kind, the view tabs a reader sees with their keys, and a summary of the
data behind them.
`--json` prints them as an object (`"object": {"type": ..., "id": ...}`
or `null`).

`metab show` accepts browser addresses as well as paths, and a Git or GitHub URL as its
selection when `-C`/`--root` is not set:

```shell
metab show /view/README.md -C ./notes              # a route
metab show change.patch/src/main.py -C ./notes     # one entry inside a patch file
metab show /commit/<revision> -C ./repo            # a commit's change set
metab show /commit/<revision>/README.md -C ./repo  # one file in it
metab show https://github.com/owner/repo/pull/123  # a GitHub URL directly
```

## Reading a Tree (`metab walk`)

```shell
metab walk ./notes                          # a text report
metab walk ./notes --json                   # the data the navigation pane uses
metab walk ./notes --json --stream          # one record per line, in walk order
metab walk ./notes --type .md --age 7d      # the navigation pane's filters
```

- **`--format text|json|yaml`, `--json`, or `--yaml`:** output format.
  `--detail summary|dirs|all` sets how much the text report shows.
- **`--stream`:** one walker record per line, as the live feed sends them; the default,
  `--all-at-once`, prints the whole `/api/tree` answer.
  `--path` narrows that answer to a subtree.
- **Bounds:** `--max-depth` and `--max-files`. An omitted `--max-files` uses the
  [global inventory setting](#global-settings); passing it changes only that walk.
- **Filters:** `--type` (an extension such as `.md`, or a whole name such as `README`,
  repeatable or comma-separated), `--age` (a window such as `7d`; `metab walk --help`
  lists them), `--min-size` (bytes, or a `k`, `m`, or `g` suffix), and `--no-ignored` to
  leave out gitignored files.

`metab walk` reads a filesystem and refuses a Git source; for a pinned tree, use
`metab api '/api/tree?depth=N' -C <url>`.

## Reading a Change Set (`metab diff`)

```shell
metab diff main..feature -C ./repo               # between two revisions
metab diff main...feature -C ./repo              # from their merge base
metab diff <revision> -C ./repo                  # one commit against its first parent
metab diff changes.patch -C ./repo               # a patch file under ROOT
metab diff <revision> -C ./repo --patch src/main.py  # one file's hunks
metab diff <revision> -C ./repo --check          # rebuild and verify
```

`--json`, `--yaml`, or `--format json|yaml` prints the structured change set instead of
text (not valid alongside `--patch` or `--check`).
[Browsing history](reference-git-history.md#diffs-from-a-terminal) explains the output,
`--check`, and the route that compares revisions of a Git source.

## Diagnostics and Plugins

```shell
metab check ./notes          # pass or fail for the navigation requests
metab plugins list           # compact table of discovered plugins and discovery errors
metab plugins list --verbose # also list full data-hook route names per plugin
metab plugins show agents    # show Agent Session Browser's resolved manifest
metab doctor                 # health, capability limits, and remedies
metab doctor --json          # the same report for scripts and agents
```

`metab check` runs the browser’s navigation sequence against `TARGET`, prints each step,
and ends with `result: pass` or a failure.
For the underlying data, `metab api` is more direct.
`metab plugins list`, `metab plugins show`, and `metab doctor` accept `--plugins-dir`
and the global output format flags (`--format text|json|yaml`, `--json`, `--yaml`). The
default `metab plugins list` table summarizes each plugin’s active `HOOKS` count so the
table fits within 88 columns; pass `-v`/`--verbose` to list hook routes underneath, or
run `metab plugins show <name>` for one plugin’s full manifest.
The structured inventory includes both `plugins` and `errors`. Discovery errors leave
the accepted plugins in the output and set a nonzero exit status.
If discovery reports an SDK mismatch, the error message names the host’s exact
`PLUGIN_SDK_VERSION` (whereas `metab plugins show markdown --json` shows the minimum SDK
patch the built-in manifest declares within the host’s minor).
The SDK 0.10 host rejects 0.9 manifests even for plugins that never call
`renderIndexProgress`. Keep those plugins with CLI 0.19.0 until you can
[upgrade the plugin and host together](plugin-sdk-reference.md#moving-from-sdk-09-to-010).
See [inspecting plugins](plugin-sdk-reference.md#inspecting-plugins).
[Diagnose Your Setup](guide-installation.md#diagnose-your-setup) explains how to choose
the right runtime, use the remedies, and share a report with an agent.

After its verdict, `metab doctor` reports what GitHub work needs from `gh`: the `gh` on
`PATH` and its version, the account it is signed in to, that account’s token scopes, and
one state with the step that fixes it, under `github` with `--json`.
[The GitHub status check](project/architecture/arch-plugin-github.md#the-github-status-check)
says where the states are listed and what reads them.
The report never changes the exit status.
A script that needs only this report issues its route, which any served root answers:

```shell
echo '{}' | metab api /api/plugin/github/status -C . --data -
```

Then come the setup checks, each with a state (`ok`, `warning`, or `problem`), a
sentence, the details it read, and the step that fixes it:

- **`metab`:** its version, executable, Python, and how it was installed (uv, pipx, a
  source checkout, or another environment).
  A source checkout is a `.venv` beside the `pyproject.toml` of this project, which is
  how the macOS app tells them apart too.
  When `metab open` would open the macOS app, the check compares this `metab` with the
  oldest that app runs, and an older one is a warning whose step upgrades it with the
  tool that installed it.
  Run from the app’s Check Setup…, it compares with that app instead.
- **`git`:** the `git` on `PATH`: where it is, its version, and each thing that version
  does. It is checked against the floor for cloning and fetching, the one for showing a
  branch or tag of a partial clone, and the one for file ages on a Git revision
  (`git last-modified`, Git 2.53), and a `file ages` line says whether they are
  available. Below any is a warning that names what is missing, with the step that
  upgrades Git: browsing a folder needs no Git, and a Git revision without file ages
  shows no times. Run from the app’s Check Setup…, it reports the Git the app’s servers
  use.
- **`config`:** the configuration directory: its override is valid, it is private or can
  be created, and its `config.yml` is one this release reads.
- **`cache`:** the cache directory: its override is valid, it is private and writable or
  can be created, it is apart from the configuration, and how much space its volume has
  free. Less than the reserve a first clone leaves free, `METABROWSER_CACHE_RESERVE_MB`,
  is a warning, since every first clone that does not borrow from a checkout is then
  refused.
- **`fonts`:** the local font cache (`application_cache() / "fonts"`): whether curated
  fontsets (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`, `plex`) are cached
  locally or using offline fallbacks, total cached font size, and warnings when an
  edited `.fontset.yml` fails validation, has stale source URLs, or a custom fontset is
  not yet cached, with `metab font pull --all` or `metab font validate <id>` as the
  remedy.
- **`event_log`:** whether a server writes its event log: where, and from which variable
  the directory comes.
  `METABROWSER_EVENT_LOG` turning it off is a warning, since no latency or failure is
  then recorded, and so is a state directory `metab` cannot create.
  A server whose folder is the events directory or inside it writes none, whatever the
  environment says, and its Details name that reason.
- **`skill`:** omitted when no `metabrowser` agent skill is installed; when an installed
  copy exists at `~/.agents/skills/metabrowser`, `./.agents/skills/metabrowser`, or an
  independent copy-fallback installation under `.claude/skills/metabrowser`, reports
  `ok` if every managed copy matches this build’s bundled skill, or an advisory
  `warning` recommending `metab skill install --global` / `--project` (with `--claude`
  when an independent Claude copy is stale) or `metab skill status` when local
  modifications are present.

The macOS app runs its servers without `METABROWSER_CACHE_DIR`, `XDG_CONFIG_HOME`, or
`XDG_CACHE_HOME`, and with a `METABROWSER_CONFIG_DIR` only when the app was itself
launched with one, by `open --env` or from launchd’s environment, which a terminal’s
`export` does not reach.
So when `metab open` would open the app, a directory one of those names here is a
warning that names the directory the app’s servers use without one, since a terminal
cannot tell what the app was launched with.
Run from the app’s Check Setup…, a `METABROWSER_CONFIG_DIR` the app was launched with is
the one its servers use, and no warning.

A `problem` makes Doctor exit 1. The corresponding check explains which operation is
affected. A `warning` leaves the exit status unchanged.
A configuration directory with a problem is listed once, though `metab open` reads its
settings there too. The setup checks are local.
GitHub CLI may contact GitHub during its sign-in check.
Doctor reports what it observes and leaves the configuration and tools untouched.
With `--json`, the plugins, `open_in`, and these checks are the `checks` list, whose
shape [`cli/doctor.py`](../src/metabrowser/cli/doctor.py) documents, and `github` has
its step as a `remedy` of the same shape; the
[macOS app’s Check Setup…](guide-macos-app.md#checking-the-setup) reads them.

## Presenting a Target (`metab open`)

```shell
metab open ./notes                          # a folder
metab open ./notes/report.md                # a file, in the folder metab serves
metab open https://github.com/owner/repo/pull/123
metab open ./notes --open-in browser        # in a browser, never the app (foreground on TTY)
metab open ./notes --detach --json          # explicit detached browser fallback for scripts/agents
metab open ./notes --dry-run --json         # where it would go, sending nothing
```

`metab open` opens one folder, file, or GitHub URL in the
[Metabrowser macOS app](guide-macos-app.md) or in a browser, and states concisely what
it is doing and why.
It reads TARGET as every command does, and `--path` selects a file or folder inside a
local TARGET as `metab serve` reads it.
For the app it clones nothing, fetches nothing, and starts no server: the app runs
`metab` on what it receives, as it does for a folder opened in Finder.
For a browser, an interactive terminal runs `metab serve TARGET` directly in the
foreground (giving live clone progress, Ctrl-C shutdown, and native Windows support);
passing `--detach` starts a detached background server and prints its URL, PID, and log.
Non-interactive or structured (`--json`/`--yaml`) runs without `--detach` refuse cleanly
with `detach_required` rather than spawning an implicit background daemon.
Unlike `metab serve`, `metab open` refuses `--path` with a URL (`path_with_url`): open
the URL of the file or folder itself.
`--detach` with `--open-in app` is a usage error (status 2).

### Choosing the App or a Browser

The `open_in` preference chooses where a target opens:

- **`auto`**, the default: the app when an installed build takes the target, and
  otherwise a browser.
- **`app`**: the app, or nowhere, with [status](#exit-status) 4.
- **`browser`**: a browser, without looking for the app.

It is read from the first of three places that sets it, and is `auto` when none does:
`--open-in WHERE`; the `METABROWSER_OPEN_IN` variable; and `open_in` in the `config`
mapping of `config.yml`, in the [configuration directory](#storage-locations):

```yaml
softschema:
  contract: metabrowser.config:ApplicationConfig/v1
  envelope: config
  status: permissive
config:
  format: f01
  written_by: 0.12.1
  upgrades: []
  open_in: browser
```

Metabrowser writes `config.yml` when it first clones a repository; add `open_in` to the
`config` mapping there, or, before then, write the whole file as above.
A value that is not `auto`, `app`, or `browser` is an `Error:` line that names where it
was read, before anything is looked up or started; the flag and the variable are read
first, so either still chooses while `config.yml` is broken.
Under `auto`, a target LaunchServices cannot be asked about goes nowhere with
`lookup_failed`, as under `app`: in a sandbox that keeps `metab` from LaunchServices, a
browser it started would be kept from the screen as well.
`metab serve TARGET` does not read the preference; it serves and opens a browser
directly. `present_browser: false` in the same mapping keeps `metab open` from opening a
browser whatever the preference says
([Turning Browser Delivery Off](#turning-browser-delivery-off)).

### Checking a Target: `--dry-run`

`--dry-run` reads TARGET, decides where it would go, and prints both, sending nothing
and starting no server; it looks the app up unless the preference is `browser`. With
`--json` it is one object, which is how the app checks what a user types:

```console
$ metab open https://github.com/owner/repo/pull/123/files --dry-run --json
{
  "kind": "pull-request",
  "is_root": false,
  "root": "https://github.com/owner/repo",
  "page": "/pull/123/files",
  "handoff": [
    "https://github.com/owner/repo/pull/123/files"
  ],
  "refusal": null,
  "decision": {
    "delivers_to": "app",
    "open_in": "auto",
    "open_in_source": "default",
    "bundle_id": "io.github.jlevy.metabrowser",
    "bundle_path": "/Applications/Metabrowser.app",
    "code": "app_found",
    "reason": "the app at /Applications/Metabrowser.app takes the target",
    "fallback": null
  }
}
```

- **`kind`:** `folder`, `file`, `commit`, `pull-request`, or `issue`. A file is a `file`
  locally and on GitHub, and a folder is a `folder` locally and on GitHub (both the
  repository root and a named `tree` URL); `root` tells local folders from GitHub URLs.
- **`is_root`:** true when the target is the served folder root or a bare GitHub
  repository URL, and false for a subfolder, a named `tree` URL, or any other kind.
- **`root`:** the absolute folder `metab` would serve, or the repository’s canonical
  URL, which never names a branch or commit, since the app keys a session by its
  repository.
- **`page`:** the address in that root, as a server of it spells one, or null where only
  the repository’s mirror can know it, which the app reads as the entry page of the
  server it starts; that server resolves the URL and opens the right address.
  For a GitHub `tree` or `blob` URL, `page` is known when the URL leaves one reading: a
  `tree` of one branch, also after `refs/heads/` or `refs/tags/`, or `HEAD` and any
  path. Otherwise the branch might hold `/`, and `page` is null: a `blob` URL’s
  `release/v1` may be one branch, which `metab serve URL` opens at `/view/`, or a branch
  and a file. A commit’s page is `/commit/<id>` for a full ID and null for an abbreviated
  one, which the commit page refuses; `metab serve COMMIT_URL` opens at the same page.
  A Changes tab URL that anchors one file, `#diff-<hash>`, has a null page: only the
  pull request’s changed files, in the cache, say which file the hash names.
- **`handoff`:** exactly what `open -b` is given after the bundle identifier: a folder;
  a file named alone; TARGET and then the file `--path` names in it, so the app opens
  the root that was named and shows the file there; or a URL’s canonical
  `https://github.com/` form.
  It is null for a folder inside TARGET, because the app opens each folder in a window
  of its own; such a target is reported and not sent.
- **`refusal`:** null, or a `code` and a one-line `message` that names the fix, with
  every other field null and the refusal’s [exit status](#exit-status).
  A path that does not exist is `not_found`, a GitHub page that is not a repository view
  keeps the reason `metab serve URL` gives it, such as `unsupported_github_url`, and a
  Git source that is not on GitHub is `unsupported_source`.
  `tests/golden/cli-present.tryscript.md` shows these and most others, `--path` with a
  URL among them.
- **`decision`:** null with a refusal; otherwise where the target would go,
  `delivers_to` (`app`, `browser_foreground`, `browser_detached`, or `none`), under the
  preference `open_in` read from `open_in_source`, `flag`, `environment`, `config`, or
  `default`. `code` is `app_found`, `browser_preferred`, `browser_fallback` (no app
  takes the target under `auto`, and `fallback` says why), `detach_required` (browser
  delivery in non-interactive or structured mode without `--detach`),
  `preference_unreadable`, or the delivery code below that sends it nowhere.
  The status of a dry run says only whether TARGET resolved, so a preference that cannot
  be read, which the app’s check never uses, is a decision and not a failure.

A file named alone goes where the app places any file it is handed: in the most specific
folder it has open that holds the file, and otherwise in the folder `root` reports.
A file named with `--path` opens in TARGET, unless a folder inside TARGET that holds the
file is open already, which is more specific.

### Opening in the App

Unless the preference is `browser`, `metab open` asks LaunchServices for the app: the
release build, then the development build every local build is, or the one
`--app-bundle-id ID` or `METABROWSER_APP_BUNDLE_ID` names.
It sends the handoff with `open -b` and prints a report; `--json` prints it as one
object whose `target` is the object above, without `decision`:

```json
{
  "delivered_to": "app",
  "open_in": "auto",
  "open_in_source": "default",
  "bundle_id": "io.github.jlevy.metabrowser",
  "bundle_path": "/Applications/Metabrowser.app",
  "url": null,
  "pid": null,
  "log": null,
  "target": {"kind": "folder", "root": "/path/to/notes", "page": "/view/", "handoff": ["/path/to/notes"], "refusal": null},
  "confirmed": false,
  "code": "not_confirmed",
  "reason": "LaunchServices took the target; the app does not reply yet, ...",
  "fallback": null
}
```

`delivered_to` is `app` once LaunchServices has taken the target.
That does not mean a window shows it, and the app cannot answer yet, so `confirmed` is
always `false`. `bundle_path` is the bundle LaunchServices named for `bundle_id`, or
null when none was looked up or found.
Under `auto`, a target no app takes opens in a browser instead, as the next section
describes. Otherwise `delivered_to` is `none`, and `code` is a refusal’s code or one of
these; nothing was handed over, except that an `open` that did not return in time may
still deliver what it was given:

| Code | Meaning |
| --- | --- |
| `not_confirmed` | Sent: LaunchServices took the target, and nothing confirms a window shows it |
| `not_macos` | The app runs on macOS only |
| `app_not_found` | LaunchServices knows no Metabrowser app |
| `app_not_installed` | The app LaunchServices names is not at an install location below, as a build left where it was built is not |
| `app_not_marked` | The app is not named Metabrowser or does not declare the marker below, being an older build or another app |
| `app_too_old` | The app’s version (`CFBundleShortVersionString`) is missing, unreadable, or older than the minimum compatible macOS app version (`MINIMUM_MACOS_APP_VERSION` in `cli/present.py`); update the app from GitHub Releases |
| `app_cannot_select_folder` | `--path` names a folder inside TARGET, and the app opens each folder in a window of its own; it is refused before LaunchServices is asked |
| `lookup_failed` | LaunchServices could not be asked, as when a sandbox denies its database |
| `open_failed` | `open` failed or did not return in time |

`reason` says the same in words.
`DELIVERY_EXIT_CODES` in `cli/present.py` maps each code to its status, so a caller can
tell “install or update the app” from “run this where LaunchServices answers” by the
status alone.

Every handoff, a file’s or a URL’s, first checks the bundle LaunchServices names:

- **Installed:** it is at `/Applications/Metabrowser.app` or
  `~/Applications/Metabrowser.app`, `~` being the home folder of your account, not
  `$HOME`. LaunchServices registers a bundle wherever it was opened, a build in a source
  checkout included, so a bundle anywhere else, or a link at an install location, is
  refused with `app_not_installed` and a message that names its path; install the
  Metabrowser app at one of the two, and open it once from there.
- **Named:** its `Info.plist` names it `Metabrowser`.
- **Marked:** its `Info.plist` declares `MetabrowserOpensURLs` true, which every build
  that takes what `metab open` sends declares: an older build drops a URL while `open`
  still succeeds, and an app an override names must not be handed a file it would run.
- **Current:** its `Info.plist` declares a `CFBundleShortVersionString` meeting
  `MINIMUM_MACOS_APP_VERSION` in `cli/present.py`; an older or unversioned build is
  refused with `app_too_old` and a link to GitHub Releases.

Each identifier’s bundle is checked in turn, so a stray registration of the release
identifier does not hide an installed development build, and the first refusal is
reported only when no identifier’s bundle passes.
A developer testing a build where it was built sets
`METABROWSER_ALLOW_UNINSTALLED_APP=1`, which lifts the first check alone.
`APP_INSTALL_LOCATIONS` and the other constants in `cli/present.py` hold the locations,
the bundle identifiers, the name, and the marker.

In an agent’s sandbox, LaunchServices may not answer, or may refuse what `open` asks,
and `metab open` reports `lookup_failed` or `open_failed`. Run it again outside the
sandbox with `--open-in app`, as `metab open TARGET --open-in app`: under `auto`, the
command outside looks the app up again, and when no app takes the target it starts a
server there.
[Working with agents](guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)
has the Claude Code and Codex settings, which match a command by its first words, and
says when such a setting is safe.
Such a setting also lets `metab open` start a server outside the sandbox for any path
the agent names, unless `present_browser` is false
([Turning Browser Delivery Off](#turning-browser-delivery-off)).

### Opening in a Browser

Under `browser`, and under `auto` when no app takes the target, `metab open` never
spawns an implicit background server:

- **Interactive terminal (text output, without `--detach`):** prints why it is opening
  in a browser and runs `metab serve TARGET` (with `--path` and `--offline`) directly in
  the foreground until Ctrl-C, with live clone progress and native Windows support.
- **Explicit `--detach`:** starts `metab serve TARGET`, with its `--path` and
  `--offline`, in a session of its own with output in a log file in the temporary
  folder, waits for its `Serving <root> at <url>` line and for `GET /api/identity` to
  answer as the target’s root, and reports the address, process ID, and log.
  The second wait confirms this server started: two servers started together can both
  find the same port free and print it, and the second to bind exits.
  With `--open-in auto` (the default), `--detach` still hands off to an installed
  `Metabrowser.app` first and starts a detached server only when no app takes the
  target.
- **Non-interactive or structured (`--json`/`--yaml`) without `--detach`:** refuses
  cleanly with `detach_required` (status 4), naming `metab open --detach` and
  `metab serve` without starting any process.

```json
{
  "delivered_to": "browser",
  "open_in": "auto",
  "open_in_source": "default",
  "bundle_id": null,
  "bundle_path": null,
  "url": "http://127.0.0.1:8411/view/",
  "pid": 41235,
  "log": "/tmp/metab-present-k2v9q1x8.log",
  "target": {"kind": "folder", "root": "/path/to/notes", "page": "/view/", "handoff": ["/path/to/notes"], "refusal": null},
  "confirmed": false,
  "code": "server_started",
  "reason": "Metabrowser.app not found; started detached local server (--detach) at http://127.0.0.1:8411/view/ ...",
  "fallback": {"code": "app_not_found", "reason": "Metabrowser.app ..."}
}
```

| Code | Meaning |
| --- | --- |
| `server_started` | The detached server printed `url`, which answers as a server of the target, and opens it in a browser once the page answers; nothing confirms a browser shows it |
| `server_starting` | The detached server runs, but has not printed its address, or its address has not answered as the target’s, in the time `metab open` waits, as a first clone can take minutes; `url` is null, the server opens the page once it answers, and `log` will hold the address |
| `server_failed` | The detached server exited first, before or after it printed an address, or could not start; `reason` names its last line and `log` holds the rest, and the status is 1 |
| `detach_required` | Browser delivery was chosen in non-interactive or structured (`--json`/`--yaml`) mode without `--detach`, so no server was started; pass `--detach` or run `metab serve` under your own process manager, status 4 |

`pid` is the detached server’s process ID: `kill PID` stops it.
`fallback`, under `auto`, is the code and reason that no app took the target.
`server_announce_timeout_s` in `cli/present.py` is how long `metab open --detach` waits,
with the measurement that set it.
Each `metab open --detach` starts a server of its own; to show another page under the
same root, open it on that server’s address rather than opening again.

### Turning Browser Delivery Off

```yaml
config:
  # ... format, written_by, and upgrades, as above
  present_browser: false
```

`present_browser: false` in the `config` mapping of `config.yml` keeps `metab open` from
starting a server for a browser: it opens a target in the app or nowhere, whatever
`open_in` says and wherever it was read.
No option of the command turns it back on, and `metab open` refuses `--config-dir`, so
it holds for a command an agent runs outside its sandbox through a rule for `metab open`
([Working with agents](guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)).
The configuration directory is still the environment’s to choose
([Storage Locations](#storage-locations)): `METABROWSER_CONFIG_DIR`, `XDG_CONFIG_HOME`,
and `HOME` name it, and a directory without `config.yml` allows a browser.
Unset, or `true`, a browser may be used.
`metab open` reads it only when it would start a server, and a `config.yml` it cannot
read then is an `Error:` line, so a broken file starts nothing; a target for the app is
sent as before. `--dry-run` reports the decision, and `metab doctor` the setting:

| Code | Meaning |
| --- | --- |
| `browser_off` | A browser would take the target, and `present_browser` is false, so nothing was sent and no server started; under `auto`, `fallback` says why no app took it, and the status is 4 |

## Recent Targets

Metabrowser keeps one list of what you opened lately, which the
[macOS app](guide-macos-app.md#recent-items)’s File > Open Recent shows:

```shell
metab recent list                   # the list, most recently opened first
metab recent list --json            # the same, for a script or another shell
metab recent forget ~/src/project   # remove one entry
metab recent clear                  # empty the list
```

- **What is recorded:** when you serve something, `metab` records it just before it
  prints `Serving`: a folder by its path with symbolic links resolved, or a repository
  by its address. `metab serve FILE` records the file’s folder, with the file as the
  entry’s `target`, where the open pointed, and a GitHub URL records its repository,
  whichever pull request, branch, or file it named.
  The inspection commands (`api`, `show`, `walk`, `diff`, `check`, and `fetch`) record
  nothing.
- **Who records:** a serve records only when you opened it to read: run at a terminal,
  or told to with `METABROWSER_RECORD_RECENT=1`. A serve that an agent, a test, a
  script, or a tool starts reads no terminal, so it records nothing and your list holds
  only your own opens.
  `metab open` tells the server it starts for a browser to record when it would record
  itself. The macOS app records each folder you open itself, with `metab recent add`.
- **Each entry’s mode:** `folder` for your own files as they are on disk, or `mirror`
  for Metabrowser’s cached copy of a repository.
  `metab recent list --json` also gives each entry’s `git`, true for a folder that held
  a `.git` entry, a checkout, when it was last opened, so a menu can draw its Git
  checkout mark without looking at the folder, and false for any other folder and for a
  mirror. A folder opened before this field existed lists it as false until it is opened
  again. No entry records which branch or commit was shown, so a folder reopens on its
  files as they are on disk.
- **Order and length:** opening something again moves its one entry to the front, and
  the oldest entry falls off a full list.
  `metab recent list --json` gives the list’s length as `limit`.
- **Folders that are gone** stay listed until you forget them or open them: the list
  never looks at a listed folder, since a look can raise a macOS privacy prompt or wait
  on a drive that is not there.
- **Repositories with a cleared cache** stay in Open Recent.
  Choosing one opens its original address and clones again if the mirror is missing.
- **`metab recent add TARGET`** records `TARGET` without serving it, for a shell that
  records its own opens, as the macOS app records each one.
- **`METABROWSER_RECORD_RECENT=0`** keeps a `metab` from recording, at a terminal too:
  it serves as usual and leaves the list alone, and `metab recent add` records nothing.
  Set it for a server you start at a terminal for something other than reading, such as
  a benchmark. `metab remote` sets it for the server it starts on the far host, so a
  remote serve enters no list on either machine.

The list is `recent-targets.yml` in the [configuration directory](#storage-locations),
readable only by you.
A list that is damaged is replaced the next time something is opened; one written by a
newer Metabrowser is left alone, and `metab recent list` says to upgrade.

## Remote Directories

> [!WARNING]
> `metab remote` is for browsing trusted filesystems over an SSH tunnel.
> Never expose Metabrowser as a public-facing website; it is not designed or considered
> secure for public internet exposure.
> See the [security policy](../SECURITY.md).

```shell
metab remote example-host /srv/shared-files
metab remote example-host:/srv/shared-files
metab remote example-host /srv/data --ssh-options '-i ~/.ssh/mykey'
metab remote my-vm /data --gcp --zone europe-west1-b --project my-project
```

`metab remote` connects to the host over SSH, starts `metab serve` there on the remote
directory, and tunnels its port back, so the browser stays local and opens at a
`localhost` address.
Give the host and remote path either as two arguments (`HOST PATH`) or as `HOST:PATH`
(with brackets for IPv6 hosts, such as `[::1]:/data`). Ctrl-C closes the tunnel and
stops the remote server, and the remote server also stops when the SSH connection drops.
The remote server is started with `--no-open`, so what crosses the tunnel is gzipped
([Compression](#compression)), whichever release either host runs.

The remote host needs:

- **`metab` installed,** the same Metabrowser version as here, on the remote `PATH` or
  in `~/.local/bin`, where `uv tool install` puts it.
  Without it, the command says that `metab` is not available there.
- **`python3`** on its `PATH`, which picks the remote port.
- **SSH access** from here, as plain `ssh` or `gcloud compute ssh` reaches it.

Options:

- **`--port`:** the first port tried, both locally and on the remote host; each side
  takes its first free port from there up, so several sessions can share a host.
- **`--ssh-options`:** extra flags for plain `ssh`, split as shell words.
  They are not passed to `gcloud`.
- **`--gcp`:** connect with `gcloud compute ssh` instead of `ssh`.
- **`--zone` and `--project`:** the Compute Engine zone and project for `--gcp`.
  `--project` defaults to `METABROWSER_GCP_PROJECT`.
- **`--no-open`:** leave the local browser closed.

The trust flags do not apply to `metab remote`: the remote server runs with its host’s
own defaults and environment.

## Configuration and Environment Variables

### Global Settings

```shell
metab config show                              # effective values, source, and config path
metab config show --json                       # machine-readable definitions and values
metab config get open_in                       # print one effective value
metab config set inventory_max_files 750000    # save an explicit override
metab config reset inventory_max_files         # follow the built-in default again
```

`inventory_max_files` limits discovery coverage per root: the files retained in a folder
inventory and the recursive blob index for a Git revision.
The `INVENTORY_LIMIT` declaration in `user_settings.py` owns its default, accepted
integer domain, help, and application scope.
`metab config show --json` reports that definition beside the effective value and
whether it comes from `default` or `config`. The default comes from
`INVENTORY_MAX_FILES` in `settings.py`.

Defaults remain in code.
Listing settings, browsing, and reading configuration never save them.
Only an intentional `metab config set` saves an override in `config.yml`’s `config`
mapping.
Saving the built-in default or running `metab config reset` removes that key; if
no configuration exists, neither operation creates it.
A hand-edited null means unset, and reading it leaves the file alone.
Writes take the configuration directory’s lock, read the latest record, validate it, and
atomically publish it, preserving unrelated settings, unknown keys, and comments.
Existing `open_in` and `present_browser` preferences retain their own behavior.

Inventory consumers read only private operator configuration, never a repository’s
configuration. If operator storage is absent, unsafe, or unavailable, they use the
built-in default without creating or repairing files.
`metab config show` reports unsafe or unavailable storage with repair guidance.
Malformed YAML and invalid present overrides still raise errors.

Changes apply to new inventories, Git revision sources, and walks.
Restart running servers to use a changed value; in the macOS app, use **File → Restart
Server** with the selected `metab`. The setting is global to that CLI’s configuration
directory, including servers the app starts.
A repository, request, or automatic machine check cannot raise it.
Remote servers use the remote host’s configuration.

Choose a positive integer.
The upper accepted value is JavaScript’s largest exactly representable integer because
browser envelopes report the limit as a JSON number; it is not a measured or supported
indexing capacity. Higher limits consume more memory and discovery time, and the
[scale benchmark](benchmark-scale.md) records measured costs.
[Large-tree performance](project/specs/active/plan-2026-08-21-load-time-performance.md)
remains active work.
Discovery coverage is independent of per-request page/work budgets, Git output byte
bounds, and browser view limits; changing it leaves those controls in force.
See [Current Limits](arch-large-content-rendering.md#current-limits).

A malformed `inventory_max_files` override makes its consumers fail with a setting
error. `metab config reset inventory_max_files` removes that override while validating
all remaining configuration.
A malformed YAML document, future config format, or invalid unrelated preference must be
repaired separately; the command leaves that record intact.

### Storage Locations

| What | Default on macOS and Linux | Flag | Variable |
| --- | --- | --- | --- |
| Cache: mirrors and pull-request records | `~/.cache/metabrowser` | `--cache-dir DIR` | `METABROWSER_CACHE_DIR` |
| Configuration: `config.yml` | `~/.config/metabrowser` | `--config-dir DIR` | `METABROWSER_CONFIG_DIR` |

A flag takes precedence over its variable, and `metab open` refuses `--config-dir`
([Turning Browser Delivery Off](#turning-browser-delivery-off)). Without either,
`XDG_CACHE_HOME` and `XDG_CONFIG_HOME` choose the base directories, with `/metabrowser`
appended. A variable must be a nonempty absolute path with no `..`; a flag may be
relative to the current directory.
The two directories may not overlap.

Serving a folder reads its inventory setting without creating a cache or `config.yml`;
it creates the configuration directory, owner-only, for the one file it writes there,
the recent targets.
The first repository cloned creates the cache, owner-only, and writes
`config.yml` if it is missing.
`config.yml` records the cache format it was written for.
Settings commands also create `config.yml` when saving an override.
Metabrowser keeps the keys and comments you add, and refuses keys that look like
credentials. If the file cannot be parsed, Metabrowser names it and exits without
replacing it: move it aside and start again.
A newer format leaves the directory intact and asks you to upgrade Metabrowser.
For an unpinned PyPI install managed by uv, run `uv tool upgrade metabrowser` and retry.
For a pinned install, repeat the original
[installation command](guide-installation.md#install-metab) with a compatible version.
If only a development build supports that format, use that build or give the older CLI a
separate cache with `--cache-dir`. `metab doctor` reports the same format mismatch.
A cache an older release wrote is migrated the first time a repository in it is opened.
Migration preserves the downloaded mirrors.
Stop older `metab` processes before migrating a shared cache and give the new CLI write
access for the first open.
[The repository cache](project/architecture/arch-repository-stores.md) describes the
layout and how to resolve each migration error.

GitHub catalogs are separate from the mirrors.
Since 0.19.0 each provider format has its own store.
Two builds can use different stores even when they have the same SQLite schema.
On first use, a new store can copy a compatible catalog and recent payloads from an
earlier one. The original store remains available on rollback.
Changes made in either store after that copy stay there.
A cache reset or cleanup can remove data needed offline.
See [Upgrade and Roll Back](guide-installation.md#upgrade-and-roll-back).

### Repository Cache Cleanup

`metab cache list` reports the source and store identities, sizes, and recorded
activity. Use the same `--cache-dir` and `--config-dir` as the app or server whose cache
you want to inspect.

```shell
metab cache list --json
metab cache clean --older-than 30d --min-size 100m
metab cache clean --store STORE_KEY --apply
metab cache clean --fonts --apply
metab cache clean --all
```

`metab cache clean` previews the selected entries.
Pass `--apply` to permanently remove them.
Use exact keys from `metab cache list`, age and size thresholds, `--fonts`, or `--all`.
With both thresholds an entry must satisfy both.
The preview reports safety checks that would block removal.
Apply checks the current selection again.
The age is recorded cache activity.
Allocation is an estimate of the bytes held by the entry.
Use the disk’s free-space reading to confirm how much space you recovered.

Close Metabrowser sessions using the cache before applying.
Whole-cache cleanup clears repository, provider, staging, plugin, and font payloads and
preserves configuration, recent targets, and application state.
Both `--fonts` and `--all` remove downloaded binaries under `fonts/blobs/` and keep
installed definitions, manifests, and locks.
Use `metab font remove <id>` to delete an installed definition and its manifest.
After cleanup, opening a repository fetches its mirror again.
Cached comparisons and revisions that the origin no longer serves may be lost.

For a recognized older cache you cannot reopen with the upgraded build, stop all older
app and CLI processes using it, then run
`metab cache clean --all --apply --admit-legacy`. Use a separate cache root for older
builds you launch later.
Legacy admission can run offline without cloning.

### Font Themes and Local Font Cache

The `metab font` commands and `metab cache clean --fonts` require a build newer than
0.19.0. Check `metab font pull --help` for `--builtins-only` before using it in
automation.

Metabrowser ships seven curated fontsets (`kpress`, `public` as the default, `hanken`,
`hyperlegible`, `noto`, `plex`, and `system`) defined by the `Fontset/v1` schema
(`src/metabrowser/fonts/schema.py`), supporting per-role `size_adjust`, OpenType
features, and `unicode-range` glyph overrides (such as `public`’s `Arimo` and
`hyperlegible`’s `Radio Canada` `U+0030-0039` numeral overrides).
Pull curated or custom `.fontset.yml` / `.fontset.json` definitions into the
content-addressed local cache (`application_cache() / "fonts"`) so pages serve every
`.woff2` binary same-origin from `/api/fonts/blobs/` under `"<Family> (mb cache)"`
`@font-face` names with zero external network requests:

```shell
metab font list
metab font show noto
metab font pull --all
metab font validate path/to/custom.fontset.yml
metab font export --format json
metab font remove noto
```

`metab font pull --all` includes installed custom fontsets and edited built-ins.
Use `metab font pull --all --builtins-only` to download only unedited built-ins.
The macOS app uses this narrower selection for automatic downloads.

`metab font export --format json` writes a deterministic JSON catalog of all curated
built-in fontsets (including `contract`, `default`, `schema_sha256`, `builtin_order`,
and each fontset’s `sources_digest` and validated `Fontset/v1` definition) for
downstream tools and sync scripts.

The local cache under `<application_cache()>/fonts/` follows a versioned read-only
cross-tool layout: `blobs/<64-hex-sha256>.woff2` (immutable content-addressed binaries),
`manifests/<id>.yml` (`schema_version: 1` face tables keyed by `sources_digest`), and
`installed/<id>.fontset.yml` (editable definitions).
Downstream tools may read `manifests/` and `blobs/` read-only while leaving writes to
`metab font pull`.

Editable copies of pulled fontsets live under
`application_cache() / "fonts/installed/<id>.fontset.yml"`. Editing weights, sizes,
heading layers, or OpenType features takes effect on browser reload without restarting
the server; editing a font URL marks the fontset `stale` and re-pulls updated blobs
while sweeping unreferenced `.woff2` files.
Each built-in manifest records the `packaged_sha256` of the original editable copy.
While that copy matches its digest, Metabrowser uses the latest packaged defaults.
Normal pulls and macOS background downloads leave the editable file in place across
upgrades.
If you edit it during a pull, the pull keeps your edit and the previous offline
fonts. Retry the pull to download fonts for the new definition.
Importing a separate file with `metab font pull <path>` replaces the installed
definition with the same ID. Keep a separate copy of custom definitions if you clear the
cache directory by hand.
Run `metab font pull <id> --reset` to restore a built-in fontset’s packaged defaults.

If the font cache is unavailable, pages still open with bundled fonts.
Metabrowser verifies the size and digest of each cached font before serving it.
Run `metab font pull <id>` while online to replace missing or damaged downloads.
Offline mode also blocks a download if the cache changes during a pull.

If a pull would exceed a directory’s entry limit, it stops before installing files.
Back up your edits and run `metab font remove <id>` for an unused fontset.
Removal by ID works even if an overfull directory prevents listing the installed sets.
To clear downloaded files while keeping your definitions, use
`metab cache clean --fonts --apply`.

If Metabrowser can’t verify every manifest, it keeps unused font files after a pull or
removal. Restore access and run `metab font pull <id> --force` online to rebuild the
affected manifest and retry cleanup.

### Content Trust

Three switches set how far served content is trusted:

| Flag | Variable | Effect |
| --- | --- | --- |
| `--untrusted` | `METAB_UNTRUSTED=1` | The conservative profile: active content and mutations off |
| `--no-active-content` | `METAB_ACTIVE_CONTENT=0` | Markdown renders as inert markup, the page carries a strict Content-Security-Policy, and `/raw` runs no scripts |
| `--allow-edits` | `METAB_ALLOW_EDITS=1` | Publishes the mutations capability; no route writes yet |

By default active content is on and mutations are off.
A variable accepts `1`, `true`, `yes`, or `on`, and `0`, `false`, `no`, or `off`. A flag
beats the environment: `--untrusted` stays conservative whatever the variables say, and
only `--untrusted --allow-edits` lifts part of it.
Within the environment alone, `METAB_ACTIVE_CONTENT=1` and `METAB_ALLOW_EDITS=1`
override `METAB_UNTRUSTED=1`. The switches apply to `metab serve`, `metab api`,
`metab show`, and `metab check`, and a Git source is always untrusted.
The [content-trust model](project/architecture/arch-server-and-content.md) explains what
each protects against.

### Environment Variables

Every variable is read from the process environment, so export it in the shell that runs
`metab`. The [`.env` files](#env-files) below supply only two of them.

| Variable | What it sets |
| --- | --- |
| `METAB_UNTRUSTED`, `METAB_ACTIVE_CONTENT`, `METAB_ALLOW_EDITS` | [Content trust](#content-trust) |
| `METABROWSER_CACHE_DIR`, `METABROWSER_CONFIG_DIR` | [Storage locations](#storage-locations) |
| `METABROWSER_ALLOWED_HOSTS` | Comma-separated host names the server accepts besides the one it binds, for reaching it by another trusted name; see the [security policy](../SECURITY.md) |
| `METABROWSER_PLUGINS_DIRS` | Plugin directories, separated by `:`, loaded before any `--plugins-dir` |
| `METABROWSER_RECORD_RECENT` | `1` makes a serve record its root as a [recent target](#recent-targets) without a terminal; `0` keeps a serve, and `metab recent add`, from recording; unset, a serve records only at a terminal |
| `METABROWSER_ORIGIN_STORE` | `0` keeps a repository folder, served or opened with `metab api`, `metab show`, or `--ref`, from keeping a store of its origin’s branches and tags, so the folder lists its own remote-tracking branches and nothing is fetched for it; a refresh asked of it is refused, as a folder’s with no store is. A reader’s comparison of a pull request still makes the store, which fetches from the origin |
| `METABROWSER_LOG_LEVEL` | Log verbosity, as `--log-level`, which overrides it |
| `METABROWSER_REQUEST_LOG` | `verbose` logs every request with its arrival and completion times |
| `METABROWSER_SLOW_SERVER_MS` | The time, in milliseconds, past which a request is logged as slow, 2,000 by default |
| `METABROWSER_DEBUG` | `1` enables the `/_debug/tasks` and `/_debug/inventory` diagnostics |
| `METABROWSER_CACHE_RESERVE_MB` | The free space, in megabytes, a first clone leaves on the cache volume, 1000 by default; a first clone is refused before it starts when the volume has less free, or when GitHub reports a repository that would leave less |
| `METABROWSER_GCP_PROJECT` | The default `--project` for `metab remote --gcp` |
| `METABROWSER_INVENTORY_PROVIDER` | The inventory engine; this build ships `python` alone, the default |
| `METABROWSER_TEXT_PREVIEW_BYTES`, `METABROWSER_TEXT_PREVIEW_MAX_BYTES`, `METABROWSER_HIGHLIGHT_MAX_BYTES` | Text loading and highlighting budgets, in bytes |
| `METABROWSER_INERT_RENDER_DEADLINE_MS` | How long one untrusted Markdown document may take to render, in milliseconds and at least 1, before its source is shown instead |
| `METABROWSER_BINARY_PREVIEW_BYTES`, `METABROWSER_BINARY_PREVIEW_MAX_BYTES`, `METABROWSER_BINARY_PREVIEW_MAX_CHUNK_BYTES` | Byte-view budgets, in bytes |
| `STRUCTURED_PARSE_MAX_BYTES`, `STRUCTURED_CACHE_SIZE` | JSON and YAML tree-view budgets: the largest file parsed, in bytes, and how many parses are kept |
| `METABROWSER_OPEN_IN` | Where `metab open` opens a target, `auto`, `app`, or `browser`, as `--open-in`, which overrides it; see [choosing the app or a browser](#choosing-the-app-or-a-browser) |
| `METABROWSER_APP_BUNDLE_ID` | The app `metab open` hands a target to, as `--app-bundle-id`, which overrides it |
| `METABROWSER_ALLOW_UNINSTALLED_APP` | `1` lets `metab open` hand a target to an app outside the install locations, such as a development build |
| `METABROWSER_METAB` | Read by the [macOS app](guide-macos-app.md), not by `metab`: the `metab` the app runs |

[Rendering large content](arch-large-content-rendering.md) explains the rendering
budgets and what sets each one.
Git and `gh` read their own environment, as
[installation](guide-installation.md#git-and-github-setup) describes.

### `.env` Files

`metab` looks for `.env` and `.env.local` in the current directory and each directory
above it, and takes only `METABROWSER_LOG_LEVEL` and `METABROWSER_REQUEST_LOG` from
them; an exported value wins.
A repository you browse can hold its own `.env`, so a file cannot change trust, plugins,
hosts, budgets, or what runs; Metabrowser warns when it ignores one of its own names
there.

## Agent Skill (`metab skill`)

```shell
metab skill install --global              # install or update ~/.agents/skills/metabrowser (default)
metab skill install --project             # install or update ./.agents/skills/metabrowser
metab skill install --global --claude     # also link ~/.claude/skills/metabrowser
metab skill install --dir ./custom-skills # install into ./custom-skills/metabrowser
metab skill status --json                 # check bundled digest vs. installed copies
metab skill show                          # print the bundled SKILL.md verbatim
metab skill uninstall --global            # remove only the managed metabrowser skill directory
```

`metab` bundles the complete `metabrowser` Agent Skill (`SKILL.md` and
`agents/openai.yaml`) inside its package so installing and updating the skill needs no
external installer and stays matched to your CLI version.

- **Scope:** `install` and `uninstall` default to `--global`
  (`~/.agents/skills/metabrowser`). Pass `--project` from the repository root for
  `./.agents/skills/metabrowser`, or `--dir <path>` to install into
  `<path>/metabrowser`. Choose at most one scope flag.
- **Claude harness link (`--claude`):** with `--global` or `--project`, also maintains a
  relative symbolic link at `~/.claude/skills/metabrowser` or
  `./.claude/skills/metabrowser` pointing to the `.agents/skills/metabrowser` directory
  (falling back to an atomic directory copy if symbolic links are unsupported).
  When `~/.claude/skills` (or `./.claude/skills`) is itself symlinked to the
  corresponding `.agents/skills` directory, both paths are treated as one shared
  physical installation.
- **Atomic publication, ownership receipt, and `--force`:** `install` stages the
  complete bundle and a `.metab-skill-manifest.json` ownership receipt (recording exact
  relative paths and SHA-256 digests) in a sibling temporary directory, validates
  `SKILL.md` frontmatter (`name` and `description`), relative links, and
  `agents/openai.yaml`, swaps any intact managed directory to a sibling rollback path,
  moves the staged bundle into place, and restores the previous copy on any failure.
  Both `install` and `uninstall` verify every file on disk against
  `.metab-skill-manifest.json`: intact managed copies update or uninstall automatically,
  while locally modified directories (edited or extra files) or unowned same-name skill
  directories without a receipt are refused by default so local work is preserved; pass
  `--force` to overwrite or remove them.
  Unrelated non-skill directories and foreign symbolic links are always refused.
- **Idempotence and status:** re-running `metab skill install` reports `installed`,
  `updated`, or `unchanged`. `metab skill status` reports the bundled version and
  SHA-256 digest alongside each location’s state (`not_installed`, `current`,
  `outdated`, `modified`, or `unmanaged`), including `.claude/skills/metabrowser` when
  present as a separate location.
- **Global options:** `metab skill` supports `--format text|json|yaml`, `--json`,
  `--yaml`, and `--color`, and rejects `--cache-dir` and `--config-dir`.

## Checking for Updates (`metab updates`)

```shell
metab updates                    # check local app compatibility and cached latest releases
metab updates --refresh          # bypass the local cache and query PyPI and metabrowser.dev
metab updates --offline          # evaluate only installed versions without network requests
metab updates --json             # print the structured update report for scripts or the macOS app
```

`metab updates` compares your installed `metab` CLI and `Metabrowser.app` versions
against both local compatibility minimums (offline) and the latest published releases on
PyPI and `https://metabrowser.dev/releases.json`.

- **Local offline checks:** compares the installed `metab` CLI against the installed
  macOS app’s required minimum CLI version (`--app-version` and `--app-min-cli` supply
  explicit values, as the macOS app does from **Metabrowser > Check for Updates…** and
  **Settings > Updates**). Local checks never fail when offline.
- **Remote checks and caching:** queries PyPI for the latest `metabrowser` wheel and
  `https://metabrowser.dev/releases.json` for the latest signed macOS disk image with a
  short bounded timeout, caching remote results under `<cache-dir>/update-check.json`
  for one hour. Pass `--refresh` to bypass the cache, or `--offline` (or set
  `METABROWSER_OFFLINE=1`) to skip remote queries completely.
- **Recommendation priority:** native macOS app updates appear first (highest priority,
  linking to `https://metabrowser.dev` with quit-and-replace guidance), followed by a
  required CLI upgrade when `metab` is behind the installed app’s minimum, followed by
  optional newer CLI releases on PyPI.
- **Global options:** `metab updates` supports `--format text|json|yaml`, `--json`,
  `--yaml`, `--color`, and `--cache-dir`, and rejects `--config-dir`.

## Why the Data Commands Exist

Every route the browser uses is reachable from `metab` and pinned by a golden
transcript, so a change to a route’s answer shows up as a readable diff, and an agent or
a script gets the browser’s answer as structured output.
[CLI and functional UI parity](../AGENTS.md#cli-and-functional-ui-parity) states the
rule, and [working with agents](guide-working-with-agents.md) shows the commands in use.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
