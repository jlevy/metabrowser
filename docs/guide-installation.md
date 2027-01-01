# Installation

There are two ways to install Metabrowser:

1. **On macOS (recommended), [Native macOS App](#the-macos-app) and CLI:** Download
   `Metabrowser-0.3.1-arm64.dmg` (Apple silicon / `arm64` only; no Intel Mac build),
   drag **Metabrowser.app** to **Applications**, and open it.
   First launch walks you through installing `uv` and `metab`, giving you **both** the
   desktop app and the CLI.
2. **On Linux, or CLI and web browser only, [Install uv](#install-uv) and
   [Install `metab`](#install-metab):** Run `uv tool install metabrowser@latest` (or
   `uvx metabrowser@latest serve .`). On macOS you can add the native app later at any
   time.

For coding agents, also see [The Agent Skill](#the-agent-skill).

## Release Status

The CLI is published on [PyPI](https://pypi.org/project/metabrowser/). Run
`metab --version` to see which release you have.
These guides follow `main`. See the [changelog](../CHANGELOG.md) for published releases
and the repository commit history for changes since the latest release.

The
[0.3.1 release for macOS](https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.1)
is Developer ID signed, Apple notarized, and stapled for offline Gatekeeper
verification. For 0.3.1 and `main`, the app needs `metab` 0.20.0 or later
([CLI 0.20.0](https://github.com/jlevy/metabrowser/releases/tag/v0.20.0) is the
qualified release). The earlier
[0.2.0 alpha](https://github.com/jlevy/metabrowser/releases/tag/macos-v0.2.0) was ad hoc
signed and paired with `metab` 0.19.0. See [The macOS App](#the-macos-app) for download
and verification steps.

## Requirements

| To | You need |
| --- | --- |
| Run `metab` | Python 3.12 or later, which uv downloads when the machine has none |
| Read local Git history or clone public repositories | Git |
| Open private GitHub URLs or fetch pull-request data | Git and GitHub CLI (`gh`), signed in with access, as [Git and GitHub Setup](#git-and-github-setup) describes |
| Inspect source-line metrics in the **Code** tab | [`fdu`](https://github.com/jlevy/fdu) 0.8.0 or later on `PATH` (optional; the plugin disables itself when absent) |
| Run the macOS app | A Mac with Apple silicon, on macOS 26 or later |
| Build the macOS app | Xcode 26.6 or later, with Swift 6.3 or later |

## The macOS App

**Platform:** Apple silicon (`arm64`) Macs on macOS 26 or later (no Intel Mac build).
On macOS, starting here is the easiest way to get both **Metabrowser.app** and the
`metab` CLI:

1. Download **`Metabrowser-0.3.1-arm64.dmg`** from
   [GitHub Releases (`macOS App v0.3.1`)](https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.1)
   (Developer ID signed and Apple notarized).
2. Open the disk image, drag **Metabrowser.app** into **Applications**, and launch it.
3. Follow the welcome **CLI Setup** prompt to install `uv` and `metab`. Once finished,
   you have both the Mac app and `metab` in your terminal (`metab open` automatically
   opens targets in the Mac app).

### Verify a Download

Before opening a downloaded disk image, you can optionally verify its SHA-256 checksum,
immutable GitHub Release asset signature, and GitHub build provenance attestation.
Download both `Metabrowser-<version>-arm64.dmg` and its `.sha256` file from the same
`macos-v*` release (for the
[current release](https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.1), use
`version=0.3.1`):

```shell
version=0.3.1
image="Metabrowser-$version-arm64.dmg"
shasum -a 256 -c "$image.sha256"
gh release verify-asset "macos-v$version" "$image" --repo jlevy/metabrowser
gh attestation verify "$image" --repo jlevy/metabrowser \
  --signer-workflow jlevy/metabrowser/.github/workflows/macos-release.yml \
  --source-ref "refs/tags/macos-v$version"
```

Stop if any check fails.
If Gatekeeper blocks a signed, notarized build, stop and check the release notes and
download; keep quarantine intact.

### Choose the runtime and open a folder

If a compatible `metab` is already installed, the app discovers it automatically on
launch. If `metab` is missing, older than the app requires, or skipped during automatic
discovery, the app opens a welcome CLI setup prompt; click **Continue Setup** to open
**Settings > CLI Setup**, which provides Astral uv installation instructions, a copyable
`uv tool install metabrowser@latest` command, a **Copy Instructions for Agent** button,
and **Refresh** (while also watching for `metab` to appear automatically).

If the published CLI meets the app’s minimum, follow [Install metab](#install-metab) to
install or upgrade it where the app can find it.
If your preview needs a newer runtime, choose **Metabrowser > Settings… > CLI Setup >
Choose metab…** and select the checkout’s `.venv/bin/metab`. Use **File > Open Folder…**
to open a folder. The app starts its server and displays its files in a window.

If a folder fails to open, **Help > Check Setup…** checks the runtime, tools, and paths
the app uses. If you installed or updated `metab` while the app was running, use
**Settings > CLI Setup > Refresh**. Restart any folder servers the app offers to
restart. See [Choosing a metab](guide-macos-app.md#choosing-a-metab) for discovery and
trust checks and [Checking the Setup](guide-macos-app.md#checking-the-setup) for the
report.

To update the app, download a newer disk image from GitHub Releases or rebuild it from
an updated checkout.
A disk image you build with `make macos-dmg` is signed for the Mac that built it.
Drag the app from the image to Applications and open it there.
The [macOS build guide](../apps/macos/README.md) has the build, test, and signing
details.

### Independent Updates and Compatibility

The `metab` CLI and `Metabrowser.app` release separately and can be installed or
upgraded in either order at any time:

- **App newer than CLI:** the app’s startup CLI setup prompt and **Settings > CLI
  Setup** (as well as `metab doctor`) report the required minimum `metab` version and
  guide upgrading with `uv tool install metabrowser@latest`.
- **CLI newer than app (compatible):** the app detects the updated `metab` executable
  automatically, uses it for new windows, and offers **Restart Servers** for
  already-open windows.
- **CLI newer than app (incompatible):** `metab open` refuses handoff to the older app
  bundle with `app_too_old` (falling back to your web browser when `open_in` is `auto`),
  and `metab doctor` and **Help > Check Setup…** flag the older app bundle with a link
  to [GitHub Releases](https://github.com/jlevy/metabrowser/releases).
  If a newer `metab` fails validation on launch, the startup prompt and **Settings > CLI
  Setup** link to GitHub Releases as well.

### Build the preview from source

Use an Apple silicon Mac with the Xcode version in [Requirements](#requirements).
Install the repository’s [pinned uv and Node versions](dev-workflow.md#set-up).
In a terminal, clone the source and build the app:

```shell
git clone https://github.com/jlevy/metabrowser.git
cd metabrowser
make install
make macos-app
```

Open the app at the path the build prints.
To build it and open a folder in one step, run `make macos-run FOLDER=path/to/folder`.
To send a page to the app from a terminal or a coding agent, install the built app in
Applications and open it once.
See
[Opening From a Terminal or an Agent](guide-macos-app.md#opening-from-a-terminal-or-an-agent).

### Install the Unnotarized 0.2.0 Alpha

If you need to roll back to the older ad hoc signed
[0.2.0 alpha](../apps/macos/release-notes/0.2.0.md) (paired with `metab` 0.19.0), verify
the checksum and attestation with `version=0.2.0` under
[Verify a Download](#verify-a-download), then open the disk image and drag
**Metabrowser.app** to **Applications**. Because 0.2.0 was not notarized by Apple, try
opening it once, click **Done**, then go to **System Settings > Privacy & Security**,
click **Open Anyway** for Metabrowser, and authenticate.
You may need to grant folder access again after an upgrade.

## Install uv

Install uv with its
[official installation instructions](https://docs.astral.sh/uv/getting-started/installation/).
On macOS and Linux that is the standalone installer:

```shell
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On macOS, Homebrew works too:

```shell
brew install uv
```

The standalone installer puts uv in `~/.local/bin`, where `uv tool install` puts `metab`
too, and adds that directory to your shell’s `PATH` for new terminals.
Homebrew does neither: after `brew install uv` and `uv tool install`, run
`uv tool update-shell` once and open a new terminal, or the shell does not find `metab`.

## Install metab

To install `metab` for everyday use, or update an existing uv tool install to the latest
release, run:

```shell
uv tool install metabrowser@latest
metab open ./path/to/directory
```

`metab open TARGET` works both as a standalone browser launcher and as the CLI bridge to
the native macOS app: under the default `--open-in auto` setting, it discovers and hands
off to an installed `Metabrowser.app` when present, or opens a local web server in your
browser otherwise.
Pass `--open-in app` to require the native app, `--open-in browser` to
force the web browser, or `--app-bundle-id <id>` to target a specific bundle
(`metab open --help` lists all options; `metab serve ./path/to/directory` starts a local
HTTP server directly).

To open a folder once without installing, let uv run the latest release in a temporary
tool environment:

```shell
uvx metabrowser@latest --version
uvx metabrowser@latest serve ./path/to/directory
```

These examples use the subcommands introduced in 0.19.0. If a release cutoff selects an
earlier build, use `uvx metabrowser@latest --help` to check its syntax.
For a reproducible local, CI, or agent run, replace `<version>` with the release you
reviewed:

```shell
uvx 'metabrowser@<version>' serve ./path/to/directory
```

### Optional YAML accelerator

On macOS and on x86-64 or ARM64 Linux, you can install `metab` with the native YAML
accelerator to speed up indexing folders with many YAML records:

```shell
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]'
metab serve ./path/to/directory
```

The `3.14+gil` selector chooses a standard, GIL-enabled CPython build with a parser
wheel. On other platforms, `uv tool install metabrowser@latest` uses the pure-Python
parser. To keep a free-threaded interpreter, use the plain install with its interpreter
selector, such as `--python 3.14t`.

The package installs both `metab` and `metabrowser`. The second name lets `uvx` run the
package by name. To upgrade an accelerated install, keep the accelerator in the
requirement (replacing `<version>` with a reviewed release if pinning):

```shell
uv tool install --upgrade --python 3.14+gil 'metabrowser[yaml-accelerator]==<version>'
```

For a plain uv install, run `uv tool install metabrowser@latest` (or
`uv tool install --upgrade 'metabrowser==<version>'` for a pinned release).
For a pipx install, use `pipx upgrade metabrowser`. To repair a uv install, add
`--reinstall` to the matching install command and check it with `metab doctor`.

Metabrowser installs KPress, its Markdown renderer, at the exact version that
`pyproject.toml` and `uv.lock` record.
Do not install a second KPress beside it or override it with a workspace source.
No Node.js, npm, or database is needed to run Metabrowser.

Check the installation before adding GitHub access or the Mac app.

```shell
metab --version
metab doctor
metab docs
metab serve ./path/to/directory
```

Press Control-C to stop the server.
On builds with `metab font`, you can download the unmodified built-in fontsets for
offline reading while you have a connection.

```shell
metab font pull --all --builtins-only
```

The source app runs that command automatically outside Low Data Mode.
`METABROWSER_OFFLINE=1` disables background downloads and passes offline mode to its
servers. To include edited definitions and custom sources you trust, run
`metab font pull --all` explicitly.
See
[Font Themes and Local Font Cache](reference-cli.md#font-themes-and-local-font-cache).

Doctor can report missing optional tools while local files still work.
Read the affected capability and remedy in each row;
[Diagnose Your Setup](#diagnose-your-setup) explains the report.
The manuals are bundled with the installed build and work offline.
Use `metab --help` for commands and `metab docs <topic>` to read any bundled guide.

To run the code on `main` before it is released, use a source checkout:
[Development](dev-workflow.md#set-up) has the setup, and then

```shell
make install
uv --config-file uv.toml run --frozen metab serve ./path/to/directory
```

### Upgrade and Roll Back

Before switching builds, record the executable selected in the app’s **Settings > CLI
Setup** and run `metab --version` and `metab plugins list` in that environment.
Keep the previous runtime available until you have checked the new one.
If a plugin targets SDK 0.9, keep its environment on 0.19.0 until you can update the
[plugin and host together](plugin-sdk-reference.md#the-sdk-version).

Stop running servers, switch to the new CLI and check `metab doctor`. Try a repository
you already cached, with its actual URL in place of the example.

```shell
METABROWSER_OFFLINE=1 metab serve https://github.com/owner/repo
```

Check the pull requests and issues you viewed before, then restart offline and check
again.
A new GitHub cache format copies a compatible catalog and recent payloads on first
use. The original store stays in place for a rollback.
Other details may need a connection.
Keep the cache until you have verified both builds.
See
[Configuration and Environment Variables](reference-cli.md#configuration-and-environment-variables).

To roll back, quit the app and stop any servers.
Select your previous installation or restore it with the matching uv command below.
Replace `<version>` with the CLI version you recorded before upgrading.
For the 0.2.0 alpha’s tested pair, use 0.19.0.

- For a plain install, run `uv tool install --reinstall 'metabrowser==<version>'`.
- For an accelerated install, run
  `uv tool install --reinstall --python 3.14+gil 'metabrowser[yaml-accelerator]==<version>'`.

Restore the matching plugin versions, verify `metab --version` and `metab doctor`, and
select that runtime in the matching app’s Settings with **Choose metab…**. If you have
only the newer app, use `metab serve` in a browser until you can restore a compatible
app. The app on `main` cannot launch a server with 0.19.0.

## Diagnose Your Setup

Run Doctor with the same `metab` and environment that encountered the issue:

```shell
metab doctor
metab doctor --json
```

The first command gives a readable report.
The second gives the same checks as JSON for scripts and agents.
The report identifies the installation, how it found relevant settings and tools, which
capabilities are affected, and any commands or documentation that can help.
An exit status of zero can include warnings.
Use the row for the operation that failed to choose a remedy.
[Diagnostics](reference-cli.md#diagnostics-and-plugins) describes what the checks cover.

If the problem is in the desktop app, run
[Check Setup](guide-macos-app.md#checking-the-setup).
The app may select a different executable or environment from your terminal.
If `metab` itself cannot run, use
[CLI Setup](guide-macos-app.md#what-the-app-shows-without-a-usable-metab) or
[repair the installation](#install-metab).

When asking an agent for help, give it the operation that failed, the selected
executable and version, and the Doctor report or command shown by Check Setup.
Review the report for private paths, account names, or sensitive text from a tool or
plugin before sharing it.
After applying the relevant remedy, rerun Doctor with the same setup and retry the
original operation.

## Git and GitHub Setup

Git and the GitHub CLI (`gh`) are separate tools; installing Metabrowser installs
neither.

| What you want to do | Extra tools |
| --- | --- |
| Browse local files | None |
| Read commits and diffs | Git |
| Open a public repository URL | Git; cloning is anonymous and needs no GitHub sign-in |
| Read fresh GitHub pull-request data, including a public pull request | Git and `gh`, signed in to github.com |
| Open a private GitHub repository URL | Git and `gh`, signed in with access to it |

On macOS with Homebrew:

```shell
brew install git gh
```

Elsewhere, follow the [Git](https://git-scm.com/install/) and
[GitHub CLI](https://github.com/cli/cli#installation) instructions.
Metabrowser refuses to clone or fetch with a Git older than 2.43.7, or with a release of
a later series that lacks that series’ security fixes, and says which versions it
accepts. Showing another branch or tag of a local checkout needs the same Git, and a
newer one in a partial clone (`git clone --filter`), whose refusal names it; browsing
the folder and reading its commits and diffs do not.

Opening a pull request that is not cached, and the doctor’s GitHub check, need `gh`
2.81.0 or later, which reports the signed-in account; an older `gh` is reported with the
command that upgrades it.
A public clone and a pull request already cached still open with an older `gh`.

For GitHub pull requests or private repositories, check the tools and active account
from the terminal that runs `metab`:

```shell
git --version
gh --version
gh auth status --active --hostname github.com
```

If `gh auth status` already reports the intended account with a working token, keep that
sign-in. If you are not signed in, run:

```shell
gh auth login --hostname github.com
gh auth status --active --hostname github.com
```

Authentication does not establish access to a particular repository.
Check that separately, then open the actual repository or pull request using its HTTPS
URL:

```shell
gh repo view owner/repo
metab doctor
metab serve https://github.com/owner/repo
metab serve https://github.com/owner/repo/pull/123
```

[Diagnose your setup](#diagnose-your-setup) checks the Git and `gh` actually used by
`metab`. A successful `gh repo view` confirms repository visibility; opening the actual
pull request checks the additional access its metadata needs.
If a view reports missing data or a permission error, check the account’s repository
access and the token’s permissions for that operation.

OAuth tokens and classic personal access tokens need the `repo` scope for private
repositories; `gh auth login` requests it by default.
Fine-grained and GitHub App tokens use repository permissions instead of that scope.
They must cover the selected repository and the data the operation reads.
See
[GitHub’s token permissions](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).

A saved login is enough; for headless use `gh` also reads an
[environment token](https://cli.github.com/manual/gh_help_environment). Metabrowser
takes GitHub credentials only from `gh` and never asks for a token itself.
Its GitHub cache uses HTTPS and does not use your SSH keys or other configured Git
credential helpers. GitHub SSH and scp spellings, such as
`git@github.com:owner/repo.git`, are accepted and converted to HTTPS; private URLs still
need the signed-in `gh` account.
A successful ordinary `git clone` therefore does not establish that Metabrowser can open
a private GitHub URL. You can also open an existing local checkout.
Local history and anonymous public clones need no `gh` sign-in.

If a command is not found, install it or put it on `PATH` in the terminal that starts
Metabrowser.
If `gh auth status` reports a connection failure, restore the network first;
signing in again does not fix it.

## Code Analysis Setup (`fdu`)

The built-in `code-analysis` plugin powers the folder **Code** tab (`E`) by running
[`fdu`](https://github.com/jlevy/fdu) 0.8.0 or later on `PATH`. Installing Metabrowser
does not install `fdu`. If `fdu` is missing, too old, or fails its version check, the
Code tab stays hidden.
`metab plugins list` explains how to enable it.
`metab doctor` shows an informational row for a missing installation and a warning for
an old or broken one.
Neither prevents browsing.

Install `fdu` with Homebrew, Cargo, or uv:

```shell
brew install jlevy/tap/fdu
# or: cargo install fdu
# or: uv tool install fdu
```

Run `metab doctor` after installing to verify that `fdu` is found and `code-analysis` is
active. In the Mac app, click **Refresh** in **Settings > CLI Setup** or **Plugins**,
then use **Help > Check Setup…** to verify the result.
Choose **File > Restart Server** in each open folder where you want Code Analysis.

Cached repositories and pull requests need macOS or Linux and a filesystem that keeps
Unix ownership and permissions; native Windows is not supported.
Browsing local files does not use this cache.
Cached pull-request records stay readable without `gh`; cached Git objects still need
Git.

Stack labels for pull requests are optional and come from GitHub’s
[gh-stack extension](https://github.com/github/gh-stack):

```shell
gh extension install github/gh-stack
gh stack --version
```

Metabrowser only reads stack metadata.
Without the extension, pull requests still open and show no stack labels.
[Reviewing pull requests](reference-plugin-github.md) covers what these tools enable.

## The Agent Skill

The repository ships one user-facing skill in the
[Agent Skills](https://agentskills.io/specification) format at
[`skills/metabrowser/`](../skills/metabrowser/). It is installed with the `skills` CLI
rather than a `metab` subcommand:

```shell
npx skills add jlevy/metabrowser --skill metabrowser
```

That shorthand follows the repository’s default branch (`main`). For a version matching
a specific CLI release, run the installer against `./skills/metabrowser` in a checkout
of that release tag:

```shell
npx skills add ./skills/metabrowser --skill metabrowser
```

Refresh the skill separately after upgrading the CLI. If an agent still tries legacy
flat flags such as `--present` or `--doctor` with 0.19.0 or later, check which skill
copy it loaded; the current commands are `metab open` and `metab doctor`. Automation
should pin the installer version and a source tag, reviewed under the
[supply-chain policy](../SUPPLY-CHAIN-SECURITY.md) like any other dependency.

### What Installing the Skill Does

Running `npx skills add` prompts you to choose project-local or user-global scope and
select which installed coding agents to configure (such as Claude Code, Codex, and other
tools that support the Agent Skills specification).
The installer copies two files from `skills/metabrowser/` into the selected agent’s
skill discovery directory (for example, `.agents/skills/metabrowser/` in a project or
`~/.agents/skills/metabrowser/` globally, plus any agent-specific links such as
`.claude/skills/`):

- `SKILL.md`: YAML frontmatter (`name`, `description`, `compatibility`) used for
  automatic skill discovery, plus invocation and task-routing instructions.
- `agents/openai.yaml`: display metadata (`display_name`, `short_description`, and
  `default_prompt` using `$metabrowser`) for Codex and compatible clients.

You can also install the skill without `npx` by copying `skills/metabrowser/` directly
into your agent’s skills folder.

Installing the skill does **not** install Metabrowser itself.
At runtime, the skill prefers a local `metab` on `PATH` (faster and works offline) and
falls back to `uvx metabrowser@latest`. It carries no pinned version so installed copies
do not go stale between releases.
Enforce the release cool-off in uv configuration instead, wherever the agent runs: set
`exclude-newer` in the agent environment’s `uv.toml`, or set `UV_EXCLUDE_NEWER`, as the
[supply-chain policy](../SUPPLY-CHAIN-SECURITY.md) requires.
The skill is tested against the `metab` of its own commit: a skill installed from a
release tag matches that release, whereas the skill on `main` can name a flag or route
that no release has yet (which then needs a source checkout’s `.venv/bin/metab`, as
[Install metab](#install-metab) describes).

### What the Skill Supports

Rather than duplicating CLI documentation in the skill file, `SKILL.md` acts as a router
to `metab --help` and the offline manuals bundled with your installed CLI
(`metab docs <topic>`). With the skill loaded, a coding agent can:

- **Present pages in the Mac app or a browser:** open local folders, local files, and
  GitHub URLs (repositories, pull requests, issues, commits, or files and folders at a
  ref) with `metab open`, serve addresses that `metab open` cannot name (headings, local
  commits, single PR files, stack pages) with `metab serve --no-open`, and guide remote
  SSH tunnels with `metab remote`.
- **Inspect workspaces and structured data with CLI parity:** query any server route
  in-process (`metab api`), inspect rendered models (`metab show`), walk directory
  inventories (`metab walk`), compute diffs and patches (`metab diff`), and read live or
  finished agent JSONL session logs.
- **Read GitHub pull requests and native stacks:** fetch or read cached PR metadata,
  diffs, hunks, checks, and combined stack comparisons.
- **Author and refresh Guided Reviews:** write, publish, verify, and update
  `guided-review` blocks for single pull requests and `stack-review` blocks for whole
  stacks whenever opening or updating PRs.
- **Diagnose setup, plugins, and disk usage:** run `metab doctor`, inspect plugins with
  `metab plugins`, and audit or clean the repository cache with `metab cache`.

See [Working With Agents](guide-working-with-agents.md) for usage examples and sandbox
configuration, and [Agent Workflows](agent-workflows.md) for the routing manual the
skill uses.

## Uninstall

```shell
uv tool uninstall metabrowser
```

That removes both commands.
The cache of cloned repositories and pull-request records, and `config.yml`, stay in the
directories [storage locations](reference-cli.md#storage-locations) names; delete them,
with no server running, to remove those too.
To remove the macOS app, quit it and move it to the Trash; Help > Reveal Logs Folder
shows the logs it leaves, and it keeps its saved session in its folder under
`~/Library/Application Support`. Remove the agent skill with the installer that added
it.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
