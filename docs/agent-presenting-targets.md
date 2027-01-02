# Presenting Targets

Use the local metab command or the
[zero-install invocation](agent-workflows.md#choose-the-invocation).

## Hand the User a Page

Use `metab open` for a supported target on the user’s machine.
Pass `--open-in browser` when they ask for their default browser, or `--open-in app`
when they ask for the native app.
With no override, Metabrowser follows the user’s preference.

Choose a local checkout path for its live working tree.
The Files row follows the actual checked-out branch and shows the commit when `HEAD` is
detached. Choose a repository URL for the cloud mirror and its last fetched branch
revision. A commit URL keeps that exact revision selected.

- **Presenting** takes a folder, a file, or a GitHub URL: a repository, a pull request
  or one of its tabs, a commit, or a file or folder at a branch, tag, or commit.
  Use it when the user is at this machine.
  It opens the page in the Metabrowser app on the user’s Mac when an installed build
  takes it. When no app takes it, interactive terminal sessions run a local `metab serve`
  server in the foreground; non-interactive agents and scripts must pass `--detach` to
  start a detached background server (or run `metab serve` under their own process
  manager), so `metab open` never spawns an implicit background daemon.
- **A server you start** answers any address, so serve for what a target cannot name,
  such as a heading, a commit of a local checkout, one file of a pull request’s changes,
  or a stack’s page; in a headless environment; and whenever presenting fails
- **The user’s recent folders** list what they open.
  A target you present to the app enters the list as if they had opened it, since the
  app cannot tell the two apart; a server you start stays out of it, since it runs
  without a terminal. So present what the user should see, and serve what only you need
  to look at

### Present It in the App

```shell
<invocation> open <target> --json
<invocation> open <root> --path <relative-path> --json
<invocation> open <target> --detach --json
<invocation> open <target> --open-in browser --detach --json
```

- Use the CLI’s delivery report for routine handoffs.
  Use `metab show` or `metab api` to check a view or route.
  Use browser tools when the user explicitly requests a browser surface or the task
  requires interacting with the rendered page.

- A folder target opens its default view.
  Share the exact URL of a specific view on an already running Metabrowser server.
  Pass a local path or a GitHub target to `metab open`. `--path` takes a relative path
  within the root.

- Browser delivery in non-interactive or structured (`--json`/`--yaml`) mode requires
  explicit `--detach` so `metab open` never spawns an unexpected background server.
  With `--detach` under the default `open_in` `auto`, macOS still hands off to an
  installed `Metabrowser.app` first and falls back to a detached browser server only
  when no app takes the target; `--open-in app` with `--detach` is a usage error.
  Browser delivery starts the installed interpreter in isolated mode.
  For a preview build, install its required dependencies in that interpreter’s
  environment or serve the preview build directly.

- A delivery to a browser starts a server.
  Run it inside the sandbox.
  See [When a Sandbox Blocks It](#when-a-sandbox-blocks-it).

- A file named alone as `<target>` opens in the most specific folder the app already has
  open that holds it, and otherwise in its own folder.
  With `--path`, the file opens in `<root>`, unless a folder inside `<root>` that holds
  it is open already

- Write a relative `<target>` or `<root>` that begins with `-` as `./<name>`, or `metab`
  reads it as an option

- Run the command alone, without a redirect, pipe, `cd`, or `&&`, so that a sandbox rule
  for the prefix `metab open` matches it; see
  [When a Sandbox Blocks It](#when-a-sandbox-blocks-it)

- It prints one JSON report on standard output, except after a usage error or an
  `Error:` line. `.code` names the outcome and `.reason` says it in words.
  `.delivered_to` says where the page went: `app`, `browser`, or `none`. `.target` is
  what was presented: `.target.kind`; `.target.root`, the folder `metab` would serve, or
  the repository; `.target.page`, the address in that root, which is null where only the
  repository’s mirror knows it, and the app or the server then opens where the server
  resolves the URL; and `.target.handoff`, what the app is given, a file last.
  For a browser, `.url` is the address the server printed once it answered for the
  target, `.pid` its process ID, and `.log` the file its output goes to; under the
  default preference, `.fallback` says why no app took the page

Act on the exit status, which the [exit-status table](reference-cli.md#exit-status) also
lists:

| Status | `.code` | What to do |
| --- | --- | --- |
| 0 | `not_confirmed` | Tell the user what you handed the app. For a `file`, name the file, the last entry of `.target.handoff`: the app shows it in the most specific folder it has open that holds it, and `.target.root` and `.target.page` say where it opens only when no such folder is open. For any other kind, name `.target.root` and `.target.page`. The report says `"confirmed": false` because the app does not reply yet, so say the app was handed the page, not that a window shows it |
| 0 | `server_started` | A server runs detached at `.url`, which answers for `.target.root`, and opens it in the user’s browser once the page answers: give the user `.url`, and say a browser was asked to open it, not that it shows it. The server serves every page under `.target.root`, so give other addresses on its origin rather than presenting again. Stop it with `kill` and `.pid` when the user is done, unless they ask to keep it |
| 0 | `server_starting` | The server runs but has not printed its address, or its address has not answered for the target, yet, as a first clone can take minutes; `.url` is null, and it opens the browser once the page answers. Read the address from the `Serving <root> at <url>` line in `.log` later, and stop it with `kill` and `.pid` |
| 1 | `server_failed` | The server exited before it served, before or after it printed an address: `.reason` gives its last line and `.log` holds the rest. Serve it yourself to see the error |
| 3 | A refusal’s code | The target cannot be presented: tell the user `.reason`, which names the fix |
| 4 | `not_macos`, `app_not_found`, `app_not_installed`, `app_not_marked`, `app_too_old`, `app_cannot_select_folder`, `detach_required`, `browser_off` | Nothing was sent: under `--open-in app`, or the user’s `open_in: app`, no app takes the target; with `detach_required`, no app took the target (or `--open-in browser` was set) and non-interactive or structured mode requires `--detach` (or `metab serve`) before starting a background server; with `browser_off`, a browser would take it and the user’s `present_browser: false` turns that off. Rerun with `--detach` when the user wants a detached browser server, or serve it yourself inside the sandbox, and pass `.reason` on when the user expected the app |
| 5 | `lookup_failed`, `open_failed` | LaunchServices could not be asked or did not take the target, which in an agent’s shell is most often its sandbox: see [When a Sandbox Blocks It](#when-a-sandbox-blocks-it) |
| 2 | None: a usage error | Standard error names what `metab` could not read. Only `No such command 'open'` means the build predates the subcommand CLI, and then you serve instead; `No such option: --open-in` means it predates the browser, so serve for a browser; anything else is a mistake in the command, such as a target that begins with `-`, so fix it |
| 1 | None: an `Error:` line | Standard error says why, such as an `open_in` setting that is not `auto`, `app`, or `browser`: fix what it names, or serve instead |

- A GitHub URL makes the app clone the repository into its cache, and read it with the
  user’s `gh` sign-in, when the cache does not hold it yet.
  The app asks the user before it clones, so tell them a question may be waiting
- A build that predates `metab open` refuses it as an unknown command and does nothing,
  so there is no need to check first.
  `<invocation> open --help` checks without presenting anything.

### When a Sandbox Blocks It

`lookup_failed` or `open_failed` in an agent’s sandbox most often means the sandbox kept
`metab` from LaunchServices, which is how it reaches the app.
Do not run `open` on the app yourself instead: `metab open` checks that the bundle is
the installed Metabrowser app before it sends anything.
Where your harness lets the user approve it, rerun the same command outside the sandbox
with `--open-in app` added, or serve instead:

```shell
<invocation> open <target> --open-in app --json
```

Every rerun outside the sandbox carries `--open-in app`, whatever the first report said.
Without it, the rerun looks the app up again under the user’s preference, and under the
default `auto`, when no app takes the target, it starts a `metab` server that would run
outside the sandbox, serve any path, and outlive the session.
With it, a target no app takes ends with status 4 and starts nothing.
Never rerun a delivery to a browser outside the sandbox, nor ask the user to approve
one: a command with `--open-in browser`, or one whose report says
`"delivered_to": "browser"` or a `server_started`, `server_starting`, or `server_failed`
code. Serve those pages yourself inside the sandbox instead ([Serve It](#serve-it)).

A rule can let the command run outside the sandbox every time.
It is the user’s to add, and it matches the command as typed, so a `metab` run by its
path needs that path in place of `metab`:

- **Claude Code:** its sandbox is off by default, and when it is on, it blocks `open`. A
  retry outside the sandbox goes through the user’s permission mode, which may ask them
  each time. This entry in Claude Code’s settings runs the command outside the sandbox,
  still through its permission prompts:

  ```json
  {"sandbox": {"excludedCommands": ["metab open *"]}}
  ```

- **Codex:** the user approves running the command outside the sandbox when Codex asks.
  This rule in `~/.codex/rules/default.rules` runs it outside the sandbox without
  asking:

  ```python
  prefix_rule(pattern = ["metab", "open"], decision = "allow")
  ```

A command such a rule matches runs with the user’s full access, and the rule matches
whatever follows `metab open`: under `--open-in browser`, or under the default `auto`
when no app takes the target, the command starts a `metab` server outside the sandbox
for any path, which serves it on a loopback address and keeps running after the session
ends.
With any rule, tell the user to set `present_browser: false` in `config.yml`, which
keeps `metab open` to the app whatever its options say
([Turning Browser Delivery Off](reference-cli.md#turning-browser-delivery-off)).
`METABROWSER_CONFIG_DIR`, `XDG_CONFIG_HOME`, and `HOME` choose the folder that holds
`config.yml`, and one without it allows a browser, so never set them for a `metab open`
command. Suggest a rule only for a `metab` installed outside every folder you can write,
its code included, such as one `uv tool install` made, which keeps the command in
`~/.local/bin` and its code under `~/.local/share/uv/tools`. Never suggest one for a
`metab` in a folder you can write: a source checkout’s `.venv/bin/metab` runs the
checkout’s own code, so in a checkout you work in, a rule naming it runs code you can
change, unsandboxed.
For a source build, the rule, and the app’s Settings > CLI Setup > Choose metab…, name a
separate checkout you never work in.
Otherwise, rerun with `--open-in app` and the user’s approval each time, or serve the
page.
The [guide](guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)
explains each setting.

### Serve It

Start one server in the background and give the user addresses on it:

```shell
<invocation> serve <root> --no-open
<invocation> serve <root> --path <relative-path> --no-open
```

- Serving blocks until the server is stopped, so start it in the background and do not
  wait for it to exit
- Read the address from the `Serving <root> at <url>` line it prints.
  The port is the first free one from the default, so never assume it.
  The address answers a moment after the line appears, so retry a refused connection
  before you report the server down
- `--path` selects a file on launch, and the printed URL names it; passing a file as
  `<root>` serves its folder with the file selected
- One server serves every page under its root, so reuse it rather than starting another
- A server of a repository or pull-request URL serves one commit at a time, its pin,
  which starts where the URL points.
  Controls on the page, such as **Browse code** and the branch selector, move the pin
  (`POST /api/source/pin`); from then on the server’s pages show the new commit, and a
  tab still showing the old one offers a reload.
  Its `/pull/<n>` and `/stack/<s>` pages answer for any pull request or stack of the
  repository whatever the pin, so reuse the server for another pull request of the same
  repository too
- Stop it when the user is done, unless they ask to keep it

Addresses on that server, after its origin:

- `/view/<path>` for a file or folder, and `/view/` for the root
- `/view/<path>#<anchor>` for a heading, using GitHub’s slug of the heading text
- `/commit/<full-id>` for a commit’s changes, and `/commit/<full-id>/<path>` for one
  file’s; the page takes only a full commit ID, so resolve a ref or short ID with
  `git rev-parse` first
- `/pulls` for a GitHub repository’s pull requests, and `/pull/<n>`, `/pull/<n>/files`,
  or `/pull/<n>/checks` for one of them
- `/pull/<n>/files/<path>` for one changed file in a pull request’s **Changes**
- `/stack/<s>` for a native stack’s page, which opens on its guide when it has one, and
  `/stack/<s>/guided`, `/stack/<s>/docs`, or `/stack/<s>/changes` for its guide, its
  documents, or its changes;
  [Publish and Confirm a Stack Guide](agent-pull-request-workflows.md#publish-and-confirm-a-stack-guide)
  finds `<s>`
- `/stack/<s>/changes/<path>` for one changed file in a stack’s **Changes**

The page updates as files change, so the user can keep watching while you work.

## Browse a Remote Directory

`<invocation> remote <host> <dir> --no-open` serves a directory of another machine
through an SSH tunnel; the host needs the same Metabrowser installed.
It is interactive only: SSH may ask for a password or to trust the host key, the command
holds the tunnel until it is interrupted, and the far server stops as soon as the
command’s standard input closes, so a background job started with no input ends at once.
Give the user the command to run in their own terminal rather than running it yourself.
The address to open is on its `Browser URL:` line, not the far server’s `Serving` line,
which names the far port; the address answers once the far server is up.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
