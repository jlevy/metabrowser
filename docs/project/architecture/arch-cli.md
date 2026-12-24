# Architecture: Command Line

**Status:** Built, in `src/metabrowser/cli/`, as a subcommand CLI built with Click and
lazy command loading, including `metab open`: a handoff to the macOS app that the app
does not yet answer, or a browser on a detached `metab serve` server, as the `open_in`
preference chooses.
Planned: a reply from the app, navigation of a page already open, and
reuse of a running server
([native macOS app plan](../specs/active/plan-2026-11-10-native-macos-app.md), Phase 3;
[open-anything plan](../specs/active/plan-2026-11-17-open-anything-from-cli-and-app.md)).

`metab` is a subcommand CLI organized around verbs and resource groups.
The CLI owns command dispatch, option validation, the serving process’s lifecycle, and
how that process ends; the application it serves is described in
[Server and Content](arch-server-and-content.md).
Every command and option for users is in [Command Line](../../reference-cli.md).

## Commands and Lazy Dispatch

`cli/app.py` defines the root Click group (`MetabGroup` from `cli/core/help.py`) and
registers each top-level command by `(module, builder, short_help)` through
`LazyCommandSpec` (`LAZY_COMMANDS`). Help listings and `metab --version` read only the
spec metadata without importing command, server, Git, or ASGI modules; a command module
is imported only when that command runs, and each command action lazily imports its
backing domain module.

Shared global options, help layout, color control, error handling, and target resolution
live in `cli/core/`:

- `cli/core/context.py` (`CommandContext`): carries global flags (`output_format`,
  `color`, `log_level`, `config_dir`, `cache_dir`) across parent and child commands,
  resolves `--format text|json|yaml` alongside `--json` and `--yaml` shorthands (exiting
  `2` on conflicts), provides `should_colorize` (always ANSI-free for `json` and
  `yaml`), and pre-scans `argv` for early help/version coloring.
- `cli/core/options.py`: cached global-option attachment (`attach_global_options`),
  resource-group assembly (`build_resource_group`), context finalization and storage
  override enforcement (`prepare_command_context`), shared parameter helpers
  (`is_option_explicit`, `validate_open_in`), and constant-backed option defaults.
- `cli/core/help.py` (`MetabGroup`, `MetabCommand`, `LazyCommandSpec`): unboxed,
  88-column grouped root help (`Viewing & Serving`, `Inspecting Data`,
  `State & Extensions`, `Diagnostics & Docs`), bare-group help on resource groups, and
  concise usage errors (`Try '<command> --help' for help.`, exit status `2`).
- `cli/core/target.py`: classifies a `<target>` or `-C`/`--root` into a local path or
  Git source (`classify_target`, `require_local_target`, `selection_as_git_source`,
  `resolve_target_or_event_log`) and enforces `--ref`/`--checkout` applicability.
- `cli/core/output.py` (`OutputManager`, `render_table`, `emit_error`): plain stderr
  `Error:` formatting (`OutputManager.error` and `emit_error` stay plain text even under
  structured output; `metab plugins show <missing>` retains its structured stderr error
  payload), shared JSON and lazy-imported YAML serializers, and an ANSI-aware,
  terminal-sanitized, zero-trailing-padding table renderer.

| Command | Command module | Backing module(s) |
| --- | --- | --- |
| `metab open` | `cli/commands/open_cmd.py` | `present.py`, `open_in.py` |
| `metab serve` | `cli/commands/serve_cmd.py` | `serve.py`, `git_pin_cli.py` |
| `metab remote` | `cli/commands/remote_cmd.py` | `remote.py`, `ssh_utils.py` |
| `metab fetch` | `cli/commands/fetch_cmd.py` | `acquire_cli.py` |
| `metab show` | `cli/commands/show_cmd.py` | `show_cli.py`, `git_pin_cli.py` |
| `metab api` | `cli/commands/api_cmd.py` | `api_cli.py`, `acquire_cli.py`, `git_pin_cli.py` |
| `metab walk` | `cli/commands/walk_cmd.py` | `walk_cli.py`, `walk.py` |
| `metab diff` | `cli/commands/diff_cmd.py` | `diff_cli.py` |
| `metab check` | `cli/commands/check_cmd.py` | `check_api.py`, `git_pin_cli.py` |
| `metab config` | `cli/commands/config_cmd.py` | `user_settings.py` |
| `metab cache` | `cli/commands/cache_cmd.py` | `cache_cli.py` |
| `metab recent` | `cli/commands/recent_cmd.py` | `recent_cli.py`, [`recent_targets.py`](arch-recent-targets.md) |
| `metab plugins` | `cli/commands/plugins_cmd.py` | `plugins.py` |
| `metab logs` | `cli/commands/logs_cmd.py` | `event_log_cli.py` |
| `metab doctor` | `cli/commands/doctor_cmd.py` | `doctor.py`, `plugins.py` |
| `metab docs` | `cli/commands/docs_cmd.py` | `help_topics.py` |
| `metab help` | `cli/commands/help_cmd.py` | `app.py` |

