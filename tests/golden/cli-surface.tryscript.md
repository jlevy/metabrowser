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

Console goldens for the flat `metab` command per
`tbd guidelines golden-testing-guidelines`. Regenerate after an intended change with
`make golden-update` and review the diff.

## Test: --help shows the full mode-grouped option surface

```console
$ metab --help

 Usage: metab [OPTIONS] [ROOT_ARG]

 Browse local files from your web browser, with extensible plugin-based
 rendering of Markdown, code, JSON, YAML, logs, and other files.

 Serving is the default: `metab .` serves the current directory and opens
 it in your browser. Select another operation with a mode flag.

 Data modes read the same server the browser reads, without a browser or a
 listening port: --api issues one route, --show reports the four layers
 behind one selection, --walk dumps the inventory, --diff shows a change
 set. A file:// or https:// Git source, or a GitHub web URL, is served, shown,
 or checked at the commit it selects under the untrusted profile; --no-serve
 only acquires it into the cache. Diagnostics: --check-api, --plugins,
 --plugin, --doctor.
 Remote serving: --remote. --present opens ROOT in the macOS app or a browser.
 --event-log opens Metabrowser's own event log.
 Recent targets: --recent, --recent-add, --recent-forget, --recent-clear.
 Repository cache: --cache-list and --cache-clean.

╭─ Arguments ──────────────────────────────────────────────────────────────────╮
│   [root]      TEXT  Root directory to serve, check, or walk; a file may be   │
│                     served directly. https, ssh, and file:// clone URLs and  │
│                     GitHub web URLs are Git sources, not local paths. An     │
│                     https:// or file:// source is acquired into the cache    │
│                     and opened at the commit its URL selects, or its default │
│                     branch's, always untrusted; --no-serve only acquires it; │
│                     ssh stays closed. With no ROOT and no mode, prints help. │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --help-topic        TOPIC  Read an installed manual. Use 'index' for the     │
│                            topic list.                                       │
│ --version                  Show the installed version and exit.              │
│ --help                     Show this message and exit.                       │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Shared by multiple modes (each option names its modes) ─────────────────────╮
│ --cache-dir                PATH              Exact cache directory;          │
│                                              overrides METABROWSER_CACHE_DIR │
│                                              and XDG_CACHE_HOME.             │
│ --config-dir               PATH              Exact configuration directory;  │
│                                              overrides                       │
│                                              METABROWSER_CONFIG_DIR and      │
│                                              XDG_CONFIG_HOME.                │
│ --checkout                 PATH              Borrow objects from this        │
│                                              checkout of the Git source      │
│                                              instead of cloning, so only     │
│                                              what it lacks is fetched.       │
│                                              Remembered from then on; never  │
│                                              written to. Applies when        │
│                                              serving, --api, --show,         │
│                                              --check-api, and --no-serve on  │
│                                              a Git source.                   │
│ --ref                      NAME              Open a local checkout on this   │
│                                              branch, tag, remote-tracking    │
│                                              branch, or commit ID, read from │
│                                              its Git objects, where it would │
│                                              open on its working tree.       │
│                                              Nothing is checked out or       │
│                                              written. ROOT must be the       │
│                                              repository's root. Applies when │
│                                              serving and to --api, --show,   │
│                                              and --check-api.                │
│ --event-log                                  Open Metabrowser's own event    │
│                                              log: ROOT is the directory a    │
│                                              served metab writes it to       │
│                                              (under METABROWSER_STATE_DIR,   │
│                                              else                            │
│                                              XDG_STATE_HOME/metabrowser,     │
│                                              else                            │
│                                              ~/.local/state/metabrowser),    │
│                                              and serving opens its newest    │
│                                              segment as spans and latencies. │
│                                              Applies when serving and to     │
│                                              --api, --show, --walk, and      │
│                                              --check-api.                    │
│ --path                     TEXT              Serve and present: relative     │
│                                              path from ROOT to select on     │
│                                              launch. Walk: subtree for a     │
│                                              JSON/YAML all-at-once tree      │
│                                              envelope. Remote: remote        │
│                                              directory to serve (required).  │
│ --no-open                                    Don't auto-open the browser     │
│                                              (serve and remote modes).       │
│ --plugins-dir              PATH              Extra plugin directory; each    │
│                                              subdirectory containing         │
│                                              manifest.toml is loaded. May be │
│                                              passed multiple times. Combines │
│                                              additively with the             │
│                                              METABROWSER_PLUGINS_DIRS env    │
│                                              var (env-var dirs first, then   │
│                                              CLI; deduped). Applies when     │
│                                              serving, checking APIs, issuing │
│                                              --api or --show, and to the     │
│                                              plugin modes.                   │
│ --log-level                LEVEL             Log verbosity: DEBUG, INFO,     │
│                                              WARNING, ERROR, CRITICAL. DEBUG │
│                                              traces the inventory walker     │
│                                              (rewalk targets + resolved      │
│                                              paths). Overrides               │
│                                              METABROWSER_LOG_LEVEL. Applies  │
│                                              when serving, walking, issuing  │
│                                              --api or --show, checking APIs, │
│                                              or acquiring with --no-serve.   │
│ --untrusted                                  Conservative content-trust      │
│                                              profile: turn active content    │
│                                              off, as --no-active-content     │
│                                              does, and keep mutations off.   │
│                                              Individual flags override it.   │
│                                              Env: METAB_UNTRUSTED=1. Applies │
│                                              when serving and to --api,      │
│                                              --show, and --check-api.        │
│ --no-active-content                          Turn active content off:        │
│                                              Markdown renders as inert       │
│                                              markup, the page carries a      │
│                                              strict Content-Security-Policy, │
│                                              and /raw omits allow-scripts    │
│                                              from its sandbox. Env:          │
│                                              METAB_ACTIVE_CONTENT=0. Applies │
│                                              when serving and to --api,      │
│                                              --show, and --check-api.        │
│ --allow-edits                                Publish the mutations           │
│                                              capability as on. No write      │
│                                              route consumes it yet. Env:     │
│                                              METAB_ALLOW_EDITS=1. Overrides  │
│                                              --untrusted for mutations.      │
│                                              Applies when serving and to     │
│                                              --api, --show, and --check-api. │
│ --format                   FORMAT            Output format: text (human      │
│                                              report) | json | yaml. Walk and │
│                                              diff: json/yaml dump the exact  │
│                                              data the browser consumes.      │
│                                              Show: json reports the four     │
│                                              layers as an object. Present:   │
│                                              json prints the target or the   │
│                                              report as one object. Api: json │
│                                              or yaml prints the envelope     │
│                                              alone, so stdout parses; unset  │
│                                              prints the route and status     │
│                                              above it, as JSON.              │
│                                              [default: text]                 │
│ --min-size                 SIZE              Walk and cache: select items at │
│                                              least this large. Bytes or a    │
│                                              k/m/g suffix (10m).             │
│ --index-timeout            SECONDS [x>=0.1]  Maximum time to wait for the    │
│                                              inventory to finish. Applies to │
│                                              --api, --show, and --check-api. │
│                                              [default: 60.0]                 │
│ --json                                       Emit structured JSON (plugin    │
│                                              modes, --recent, and            │
│                                              --settings).                    │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Modes (default: serve ROOT) ────────────────────────────────────────────────╮
│ --settings                    List global settings and their defaults; use   │
│                               --set or --reset to change one.                │
│ --walk                        Walk ROOT with the inventory walker and dump   │
│                               the result (no server).                        │
│ --diff                 SPEC   Show a change set: BASE..TARGET, one revision  │
│                               (against its first parent), or a .patch/.diff  │
│                               file under ROOT.                               │
│ --api                  ROUTE  Issue one /api/ route through the real request │
│                               stack and print the normalized envelope (no    │
│                               browser, no listening port).                   │
│ --show                 PATH   Report the four layers for one selection:      │
│                               route, kind, views, and a model summary.       │
│ --check-api                   Run the navigation API scenario without a      │
│                               browser or listening port.                     │
│ --no-serve                    Acquire a file:// or https:// Git source into  │
│                               the cache without starting a server.           │
│ --remote               HOST   SSH into HOST, start metab there, and tunnel   │
│                               it to localhost. Pass the remote directory     │
│                               with --path.                                   │
│ --plugins                     List every discovered plugin.                  │
│ --plugin               NAME   Print the full resolved manifest for one       │
│                               plugin.                                        │
│ --doctor                      Diagnose the runtime, Git, GitHub CLI, paths,  │
│                               and plugins. Show remedies for setup issues.   │
│                               Use --json for automation; blocking problems   │
│                               exit nonzero.                                  │
│ --present                     Hand ROOT, a folder, a file, or a GitHub URL,  │
│                               to the Metabrowser macOS app through           │
│                               LaunchServices and report what was sent.       │
│                               Clones and serves nothing. Exit 3 when ROOT    │
│                               cannot be presented, 4 when no app takes it, 5 │
│                               when LaunchServices could not be asked or      │
│                               refused it.                                    │
│ --recent                      List the recent targets: the folders and       │
│                               repositories opened lately, most recent first. │
│                               A serve records its ROOT when run at a         │
│                               terminal or with METABROWSER_RECORD_RECENT=1.  │
│ --recent-add                  Record ROOT as a recent target, as serving it  │
│                               would, without serving.                        │
│ --recent-forget               Remove ROOT from the recent targets.           │
│ --recent-clear                Empty the list of recent targets.              │
│ --cache-list                  Inspect repository cache entries, their        │
│                               allocated size, and recorded age.              │
│ --cache-clean                 Preview selected repository cache removals.    │
│                               Add --apply to delete them.                    │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Settings (--settings) ──────────────────────────────────────────────────────╮
│ --set          NAME VALUE  Save a global setting (--settings only). Saving   │
│                            its default removes the override.                 │
│ --reset        NAME        Remove one global setting override (--settings    │
│                            only).                                            │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Diff (--diff SPEC) ─────────────────────────────────────────────────────────╮
│ --diff-patch        PATH  Print one changed file's hunks from the comparison │
│                           (--diff only).                                     │
│ --diff-check              Run the apply oracle: rebuild the target tree and  │
│                           compare hashes (--diff only).                      │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ API (--api ROUTE) ──────────────────────────────────────────────────────────╮
│ --data        FILE  Send FILE as the request body, making the request a POST │
│                     (--api only). - reads it from standard input.            │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Repository cache (--cache-list / --cache-clean) ────────────────────────────╮
│ --older-than          DAYS  Select entries last used more than this many     │
│                             days ago (e.g. 30d).                             │
│ --source              SLUG  Select this exact cache source. Repeatable.      │
│ --store               KEY   Select this exact Git store. Repeatable.         │
│ --all                       Select every managed cache payload.              │
│ --apply                     Permanently remove the selected payloads from an │
│                             idle cache.                                      │
│ --admit-legacy              Allow whole-cache cleanup on a recognized older  │
│                             layout after stopping old clients.               │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Serve ──────────────────────────────────────────────────────────────────────╮
│ --port               INTEGER RANGE               Server port.                │
│                      [1<=x<=65535]               [default: 8411]             │
│ --host               TEXT                        Host to bind to. A concrete │
│                                                  value is automatically      │
│                                                  permitted by the            │
│                                                  Host-header allowlist;      │
│                                                  wildcard binds (0.0.0.0,    │
│                                                  ::) use loopback for the    │
│                                                  local URL, and additional   │
│                                                  trusted names can be        │
│                                                  allowed with                │
│                                                  METABROWSER_ALLOWED_HOSTS   │
│                                                  (see SECURITY.md).          │
│                                                  [default: 127.0.0.1]        │
│ --exit-on-eof                                    Stop serving when stdin     │
│                                                  closes, as it does when the │
│                                                  process that started the    │
│                                                  server and holds its stdin  │
│                                                  exits, even by crashing. It │
│                                                  also marks the macOS app's  │
│                                                  start: on a loopback bind,  │
│                                                  outside a remote session, a │
│                                                  loopback client is then     │
│                                                  sent its answers            │
│                                                  uncompressed.               │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Walk (--walk) ──────────────────────────────────────────────────────────────╮
│ --stream       --all-at-once                          Streaming emits one    │
│                                                       walker record per line │
│                                                       (json→JSONL, yaml→doc  │
│                                                       stream), in walk order │
│                                                       (the SSE upsert        │
│                                                       surface). All-at-once  │
│                                                       emits the full         │
│                                                       /api/tree envelope.    │
│                                                       Ignored for --format   │
│                                                       text.                  │
│                                                       [default: all-at-once] │
│ --detail                        LEVEL                 Text-report detail:    │
│                                                       summary | dirs | all   │
│                                                       (only with --format    │
│                                                       text).                 │
│                                                       [default: all]         │
│ --max-depth                     INTEGER RANGE [x>=0]  Max walk depth.        │
│                                                       [default: 20]          │
│ --max-files                     INTEGER RANGE [x>=1]  Max files before       │
│                                                       truncation for this    │
│                                                       walk; otherwise use    │
│                                                       the global             │
│                                                       inventory_max_files    │
│                                                       setting.               │
│ --type                          TOKEN                 Keep only files of     │
│                                                       this type: an          │
│                                                       extension (.md,        │
│                                                       .min.js) or a whole    │
│                                                       filename (README).     │
│                                                       Repeatable, or         │
│                                                       comma-separated.       │
│ --age                           WINDOW                Keep only files        │
│                                                       modified within a      │
│                                                       window: live, 1h, 24h, │
│                                                       7d, 30d.               │
│ --ignored      --no-ignored                           Include gitignored     │
│                                                       entries in the         │
│                                                       filtered result.       │
│                                                       [default: ignored]     │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Remote (--remote) ──────────────────────────────────────────────────────────╮
│ --base-port          INTEGER RANGE               Starting port for local +   │
│                      [1<=x<=65535]               remote port search (walks   │
│                                                  upward).                    │
│                                                  [default: 8411]             │
│ --ssh-options        TEXT                        Extra SSH flags (e.g. '-i   │
│                                                  ~/.ssh/mykey').             │
│ --gcp                                            Use gcloud compute ssh      │
│                                                  instead of plain ssh.       │
│ --zone               TEXT                        GCP zone (only with --gcp). │
│                                                  [default: us-central1-b]    │
│ --project            TEXT                        GCP project (only with      │
│                                                  --gcp).                     │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Present (--present) ────────────────────────────────────────────────────────╮
│ --dry-run                     Resolve ROOT and print where --present would   │
│                               open it and why, looking the app up but        │
│                               sending nothing and starting no server.        │
│ --app-bundle-id        ID     The app to hand ROOT to, by bundle identifier, │
│                               instead of the release build and then the      │
│                               development build. Env:                        │
│                               METABROWSER_APP_BUNDLE_ID.                     │
│ --open-in              WHERE  Where --present opens ROOT: auto (the app when │
│                               an installed build takes it, otherwise a       │
│                               browser on a metab server started for it), app │
│                               (the app or nowhere), or browser. Env:         │
│                               METABROWSER_OPEN_IN; otherwise open_in in      │
│                               config.yml; default auto.                      │
╰──────────────────────────────────────────────────────────────────────────────╯

 Examples:
 metab .
 metab ./path/to/directory --no-open
 metab . --walk --format json
 metab . --api '/api/tree?depth=2'
 metab . --show README.md
 metab . --check-api
 metab file:///path/to/repo.git
 metab file:///path/to/repo.git --no-serve
 metab --remote example-host --path /srv/shared-files
 metab ./notes/report.md --present
 metab --event-log
 metab --plugins
 Setup: metab --doctor; metab --help-topic installation
 Git history and public clones need Git.
 Private GitHub access and fresh PR data also need signed-in gh.
 Manuals: metab --help-topic index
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
$ metab --help-topic index > manual-topics.txt
? 0
```

```console
$ awk '{$1 = $1; print}' manual-topics.txt
Manuals (metab --help-topic TOPIC)
installation [WORDS] Install the CLI, the Mac app, or the skill
concepts [WORDS] Roots, sources, addresses, models, and views
design [WORDS] Metabrowser system design and principles
cli [WORDS] Command-line modes, configuration, and exit status
agent-workflows [WORDS] Choose an agent workflow
present [WORDS] Open a page for someone in the app or a browser
inspect [WORDS] Inspect files, logs, and comparisons from the CLI
review-workflow [WORDS] Read changes and publish a review guide
pull-requests [WORDS] Pull-request and stack comparisons
interface [WORDS] Walk through Files, Commits, and Pulls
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
$ metab --help-topic concepts > concepts.md
? 0
```

```console
$ head -1 concepts.md
# Metabrowser Concepts
? 0
```
