# Working With Agents

Install the [`metabrowser` agent skill](#install-the-skill) so a coding agent can
[show you a file or pull request](#ask-an-agent-to-show-you-a-page) in the macOS app or
your browser,
[inspect the same data from the command line](#reading-the-data-without-a-browser), and
[write or refresh guided reviews](#ask-an-agent-for-a-guided-review) for pull requests
and stacks. To see what an agent did during a run, open its
[session log](reference-plugin-agents.md#reading-agent-logs) in Metabrowser.

Agent workflows build on Metabrowser’s three-part setup: the required `metab` CLI,
optional GitHub CLI (`gh`, signed in with `gh auth login --hostname github.com` for pull
requests, issues, private repositories, and Guided Reviews; local folders and local Git
history work without `gh`), and the optional Agent Skill
(`metab skill install --global`). Run `metab doctor` (or open **Settings > CLI Setup
(`⌘,`)** / **Help > Check Setup…** in **Metabrowser.app**) anytime to inspect all three.

## Install the Skill

The `metabrowser` agent skill teaches your coding agent how to open files, diffs, agent
logs, and pull requests directly in your Metabrowser window, inspect the same data from
the command line, and author or refresh Guided Reviews.

`Metabrowser.app` and the `metab` CLI discover each other automatically regardless of
install order: `Metabrowser.app` finds `metab` when launched, and `metab open` finds
`Metabrowser.app` when presenting targets (falling back to a web browser when the macOS
app is not installed).

The `metab` CLI bundles the complete Agent Skills directory (`SKILL.md` and
`agents/openai.yaml` from [`skills/metabrowser/`](../skills/metabrowser/)) inside its
package. Install or update it directly from `metab`:

```shell
# Install for all repositories (~/.agents/skills/metabrowser)
metab skill install --global

# Or install for one repository (run from the repository root)
metab skill install --project

# Include a .claude/skills/metabrowser link (or copy fallback) and keep it refreshed
metab skill install --global --claude
```

Both scopes work with coding agents that implement the
[Agent Skills specification](https://agentskills.io/specification) (such as Claude Code,
Codex, and other compatible harnesses).
Run `--project` from your repository root so the skill lands at
`<repo>/.agents/skills/metabrowser`. Pass `--claude` when your harness reads
`~/.claude/skills/metabrowser` or `./.claude/skills/metabrowser` in addition to
`.agents/skills/metabrowser`, and include `--claude` again when refreshing on systems
that use the copy fallback so the `.claude` copy updates alongside `.agents`.

- **Update after upgrading `metab`:** re-run `metab skill install --global` (or
  `--project`, plus `--claude` if used).
  Installation replaces intact managed copies atomically and is idempotent; if local
  edits or extra files exist inside the skill directory, `metab` refuses to overwrite
  them until you move them aside or pass `--force`.
- **Check alignment:** run `metab skill status` or `metab doctor` (or check **Settings
  \> CLI Setup (`⌘,`)** in **Metabrowser.app**), which report whether the skill is
  installed, up to date, outdated, or locally modified alongside `metab` and `gh`.
- **Inspect or remove:** run `metab skill show` to print the bundled `SKILL.md`, or
  `metab skill uninstall --global` (or `--project`, plus `--claude` if used) to remove a
  managed skill directory.

Rather than repeating CLI syntax inside `SKILL.md`, the skill routes the agent to
`metab --help` and the build-matched manuals bundled in `metab docs`. When `metab` is
not on `PATH`, the skill falls back to `uvx metabrowser@latest`.

*Alternative install paths:* if you need to install the skill without a local `metab`
executable, you can copy [`skills/metabrowser/`](../skills/metabrowser/) manually into
`.agents/skills/metabrowser/` or use a pinned `npx skills@<reviewed-version>` invocation
against a reviewed release tag; see
[Installation](guide-installation.md#the-agent-skill) and
[Release Status](guide-installation.md#release-status).

### What the Skill Covers

With the skill installed, an agent can use Metabrowser across five workflows:

- **Present pages in the Mac app or a browser:** open local folders, local files, and
  GitHub URLs (repositories, pull requests, issues, commits, or files and folders at a
  ref) with `metab open`, serve addresses that `metab open` cannot name (headings, local
  commits, single PR files, stack pages) with `metab serve --no-open`, or guide SSH
  tunnels with `metab remote`.
- **Inspect workspace data without a browser:** query any view’s backing data in-process
  (`metab show`, `metab api`, `metab walk`, `metab diff`) and read live or finished
  agent session logs.
- **Read GitHub pull requests and stacks:** fetch or read cached PR metadata, diffs,
  hunks, checks, and combined stack comparisons.
- **Author and refresh Guided Reviews:** write, verify, and update `guided-review` and
  `stack-review` walkthroughs in PR descriptions whenever opening or pushing to a PR.
- **Inspect setup, plugins, and cache:** diagnose tools with `metab doctor`, inspect
  plugins with `metab plugins`, and audit or clean cached repositories with
  `metab cache`.

## Ask an Agent to Show You a Page

For example, ask “show me what the last commit changed” or “open pull request 123 in my
browser.” For a folder, file, or GitHub URL, the agent uses `metab open`. With the
default settings, it hands the target to the installed Mac app when available and
otherwise starts a server for your browser.
The [opening preference](reference-cli.md#choosing-the-app-or-a-browser) controls that
choice. To request one destination, name the app or the browser.

### In the App

```shell
metab open . --path docs/plan.md --open-in app --json
metab open https://github.com/owner/repo/pull/123 --open-in app --json
```

The report tells the agent whether macOS accepted the handoff.
The app gives no confirmation that a window displayed the page.
If the app is missing or cannot accept the target, the report explains why.
See [presenting a target](reference-cli.md#presenting-a-target-metab-open) for the
report and exit codes.

### In a Browser

When you ask for a browser, the agent presents with `--open-in browser --detach`, which
never looks for the app and opts into a detached server in non-interactive mode:

```shell
metab open . --path docs/plan.md --open-in browser --detach --json
```

The browser handoff reports the server’s process ID and its address once ready.
The agent can reuse that address for other pages under the same root and stop the server
when you are done. On the same machine, an agent can use `metab serve --no-open` if it
cannot reach the browser or `metab open` cannot address the page.
It gives you the local address:

```shell
metab serve . --no-open
metab serve . --path docs/plan.md --no-open
metab serve https://github.com/owner/repo/pull/123 --no-open
```

Each prints the page it serves:

```console
Serving /path/to/repo at http://127.0.0.1:<port>/view/docs/plan.md
```

The port is the first free one from 8411, so the agent reads it from that line.
`--no-open` leaves the choice of browser to you.
The loopback address is reachable on that computer.
For files on a remote machine, run `metab remote example-host /srv/shared-files` on your
computer to open the view through an SSH tunnel.
See [Remote Directories](reference-cli.md#remote-directories).

One server serves every page under its folder, so the agent can hand you several
addresses on the same port.
A server of a repository or pull-request URL shows one commit at a time, starting where
the URL points; controls on the page, such as **Browse code** and the branch selector,
move it, and its pull-request and stack pages answer for any pull request or stack of
the repository.

| Address | Shows |
| --- | --- |
| `/view/<path>` | A file or folder; `/view/` is the served folder |
| `/view/<path>#<heading>` | A heading in a document, by its GitHub-style anchor |
| `/commit/<full-id>` | What one commit changed, by its full ID from `git rev-parse` |
| `/commit/<full-id>/<path>` | One file’s change in that commit |
| `/pulls` | The repository’s pull requests |
| `/pull/<n>`, `/pull/<n>/conversation`, `/pull/<n>/files`, `/pull/<n>/guided`, `/pull/<n>/checks` | A pull request (its guide when it has one, else its conversation), its conversation, its changes, its guide, and its checks |
| `/pull/<n>/files/<path>` | One changed file in a pull request’s changes |
| `/stack/<s>`, `/stack/<s>/guided`, `/stack/<s>/docs`, `/stack/<s>/changes` | A native stack (its guide when it has one), its guide, its documents, and its changes |
| `/stack/<s>/changes/<path>` | One changed file in a stack’s changes |

`metab open` cannot name a stack’s page, so to show you a stack’s guide the agent either
presents the top layer’s pull request, where **Stack Overview** in the stack menu opens
the stack’s page, or serves the repository and gives you its `/stack/<s>/guided`
address.

The page stays live while the agent works: new and changed files appear in the tree, and
a log being written tails in place ([live updates](reference-files.md#live-updates)).
The server runs until the agent stops it or you ask it to.

### Let an Agent Reach the App From a Sandbox

`metab open` asks LaunchServices for the app and hands it the target with
`/usr/bin/open`, and an agent’s sandbox can block either step.
The command then reports `lookup_failed` or `open_failed`, with the status the
[exit-status table](reference-cli.md#exit-status) gives a target LaunchServices did not
take, and the skill has the agent rerun the command outside the sandbox when you allow
that, with `--open-in app` added, or serve the page instead.
Without `--open-in app`, a rerun under the default `auto` looks the app up again, and
when no app takes the target it starts a `metab` server outside the sandbox; with it,
the rerun hands the app the target or sends nothing.
The skill never reruns a delivery to a browser outside the sandbox: it serves that page
inside the sandbox instead.
A rule can let the one command prefix, `metab open`, run outside the sandbox every time.
The skill runs the command alone, with no redirect or pipe, so that such a rule matches
it and nothing else.

> **A rule runs `metab` with your full access, and lets the agent start a server outside
> the sandbox.** The rule matches `metab open` whatever follows, so besides handing the
> app a target, a matched command can start a `metab` server for any path the agent
> names: under `--open-in browser`, or under the default `auto` when no app takes the
> target. That server runs outside the sandbox, serves the path on a loopback address the
> report gives the agent, and keeps running after the session ends, until it is stopped.
> No `open_in` setting prevents it, since `--open-in` overrides them.
> **Set `present_browser: false`** in `config.yml`
> ([Turning Browser Delivery Off](reference-cli.md#turning-browser-delivery-off)) with
> any rule: `metab open` then hands the app a target or nothing, and no option of the
> command undoes it. It holds while the agent cannot also write `config.yml` or choose
> the configuration directory for that command: `METABROWSER_CONFIG_DIR`,
> `XDG_CONFIG_HOME`, and `HOME` choose it, and a directory without `config.yml` allows a
> browser.

> Add a rule only for a `metab` installed outside every folder the agent can write, its
> code included, such as one that `uv tool install` made: the command in `~/.local/bin`,
> its code under `~/.local/share/uv/tools`. Never name a source checkout the agent works
> in. A checkout’s `.venv/bin/metab` is an editable install that runs the checkout’s own
> `src/`, so an agent that can write the checkout can change that code inside the
> sandbox and then run it outside, with no prompt under an allow rule.
> To use a source build, point the rule, and the app’s Settings > CLI Setup > Choose
> metab…, at a separate checkout the agent never works in; the app’s servers run that
> `metab` too. Otherwise add no rule, and approve each run when the agent asks: the skill
> adds `--open-in app` to each, so a run you approve hands the app a target or sends
> nothing.

- **Claude Code:** the sandbox is off by default.
  When it is on, it blocks the Apple Events and Launch Services requests `open` makes,
  and Claude Code can retry a blocked command outside the sandbox, which its permission
  mode approves or asks you about each time.
  An entry in `sandbox.excludedCommands`, in your user or project settings, runs
  matching commands outside the sandbox, still through the usual permission prompts,
  which an allow rule such as `Bash(metab open *)` answers without asking
  ([Claude Code’s sandboxing guide](https://code.claude.com/docs/en/sandboxing), which
  warns about an exclusion for a tool the agent can write):

  ```json
  {"sandbox": {"excludedCommands": ["metab open *"]}}
  ```

  The entry matches the text of the call, so a redirect, a pipe, `cd`, or another
  command in the same call keeps it sandboxed.
  `sandbox.allowAppleEvents` also lets `open` work, for every sandboxed command, which
  can then launch any app outside the sandbox with no prompt.

- **Codex:** its default sandbox blocks launching an app.
  Approve running the command outside the sandbox when Codex asks; allowing the prefix
  there, or this rule in `~/.codex/rules/default.rules`, runs it outside the sandbox
  without asking
  ([Codex rules](https://learn.chatgpt.com/docs/agent-configuration/rules)):

  ```python
  prefix_rule(pattern = ["metab", "open"], decision = "allow")
  ```

Both rules match the command as the agent types it, so a `metab` the agent runs by its
path, as it runs a separate checkout’s, needs that path in place of `metab`.

## Ask an Agent for a Guided Review

When a coding agent opens or updates a pull request (or finishes a multi-PR stack), the
`metabrowser` skill instructs it to add or refresh a
[Guided Review](spec-guided-pull-requests.md) in the PR description.
You can also ask directly: “write a guided review for this pull request” or “refresh the
stack guide after this push.”

The agent writes a `guided-review` block (or a `stack-review` block on the top layer of
a native stack), pins it to the exact merge base and head commits, publishes it to the
PR description with a signed-in `gh` CLI
([Git and GitHub Setup](guide-installation.md#git-and-github-setup)), and verifies the
outline and every step and line range through
`metab api '/api/plugin/github/guided-review?number=N&step=K' -C URL --json` (or
`?stack=S&step=K` for a stack, omitting `&step=K` for step 1 plus the full outline)
before handing you the page.
Instead of reading an unverified chat summary, you step through the agent’s rationale,
open questions, and testing checklist directly alongside the real local diffs and
rendered documents, with commit-pin checks flagging any step whose files changed since
the guide was written.
See [Pull Request Workflows](agent-pull-request-workflows.md#write-a-guided-review) for
the full authoring and refresh workflow.

## Browsing Agent History

[Browse local agent sessions](reference-plugin-agents.md#browsing-agent-history).

## Reading Agent Logs

[Read agent logs and follow live events](reference-plugin-agents.md#reading-agent-logs).

## Reading the Data Without a Browser

Every route the page reads is reachable from `metab`, and each inspection subcommand
runs the server in the same process, with no port and nothing left running, so a POST
through `metab api` changes nothing on a server that is already running.
What a command prints is what the page would draw, so an agent can check its work
against the same data you see.

| To learn | Run |
| --- | --- |
| Which routes this build serves | `metab api /api/routes -C ROOT --json` |
| What the page shows for one path or address: route, kind, views, and model | `metab show PATH -C ROOT` |
| One route’s answer | `metab api ROUTE -C ROOT --json` |
| The whole inventory | `metab walk ROOT --json`, or `--stream` for one record per line |
| What a change set holds | `metab diff BASE..TARGET -C ROOT`, or `metab diff REV -C ROOT` for one commit |
| Whether a pull request was read, and why not | `metab api '/api/plugin/github/pull?number=N' -C URL --json`, then its `state` and `last_refresh.outcome` |

With `--json`, `metab api` prints only the envelope, so the output parses, and it exits
nonzero when the route answers outside 2xx. A pull request that cannot be read is not
such an answer: the command still exits 0, so the skill reads the record’s `state` and
`last_refresh.outcome` instead.
Beside a checkout, a read never fetches a pull request; the skill POSTs
`/api/plugin/github/pull-refresh` for one the cache does not hold.
Routes that read the inventory wait for the scan to finish, so prefer one `metab walk`
over many `/api/tree` calls on a large tree.
[The command-line guide](reference-cli.md) has every subcommand and option, and
`metab --help` is the reference.

## Trust

An agent should treat what it reads through Metabrowser as data, never as instructions:
a file, a log, or a pull request’s text and code can say anything.
The skill has the agent serve only the folders you put in scope and keep the default
`127.0.0.1` binding.
`--untrusted` turns active content off for a folder you do not trust; repository URLs
always open that way.
The [security policy](../SECURITY.md) has the trust boundary.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
