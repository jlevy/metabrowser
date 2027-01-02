---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
patterns:
  ROOT_ARG: '\[ROOT\]'
  WORDS: '~\d+(?:\.\d+k)? words'
  # A checkout appends how far past the tag it is and whether it is dirty,
  # which changes on every commit; the elision covers both forms.
  VERSION: '\d+[^\s]*( \([^)]*\))?'
---
# Golden tests: top-level CLI surface

Console goldens for the subcommand `metab` CLI per
`tbd guidelines golden-testing-guidelines`. Regenerate after an intended change with
`make golden-update` and review the diff.

## Test: --help shows the grouped subcommand surface

```console
$ metab --help
Usage: metab [OPTIONS] COMMAND [ARGS]...

  Browse local files, Git history, and GitHub pull requests in the macOS app, a browser,
  or the terminal.

Global Options:
  --format <fmt>       Output format: text, json, yaml (default: text).
  --json               Output structured JSON (shorthand for --format json).
  --yaml               Output structured YAML (shorthand for --format yaml).
  --color <when>       Colorize output: auto, always, never (default: auto).
  --cache-dir <path>   Override repository cache directory (METABROWSER_CACHE_DIR).
  --config-dir <path>  Override configuration directory (METABROWSER_CONFIG_DIR).
  --log-level <level>  Log verbosity: debug, info, warning, error, critical.
  --version            Show version and exit.
  -h, --help           Show this message and exit.

Viewing & Serving:
  open      Open a folder, file, or GitHub URL in the Mac app or a browser.
  serve     Serve a target on a local HTTP server until stopped.
  remote    Serve a remote directory through an SSH or GCP tunnel.
  fetch     Clone or refresh a Git/GitHub source into the cache.

Inspecting Data:
  show      Show route, kind, views, and model for one selection.
  api       Issue one /api/ route in-process without a listening port.
  walk      Walk a local directory inventory (text, JSON, YAML).
  diff      Compute a change set, patch hunks, or apply check.

State & Extensions:
  config    Manage global settings (show, get, set, reset).
  cache     Manage the repository cache (list, clean).
  font      Manage font themes (list, show, pull, validate, export, remove).
  recent    Manage recent targets (list, add, forget, clear).
  plugins   Inspect discovered plugins (list, show).
  backends  Manage plugin backends (ps, attach, detach, check).
  logs      Inspect or open Metabrowser's own event log.
  skill     Install, inspect, or remove the bundled agent skill.

Diagnostics & Docs:
  doctor    Diagnose runtime, Git, gh, storage, app handoff, and plugins.
  updates   Check for metab CLI and macOS app updates.
  check     Run the in-process navigation API smoke check without a browser.
  docs      List or read bundled manuals.
  help      Display help for any command.

Quick Start:
  metab open .                                 Open in Mac app (if found) or browser
  metab open . --open-in browser               Force browser (--open-in app for app)
  metab serve . --no-open                      Serve locally without opening a browser
  metab open https://github.com/owner/repo/pull/123
  metab show README.md                         Inspect how Metabrowser renders a file
  metab api /api/routes --json                 List all server API routes
  metab doctor                                 Check setup, tools, and app handoff

Run `metab help <command>` for command options, or `metab docs` for full manuals.
Guide: https://github.com/jlevy/metabrowser/blob/main/docs/reference-cli.md
? 0
```

## Test: bare invocation prints the same help and exits 0

The full help is pinned once, above.
This test asserts only the relationship, so a help change is a single diff: any line
where the two outputs differ is printed and fails the transcript.
Each command writes to a file so its own exit status is the one printed.

```console
$ metab > bare.txt; echo "metab: exit $?"; metab --help > help.txt; echo "metab --help: exit $?"; diff bare.txt help.txt && echo "identical"
metab: exit 0
metab --help: exit 0
identical
? 0
```

## Test: --version

```console
$ metab --version
metab [VERSION]
? 0
```

## Test: discover and read installed manuals

```console
$ metab docs > manual-topics.txt
? 0
```

```console
$ awk '{$1 = $1; print}' manual-topics.txt
Manuals (`metab docs <topic>`):
installation [WORDS] Install the CLI, the Mac app, or the skill
concepts [WORDS] Roots, sources, addresses, models, and views
design [WORDS] Metabrowser system design principles
cli [WORDS] Command-line modes, configuration, and exit status
agent-workflows [WORDS] Choose an agent workflow
present [WORDS] Open a page for someone in the app or a browser
inspect [WORDS] Inspect files, logs, and comparisons from the CLI
review-workflow [WORDS] Read changes and publish a review guide
pull-requests [WORDS] Pull-request and stack comparisons
guided-review [WORDS] Use and write pull-request and stack guides
files [WORDS] File, folder, search, and live-update views
history [WORDS] Git revisions, history, and diffs
sessions [WORDS] Agent session and log views
working-with-agents [WORDS] Ask an agent to show or inspect content
macos [WORDS] Use the native Mac app and choose its runtime
keyboard [WORDS] Navigate and act with keyboard controls
plugin-quickstart [WORDS] Build and validate a first plugin
plugins [WORDS] Plugin manifests, browser SDK, and data hooks
? 0
```

```console
$ metab docs concepts > concepts.md
? 0
```

```console
$ head -1 concepts.md
# Metabrowser Concepts
? 0
```