`classify_target` in `cli/core/target.py` decides whether a `<target>` or `-C`/`--root`
is a local path or a Git source.
First, `root_in_full` prepends `https://` to an argument that names nothing on disk and
begins with a host a provider’s reducer claims, such as `github.com/owner/repo`;
`metab open` does the same before resolving the target.
An `ssh` source is refused in every command.
A command that serves, shows, queries, or checks a Git source runs under the forced
untrusted profile described in
[Server and Content](arch-server-and-content.md#acquired-git-sources).

`metab logs` exposes Metabrowser’s own event log directory (`cli/event_log_cli.py`, over
`event_log.log_directory`) through four subcommands (`list`, `path`, `open`, `serve`),
and `--event-log` on `open`, `serve`, `walk`, `show`, `api`, and `check` targets the
same directory. `metab logs serve` and `metab logs open` (as well as
`metab serve --event-log` and `metab open --event-log` without `--path`) select the
newest segment so it opens in the event-log plugin
([Real-Time Debugging](../../dev-realtime-debugging.md#browsing-the-log)). A server
whose folder is the log’s directory opens no log of its own (`event_log.open_log`’s
`served_directory`), so browsing it does not write to it, and says why; a server whose
folder only holds the directory logs, and skips the requests for what is inside it
(`event_log.quiet_request`).

`metab open` is a client command, and reads its target through `cli/present.py` rather
than `cli/core/target.py`, because a target it cannot present is a refusal it reports as
data, with `PRESENT_REFUSED_EXIT_CODE`, rather than an `Error:` line;
[Presenting to the App](#presenting-to-the-app) describes it.

`cli/entrypoint.py` is the console-script boundary.
It imports `cli/app.py` inside a `try`, so a Ctrl-C while Python is still importing
exits with `INTERRUPTED_EXIT_CODE` (`cli/exit_codes.py`) and no traceback.
`cli/app.py`’s `main` prints a `CLIError` as `Error: …` and exits with status 1, and
silences a closed stdout or stderr so a pipe to `head` does not turn success into a
flush error at exit.

## The Serve Lifecycle

`run_serve` in `cli/serve.py` serves a folder in this order:

1. **Interrupt handler first.** `_stop_now` is installed for `SIGINT` before anything
   starts a thread or a watcher, so no window exists in which serving has begun and a
   Ctrl-C has nowhere to land.
2. **Configuration.** The dotenv chain loads, then `apply_capabilities` resolves the
   trust profile, then the log level applies.
   The log level must precede the server import, because `server.py` configures logging
   when it is imported.
3. **Root.** A file given as TARGET becomes its parent folder plus a `--path` selection.
4. **Plugins, then the selection.** `apply_extra_plugin_dirs` merges `--plugins-dir`
   with `METABROWSER_PLUGINS_DIRS`, and then `validate_contained_path` checks that a
   selection stays inside the root.
5. **Server import.** `serve_until_interrupted` imports `server.py`, which discovers
   plugins at import. It then resolves KPress’s browser assets and the static asset
   stamps, so the first page request does not pay for them while the inventory walk
   competes for the CPU.
6. **Port and root.** `listen_on_available_local_port` walks `port_search_range` upward
   from `--port` and returns a listening socket on the first free port, which Uvicorn
   later serves on. The server holds its port from here, so the banner never names a port
   another server can take while startup finishes.
   The socket’s family is the host’s, so an IPv6 `--host` is served, and `::` listens
   for both families. The root attaches, and a concrete `--host` joins the Host
   allowlist, an IPv6 literal in the brackets a `Host` header carries.
7. **Banner and browser.** The banner prints the canonical `/view/` URL, never the bare
   origin, which only redirects.
   `url_host` (`server_utils.py`) chooses its host: loopback for a wildcard bind, and an
   IPv6 literal in brackets.
   A daemon thread runs `wait_for_http_ok_then` (`cli/http_readiness.py`), which polls
   that URL and opens the browser only after it returns an HTTP success; an accepted TCP
   connection or the origin’s redirect is not readiness.
8. **Serving.** Uvicorn runs with no graceful-shutdown wait, since open event streams
   would otherwise hold a shutdown forever.
   Uvicorn binds once the application lifespan (`_lifespan` in `server.py`) has started:
   it attaches the served subject, opens the inventory, and starts a served mirror’s
   refresh jobs. Opening the inventory does not wait for discovery, which runs as a
   background task, so the first page is answered while the walk runs.
9. **Startup failure.** Uvicorn returns normally when the lifespan fails, so
   `serve_until_interrupted` checks `started` and raises the subject’s open failure as a
   `CLIError`.

`run_serve_pin` serves a Git source the same way, with two differences.
It acquires the source first, under `run_cancelling_on_hangup`, and installs the serving
interrupt handlers with `stop_on_interrupt` only after acquisition ends.
And it hands the server an opener rather than a folder: the lifespan opens the pin in
the serving event loop and closes it at shutdown.

## In-Process `metab api` Dispatch

The inspection commands read the same server the browser reads without binding a port.
`InProcessClient` (`cli/asgi_client.py`) runs one ASGI lifespan, then issues each
request as a complete ASGI HTTP exchange through the real middleware stack, routing, and
serialization. That is what lets a transcript prove the wire, its parameters, envelope
keys, and status codes, rather than only the library beneath a route; the parity rule in
[AGENTS.md](../../../AGENTS.md) depends on it.

- **Headers.** A request carries `Host: testserver`, which the Host allowlist admits,
  and no `Origin` or `Sec-Fetch-Site`, which the same-origin check admits as a
  non-browser caller.
- **Bounds.** `LIFESPAN_TIMEOUT_S` bounds startup and shutdown and `REQUEST_TIMEOUT_S`
  bounds each request.
  An event-stream route has no terminating response, so the client refuses it as soon as
  its headers arrive.
- **Waiting for the index.** Routes in `_INDEX_DEPENDENT` (`cli/api_cli.py`) change once
  the scan finishes, so `metab api` polls `/api/index/progress` until the index is done,
  truncated, or failed, bounded by `--index-timeout`. Other routes skip the wait.
  The transcript records the index state the answer was produced under.
- **Bodies.** `--data` sends a POST body from a file or from standard input (`-`),
  bounded by `MAX_REQUEST_BODY_BYTES` in `server.py`, the largest body a route reads.
- **Background work.** Leaving the client shuts the application down, which cancels
  background work. Before leaving, `metab api` drains the jobs its own request started
  and every job those start in turn, such as the status scan a list’s look at the mirror
  starts, under one deadline for all of them (`_REFRESH_DRAIN_S`,
  `RefreshCoordinator.drain`), and follows a `202` answer to the status route it names.
- **Log records.** While the client runs the application, the stderr handler `server.py`
  attaches at import is the command’s console, not a served server’s log
  (`command_console` in `cli/common.py`). A record that carries `ANSWERED_LOG_KEY`
  (`settings.py`) is a condition the application gave a typed answer of its own, such as
  an inventory read it answered with a `503` (`InventoryOutcome.log`). The command
  reports that answer itself.
  `metab api` prints the `503` and its body, which names the code, and its `Error:` line
  names the status. `metab show` names the code and its sentence in its `Error:` line.
  `metab check` prints each step’s status and ends with
  `Error: navigation API check failed`, so only the console line names the code.
  So the record shows as its line, ending with its exception’s type and that
  `--log-level debug` shows the traceback.
  Every other record keeps its traceback, a warning as well as an error.
  A served server never enters `command_console`, so its log keeps the traceback.
  The record is not changed, so every other handler gets it whole.
- **Output.** With no format flag (or `--format text`), the output is the transcript
  every golden pins: the route, the status, and the envelope.
  An explicit `--json`, `--yaml`, or `--format json|yaml` prints the document alone, for
  a tool to parse. The exit status is nonzero unless the route succeeded.

`metab show` and `metab check` use the same client.
On a Git source, `git_pin_cli.py` attaches a `GitRevisionSubject` and drives the same
stack; a cache route (`/api/cache/…`) instead runs against an empty throwaway root after
acquisition, so cache inspection cannot expose origin objects through `/api/tree`.

## Presenting to the App

`run_present` in `cli/present.py` resolves TARGET, decides where it goes, and, unless
`--dry-run`, hands it to the macOS app or starts a server for a browser.
Because `cli/app.py` loads subcommands lazily, `metab open --dry-run` loads nothing
beyond what `metab --version` loads except `cli/commands/open_cmd.py`, `cli/present.py`,
the preference’s reader of `config.yml` and the owner-only file helpers under it, the
property-list reader, and for a link the URL grammar, and starts no process and opens no
connection, which `test_present_dry_run_loads_little_beyond_version` in
`tests/test_plugin_public_api.py` holds, so the app can run `metab open --dry-run` to
check what a user types without importing server modules.

1. **Resolve.** `resolve_target` reads a local TARGET as `metab serve` does: the
   resolved folder, or a file’s folder with the file selected, and `--path` within it.
   Anything else goes through `classify_root_argument` with `url_reducers()`, which
   imports each provider’s reducer without the provider.
   A source is presentable only when a reducer claims it and can spell it back as a web
   URL (`ProviderUrlReducer.web_url`), which only GitHub’s does; that URL, canonical and
   ASCII, is what the app is handed, and its root is the repository URL with no ref.
   Its `page` is what `selection_view_href` (`cli/selection_href.py`) gives a pinned
   server where the URL leaves one reading, and `None` where only the mirror knows where
   a ref ends or what an abbreviated commit ID names, or only the cache which changed
   file a Changes tab URL’s `#diff-<hash>` anchor names (`_source_page`). A file named
   alone is handed over alone, for the app to place as it places any file; a file
   `--path` names is handed over after TARGET, which makes the app open the root named.
2. **Decide.** `resolve_open_in` (`open_in.py`) reads the preference from `--open-in`,
   `METABROWSER_OPEN_IN`, then `open_in` in `config.yml`, which it reads alone, through
   the owner-only helper and within `CONFIG_MAX_BYTES` (`config_file.py`), without the
   record’s contract and its schema library; `tests/test_open_in.py` holds it to
   `read_config`. `decide` sends `browser` to a browser without a lookup; otherwise it
   finds the app as below, and under `auto` sends a target no app takes, any code
   `DELIVERY_EXIT_CODES` maps to `PRESENT_NO_APP_EXIT_CODE`, to a browser, and one
   LaunchServices could not be asked about nowhere.
   A dry run prints the decision.
3. **Find the app.** `bundle_lookup` asks LaunchServices through
   `LSCopyApplicationURLsForBundleIdentifier` for each identifier in turn, release
   first, and takes the bundle LaunchServices prefers, the one `open -b` opens.
   That is the database `open -b` reads; Spotlight’s index (`mdfind`) is not asked,
   because it can be off or leave out the folder an app is in.
   Off macOS the lookup is `None` and nothing is sent.
   A lookup LaunchServices does not answer, as under a sandbox that denies its database,
   raises `AppLookupError` rather than reading as no app.
4. **Check what the app takes.** A folder inside the root is refused before the lookup,
   because the app opens each folder in a window of its own.
   Every identifier’s bundle passes `app_refusal` or the next identifier is tried, so a
   stray registration of one does not hide an installed build of the other: the bundle
   is at one of `install_locations()` (unless `ANY_APP_LOCATION_ENV` is `1`), with `~`
   read from the password database rather than `$HOME`, compared with its folder’s links
   resolved and in one Unicode form, and not itself a link, because LaunchServices
   registers a bundle wherever it was opened; its `Info.plist`, read as a bounded
   regular file, names it `APP_BUNDLE_NAME`; and it sets `OPENS_URLS_KEY` true, because
   an older app drops a URL while `open` still succeeds and an app an override names
   must not be handed a file it would run.
   It is a path check, not a signature; a release’s team identifier is not checked.
5. **Send.** `/usr/bin/open -b <bundle id> <handoff>`, by its absolute path
   (`open_executable`), bounded by `OPEN_TIMEOUT_S`. Exit 0 from `open` means
   LaunchServices took it, so the report says `confirmed: false` until the app can
   reply.
6. **Serve for a browser.** `serve_detached` starts `server_command`, this interpreter
   running `metab serve TARGET` with its `--path` and without `--no-open`, through
   `subprocess.Popen` with `start_new_session`, stdin at `/dev/null`, stdout and stderr
   in a `mkstemp` log in the temporary folder, and every other descriptor closed, so the
   server outlives the command and its terminal and nothing reading the command’s output
   waits on it. It reads the log for the `Serving <root> at <url>` line, which
   `serving_url` parses as the macOS app’s `CLIServeLaunch` does, then asks that address
   for `GET /api/identity` until it answers as a server of the target’s root
   (`_is_target_identity`), the server exits, or `server_announce_timeout_s` passes.
   Serve mode prints the line after it finds a free port and before uvicorn binds it, so
   two servers started together can print one address; the identity tells servers of
   different roots apart, and binding before printing (`mb-afxa`) would close the race
   for every reader of the line.
   Before it starts anything, `allow_browser` reads `present_browser` from `config.yml`
   (`open_in.py` `browser_delivery_allowed`), and turns a decision for a browser into
   `browser_off` when it is false.
   No option of the command overrides it, and `cli/commands/open_cmd.py` refuses
   `--config-dir`; the configuration directory is the environment’s
   (`METABROWSER_CONFIG_DIR`, `XDG_CONFIG_HOME`, `HOME`), and one without `config.yml`
   allows a browser. The server opens the browser itself once its page answers, as
   `metab serve` always does.
   Nothing records the server: the report’s `pid` is how to stop it.
   Tests start no real server unless they say so: an autouse fixture in
   `tests/conftest.py` points `server_command` at a program that exits 1.
7. **Report.** A `key: value` report, or with `--json` one object with the preference,
   the handoff, the bundle’s path or the server’s `url`, `pid`, and `log`, and a `code`;
   a refusal exits with `PRESENT_REFUSED_EXIT_CODE`, and each delivery code with its
   status in `DELIVERY_EXIT_CODES` (`cli/exit_codes.py` documents the statuses).
   `doctor_open_in` gives `metab doctor` the preference, its source, and the app a
   lookup finds, with the oldest `metab` that app declares it runs
   (`MINIMUM_METAB_KEY`), sending nothing.

## Remote Tunnels

`run_remote` (`cli/remote.py`) serves a directory on another machine through SSH:

1. A free local port is found by walking upward from `--port`.
2. One SSH command runs `remote_port_probe_script` on the host, which walks upward from
   the same base, so several sessions to one host coexist and the tunnel cannot land on
   another session’s server.
3. A second SSH command forwards the local port to the remote one and runs
   `metab serve --port P --host 127.0.0.1 --no-open -- PATH` on the host.
   With `--gcp`, both commands use `gcloud compute ssh` with `--zone` and `--project`
   (or `METABROWSER_GCP_PROJECT`); otherwise `ssh` with `--ssh-options`.
4. `wrap_with_stdin_watchdog` (`cli/ssh_utils.py`) wraps the remote command so the
   remote server dies when the SSH channel closes.
   Non-TTY SSH does not reliably deliver `SIGHUP` to remote processes, so the wrapper
   runs the server in the background, reads the channel with `cat`, and kills the server
   at end of input.
5. `SIGINT` and `SIGTERM` are forwarded to the SSH process.
   The browser opens after the tunneled `/view/` URL answers, as in local serving.

The remote host needs the same Metabrowser version, because the tunneled command uses
the subcommand CLI syntax.
Exit status 127 from SSH means `metab` is not on the remote `PATH`, and the command says
so.

## Process Exit

### Interrupts

One Ctrl-C stops a server at once.
This is a local, single-user, read-only browser: no request in flight is worth a
reader’s wait, and nothing buffered needs a graceful flush.
`_stop_now` writes `Stopping Metabrowser.` to stderr with a raw nonblocking write
(`write_notice_now_or_never` in `cli/common.py`), which takes no lock the interrupted
thread may hold and is skipped if stderr cannot take it now.
It then calls `stop_process_groups` and ends the process with `exit_after_notices`,
which restores each stream’s blocking mode and calls `os._exit`. The status is
`INTERRUPTED_EXIT_CODE`, or `HANGUP_EXIT_STATUS` (`cli/hangup.py`) for a hangup.

`_run_until_interrupted` keeps that handler installed for the whole run.
Before Uvicorn captures signals it is ours; while Uvicorn serves, its `handle_exit`
calls `_stop_now`; after Uvicorn returns, it restores ours and re-raises what it
captured, which lands on `_stop_now` again.
A handler rather than `SIG_IGN` covers the first and last windows: `SIG_IGN` discards a
signal rather than deferring it.

Acquisition Git and `gh` run as leaders of their own process groups, so a timeout or a
cancellation can kill the helpers they fork.
That takes them out of the terminal’s foreground group, so a hangup or `kill <pid>`
reaches only `metab`. During acquisition, `run_cancelling_on_hangup` treats `SIGHUP` and
`SIGTERM` as Ctrl-C: it cancels the main task, whose cancellation kills Git’s group, and
exits with 128 plus the signal number.
While serving a Git source, `stop_on_interrupt` routes `SIGHUP` to `_stop_now`, and
`SIGTERM` remains Uvicorn’s graceful shutdown, whose lifespan cancels the refresh and so
kills its Git. A signal ignored on entry, as under `nohup`, stays ignored.

### Stopping When Stdin Closes

`--exit-on-eof` (`cli/stdin_lifeline.py`) stops the server when its stdin reaches end of
input. It is for a parent that starts `metab serve` and holds its stdin open, as the
macOS app does: however the parent ends, by quitting or by crashing, the kernel closes
the pipe, and the server stops itself.
Nothing has to find it later by process ID, a number the kernel may by then have given
to another process.

- **Opt in.** Without the flag stdin is ignored, so a server started with stdin at
  `/dev/null` serves as usual.
  With it, a stdin that is not open at all is refused before serving.
  Whatever arrives on stdin before end of input is read and dropped, and a read error
  counts as the end.
- **When the watch starts.** `cli/commands/serve_cmd.py` starts the watch as soon as
  `metab serve` has its command line, before reading TARGET, dotenv files, the server’s
  and plugins’ imports, KPress’s assets, a Git source’s acquisition, or the port search.
  A server held up by a slow disk or a fetch still stops when its stdin closes.
  The watch and startup run side by side, so a stdin closed from the start can stop the
  server before it prints its address.
  Python’s start, the CLI’s own imports, and argument parsing come first: a stdin that
  closes during them is seen as soon as they end, and a hang there is not covered.
  A stdin that closes while startup is failing ends the process either way, with the
  failure’s status or with `STDIN_CLOSED_EXIT_STATUS`.
- **The stop.** `stop_for_closed_stdin` runs on the watcher thread and stops as one
  Ctrl-C does: it writes `STDIN_CLOSED_NOTICE` to stderr if stderr can take it now,
  kills the process groups, and exits at once with `STDIN_CLOSED_EXIT_STATUS`. It does
  not wait on the server’s event loop, even a stuck one.

### Killing Process Groups

`stop_process_groups` (`git/process.py`) refuses new process groups from then on and
kills every group this process leads, each with every helper in it.
A fetch holds its store’s lock, and a group would outlive the server, so each must go.

On macOS, each acquisition Git or GitHub CLI launch starts a private session.
Before running the tool, the launcher places a guardian in a second process group in
that session. The guardian keeps the session ID reserved after the kernel reaps Git.
Closing the job’s pipe, including when the server exits, tells the guardian to signal
the tool’s group until it disappears or cleanup times out.
The server can therefore stop a helper that forks during shutdown without signalling a
group that has reused Git’s ID. `tests/test_git_process_group.py` runs this case through
cancellation and a real server-process exit and checks the inherited fetch lock.

Other POSIX systems use the subprocess registry and the kernel’s child list:

- **Finding them.** The stop reads the kernel’s list of this process’s children, so it
  also kills a group whose spawn has not returned.
  A look costs a few system calls per child; on a Linux kernel without per-thread child
  lists it reads every process’s `/proc` entry.
- **Waiting.** It waits only for a spawn under way on another thread, at most
  `SPAWN_WAIT_S`, then looks at the children once more.
- **What escapes.** A child that has not begun running Git when that wait ends; with
  Ctrl-C or a hangup, a child the interrupted thread had forked that had not yet begun
  running Git, since that thread gets no wait; and the helpers of a Git whose start
  failed, which asyncio kills alone.
  On systems other than Linux that cannot list a process’s children this way, a spawn
  under way is not covered.
- **Reuse of process IDs.** Each child is confirmed to be this process’s own and not yet
  reaped just before it is signalled.
  `_unreaped_child` records why the remaining window, in which another thread could reap
  it and the system reuse its ID for a new group leader, is negligible.

Git that only reads runs in the server’s own process group and is not signalled; it
holds no lock, and it ends when it next writes to, or reads from, the server that is
gone.

## References

- [Command Line](../../reference-cli.md): every command and option
- [Server and Content](arch-server-and-content.md): the application `metab serve` runs
- [Views, Models, and Routes](arch-views-models-routes.md): the routes `metab api`
  reaches
- [Development](../../dev-workflow.md): the parity rule’s rationale

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
