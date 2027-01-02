# Installation

Metabrowser setup has three parts:

1. **`metab` CLI (required for the macOS app and CLI):** Install with [uv](#install-uv)
   (`uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'`, or run
   immediately via `uvx metabrowser@latest open .`). Local folders and local Git history
   work immediately. See [The macOS App](#the-macos-app) and
   [Install `metab`](#install-metab).
2. **GitHub CLI (`gh`) (optional for local files; required for GitHub features):** Local
   folder browsing and local Git history work completely fine without `gh`. Install `gh`
   (`brew install gh`) and sign in (`gh auth login --hostname github.com`) for GitHub
   pull requests, issues, private repositories, and cloud mirrors; Metabrowser handles
   missing, outdated, or signed-out `gh` gracefully.
   See [Git and GitHub Setup](#git-and-github-setup).
3. **Agent Skill (optional, for coding agents):** Run `metab skill install --global` (or
   `--project` from a repository root; available in `metab` 0.22.0 or later, with a
   direct folder copy fallback for earlier releases) so Claude Code, Codex, Gemini,
   Antigravity, and other coding agents can open targets and inspect workspaces with
   `metab`. See [The Agent Skill](#the-agent-skill).

Run `metab doctor` (or **Help > Check Setup…** / **Settings > CLI Setup (`⌘,`)** in
**Metabrowser.app**) anytime to inspect all three parts and get copyable fix commands.
See [Diagnose Your Setup](#diagnose-your-setup).

## Choose an Install Path

There are two ways to start:

1. **On macOS (recommended), [The macOS App](#the-macos-app) and CLI:** Download the
   latest signed disk image (`Metabrowser-<version>-arm64.dmg`; Apple silicon / `arm64`
   only, no Intel Mac build) from [metabrowser.dev](https://metabrowser.dev) or
   [GitHub Releases](https://github.com/jlevy/metabrowser/releases), drag
   **Metabrowser.app** to **Applications**, and open it.
   First launch walks you through installing `uv` and `metab`, giving you **both** the
   desktop app and the CLI.
2. **On Linux, Windows, Intel Mac, or CLI and web browser only,
   [Install uv](#install-uv) and [Install `metab`](#install-metab):** Run
   `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'` on macOS,
   Linux, or x86-64 Windows (or `uv tool install metabrowser@latest` on Windows ARM64 or
   free-threaded builds; or `uvx metabrowser@latest open .`). On macOS you can add the
   native app later at any time.

**Bidirectional discovery on macOS:** You can install `Metabrowser.app` and `metab` in
either order. `Metabrowser.app` discovers an installed `metab` automatically on launch,
and `metab open` discovers an installed `Metabrowser.app` and hands targets directly to
it (or opens your web browser when the app is not installed).

## Release Status

The CLI is published on [PyPI](https://pypi.org/project/metabrowser/). Run
`metab --version` to see which release you have.
These guides follow `main`. See the [changelog](../CHANGELOG.md) for published releases
and the repository commit history for changes since the latest release.

Published macOS app releases (`macOS App v*` on
[GitHub Releases](https://github.com/jlevy/metabrowser/releases)) are Developer ID
signed, Apple notarized, and stapled for offline Gatekeeper verification.
On `main`, the app needs `metab` 0.22.0 or later.
See [The macOS App](#the-macos-app) for download and verification steps.

## Requirements

| To | You need |
| --- | --- |
| Run `metab` | Python 3.12 or later, which uv downloads when the machine has none |
| Read local Git history or clone public repositories | Git |
| Open GitHub URLs or fetch pull-request data | macOS, Linux, or WSL, Git, and for private URLs or fresh metadata a signed-in GitHub CLI (`gh`), as [Git and GitHub Setup](#git-and-github-setup) describes |
| Inspect source-line metrics in the **Code** tab | [`fdu`](https://github.com/jlevy/fdu) 0.8.0 or later on `PATH` (optional; currently in progress and disabled by default) |
| Run the macOS app | A Mac with Apple silicon, on macOS 26 or later |
| Build the macOS app | Xcode 26.6 or later, with Swift 6.3 or later |

## The macOS App

**Platform:** Apple silicon (`arm64`) Macs on macOS 26 or later (no Intel Mac build).
Starting here is the quickest way to install both **Metabrowser.app** and the `metab`
CLI:

1. Download **`Metabrowser-<version>-arm64.dmg`** from
   [metabrowser.dev](https://metabrowser.dev) or
   [GitHub Releases](https://github.com/jlevy/metabrowser/releases).
2. Open the disk image, drag **Metabrowser.app** into **Applications**, and open it.
3. Follow the welcome **CLI Setup** prompt to install `uv` and `metab`. Once finished,
   both the Mac app and `metab` discover each other automatically (`metab open` opens
   targets directly in the Mac app).

### Update the macOS App

Choose **Metabrowser > Check for Updates…** in the app (available starting with the
macOS app release paired with `metab` 0.22.0) or run `metab updates` in Terminal
(`metab` 0.22.0 or later), or check
[GitHub Releases](https://github.com/jlevy/metabrowser/releases) directly.
When a newer macOS app release is available, update it first:

1. Download the latest `Metabrowser-<version>-arm64.dmg` from
   [metabrowser.dev](https://metabrowser.dev) or
   [GitHub Releases](https://github.com/jlevy/metabrowser/releases) (or rebuild locally
   with `make macos-dmg`).
2. **Quit Metabrowser (`⌘Q`) first** before replacing the app bundle.
3. Open the disk image, drag **Metabrowser.app** to **Applications**, and choose
   **Replace**.
4. Reopen **Metabrowser** from **Applications**.

Signed upgrades preserve your settings, saved session windows, and macOS folder
permissions. The [macOS build guide](../apps/macos/README.md) has build, test, and
signing details.

### Choose the Runtime and Open a Folder

If a compatible `metab` is already installed, the app discovers it automatically on
launch. If `metab` is missing, older than the app requires, or skipped during automatic
discovery, the app opens a welcome setup prompt; click **Open CLI Setup** to open
**Settings > CLI Setup**, which shows all three setup parts (`metab` CLI, optional
GitHub CLI `gh`, and the Agent Skill) with live status, Astral uv installation
instructions when needed, a copyable
`uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'` command, a
**Copy Instructions for Agent** button, **Check Setup…** (`metab doctor`), and
**Refresh** (while also watching for `metab` to appear automatically).

If the published CLI meets the app’s minimum, follow [Install metab](#install-metab) to
install or update it where the app can find it.
If your preview needs a newer runtime, choose **Metabrowser > Settings… > CLI Setup >
Choose metab…** and select the checkout’s `.venv/bin/metab`. Use **File > Open Folder…**
to open a folder. The app starts its server and displays its files in a window.

If a folder fails to open, **Help > Check Setup…** checks the CLI, tools, and paths the
app uses. If you installed or updated `metab` while the app was running, use **Settings
\> CLI Setup > Refresh**, and restart any open folders the app offers to reload.
See [Choosing a metab](guide-macos-app.md#choosing-a-metab) for discovery and trust
checks and [Checking the Setup](guide-macos-app.md#checking-the-setup) for the report.

### Verify a Download

Before opening a downloaded disk image, you can optionally verify its SHA-256 digest,
immutable GitHub Release asset signature, and GitHub build provenance attestation.
Download both `Metabrowser-<version>-arm64.dmg` and its `.sha256` file from the same
`macos-v*` release on [GitHub Releases](https://github.com/jlevy/metabrowser/releases),
and set `version` to that release number:

```shell
version=<VERSION>   # replace with the macOS App release version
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

### Independent Updates and Compatibility

The `metab` CLI and `Metabrowser.app` release separately, discover each other
automatically, and can be installed or updated in either order at any time:

- **App newer than CLI:** **Settings > CLI Setup**, **Metabrowser > Check for
  Updates…**, the startup Welcome prompt, `metab updates`, and `metab doctor` report the
  minimum `metab` version the app requires and guide updating with
  `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'`.
- **CLI newer than app (compatible):** the app detects the updated `metab` executable
  automatically, uses it for new windows, and offers **Restart Folder** (or **Restart
  Folders**) for already-open windows.
- **CLI newer than app (incompatible):** `metab open` refuses handoff to the older app
  bundle with `app_too_old` (falling back to your web browser when `open_in` is `auto`),
  while `metab updates`, `metab doctor`, **Metabrowser > Check for Updates…**, and
  **Help > Check Setup…** flag the older app bundle with a link to
  [metabrowser.dev](https://metabrowser.dev) and
  [GitHub Releases](https://github.com/jlevy/metabrowser/releases).

### Build the Preview From Source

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

## Install uv

Install uv with its
[official installation instructions](https://docs.astral.sh/uv/getting-started/installation/).
On macOS and Linux that is the standalone installer:

```shell
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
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
release on macOS, x86-64 or ARM64 Linux, or x86-64 Windows (recommended, includes the
SoftSchema native YAML accelerator on GIL-enabled CPython), run:

```shell
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'
metab open ./path/to/directory
```

On Windows ARM64, or if you prefer a plain install or free-threaded interpreter (such as
`--python 3.14t`), run:

```shell
uv tool install metabrowser@latest
metab open ./path/to/directory
```

Metabrowser’s own YAML loader already uses PyYAML’s bundled libyaml `CParser` on every
supported platform (including free-threaded builds and Windows ARM64). Adding the
`yaml-accelerator` extra (`ruamel.yaml.clib`) also accelerates SoftSchema collection
indexing on GIL-enabled CPython.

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
uvx metabrowser@latest open ./path/to/directory
```

For a reproducible local, CI, or agent run, replace `<version>` with the release you
reviewed:

```shell
uvx 'metabrowser@<version>' open ./path/to/directory
```

### YAML Accelerator Details

The `--python 3.14+gil` selector chooses a standard, GIL-enabled CPython build with a
prebuilt `ruamel.yaml.clib` wheel on macOS, x86-64 or ARM64 Linux, and x86-64 Windows.
On platforms without a `ruamel.yaml.clib` wheel (Windows ARM64 or free-threaded builds
such as `--python 3.14t`), use the plain `uv tool install metabrowser@latest` command;
core Metabrowser YAML loading still uses `CParser`, while SoftSchema runs in pure-Python
mode. Run `metab doctor` to check both **Metabrowser YAML parser** and **SoftSchema YAML
parser** modes.

The package installs both `metab` and `metabrowser`. The second name lets `uvx` run the
package by name. To update an accelerated install, keep the accelerator in the
requirement:

```shell
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'
```

For a plain uv install, run `uv tool install metabrowser@latest`. For a pipx install,
run `pipx upgrade metabrowser`. To repair a uv install, add `--reinstall` to the
matching install command and check it with `metab doctor`.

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

Check whether a newer `Metabrowser.app` or `metab` release is available with
`metab updates` (or **Metabrowser > Check for Updates…** in the macOS app).
Before upgrading a production setup, note your current version with `metab --version`
and any installed plugins with `metab plugins list`.

Update `metab` using the command that matches how you installed it:

```shell
# Accelerated uv install (recommended on macOS, Linux, and x86-64 Windows)
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'

# Plain uv install (Windows ARM64 or free-threaded builds)
uv tool install metabrowser@latest

# pipx install
pipx upgrade metabrowser
```

After updating, refresh any installed Agent Skill with `metab skill install --global`
(or `--project`) and run `metab doctor`. If `Metabrowser.app` has folders open, restart
them when prompted so they reload on the updated CLI. If you use third-party plugins,
check [plugin SDK compatibility](plugin-sdk-reference.md#the-sdk-version) before
upgrading across major SDK changes.

To verify a cached repository offline after updating, run:

```shell
METABROWSER_OFFLINE=1 metab serve https://github.com/owner/repo
```

To roll back to a previous release, quit `Metabrowser.app`, stop any running servers,
and reinstall the version you recorded (replacing `<version>` with that release number):

- For a plain uv install, run `uv tool install --reinstall 'metabrowser==<version>'`.
- For an accelerated uv install, run
  `uv tool install --reinstall --python 3.14+gil 'metabrowser[yaml-accelerator]==<version>'`.

Verify with `metab --version` and `metab doctor`, refresh your skill if needed, and
ensure your installed `Metabrowser.app` supports that CLI version (or use `metab serve`
in a web browser until you restore a matching app bundle).

## Diagnose Your Setup

Run Doctor with the same `metab` and environment that encountered the issue:

```shell
metab doctor
metab doctor --json
```

The first command gives a readable report.
The second gives the same checks as JSON for scripts and agents.
The report inspects all three setup parts (`metab`, Git and `gh`, and the Agent Skill)
alongside optional tools, showing how Metabrowser found settings and executables, which
capabilities are affected, and copyable fix commands.
An exit status of zero can include warnings or informational rows for optional tools
(such as unconfigured `gh` or an uninstalled Agent Skill) while local files and local
Git history keep working.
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
neither. Local folder browsing and local Git history work completely fine without `gh`;
missing, outdated, or signed-out `gh` affects only GitHub pull requests, issues, private
repositories, and cloud mirrors.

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

Cached repositories and pull requests need macOS or Linux (including WSL on Windows) and
a filesystem that keeps Unix ownership and permissions; native Windows is not supported
for the GitHub cache.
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

## Code Analysis Setup (`fdu`)

The built-in `code-analysis` plugin is currently in progress and disabled by default
while its views and backend contracts stabilize (`CODE_ANALYSIS_ENABLED` in
`src/metabrowser/builtin_plugins/code_analysis/fdu_status.py`). While disabled,
`metab plugins list` and `metab doctor` report it as disabled without invoking `fdu`,
and the folder **Code** tab stays hidden.

When enabled, `code-analysis` powers the folder **Code** tab (`E`) by running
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

## The Agent Skill

The Metabrowser Agent Skill teaches your coding agent (such as Claude Code, Codex, or
other [Agent Skills](https://agentskills.io/specification)-compatible tools) how to show
you files, diffs, agent logs, and pull requests directly in your Metabrowser window
(`metab open`), inspect the same workspace data from the CLI with full parity, read
bundled offline manuals (`metab docs`), and author or refresh Guided Reviews.

The skill is bundled inside the `metabrowser` package (`metab` 0.22.0 or later), so you
install and update it directly from `metab` with zero Node.js or third-party installer
dependencies (on earlier `metab` releases, use the direct folder copy fallback below):

```shell
# Install globally across all repositories (~/.agents/skills/metabrowser)
metab skill install --global

# Or run from the repository root to install for one repository (.agents/skills/metabrowser)
metab skill install --project
```

Both scopes work, and re-running `metab skill install` after updating `metab` atomically
replaces an unmodified managed copy so it stays matched to your installed CLI release
(pass `--claude` if your agent harness also discovers skills under
`~/.claude/skills/metabrowser` or `.claude/skills/metabrowser`, and always run
`--project` commands from the repository root so install and uninstall target the same
path).

Useful skill commands:

```shell
metab skill status                # Check installed paths and whether they match this metab release
metab skill show                  # Print the bundled SKILL.md to stdout
metab skill uninstall --global    # Remove the global skill directory
metab skill uninstall --project   # Run from the repository root to remove the project skill directory
```

`metab doctor` (and **Settings > CLI Setup** in **Metabrowser.app**) checks whether the
Agent Skill is installed, up to date, outdated, or locally modified, and provides the
`metab skill install --global` command when it is missing or behind your `metab`
release.

### What Installing the Skill Does

`metab skill install` writes two files from the bundled
[`skills/metabrowser/`](../skills/metabrowser/) directory into
`~/.agents/skills/metabrowser/` (with `--global`) or `.agents/skills/metabrowser/` (with
`--project`):

- `SKILL.md`: YAML frontmatter (`name`, `description`, `compatibility`) used for
  automatic skill discovery, plus invocation and task-routing instructions.
- `agents/openai.yaml`: display metadata (`display_name`, `short_description`, and
  `default_prompt` using `$metabrowser`) for Codex and compatible clients.

Rather than duplicating CLI documentation in the skill file, `SKILL.md` routes agents to
`metab --help` and the offline manuals bundled with your installed CLI
(`metab docs <topic>`). At runtime, the skill prefers a local `metab` on `PATH` (faster
and works offline) and falls back to `uvx metabrowser@latest`.

**Fallback installation without `metab`:** If you need to install the skill before
installing `metab`, you can copy `skills/metabrowser/` from a reviewed release tag into
your agent’s skills folder directly.
If your automation uses the third-party `npx skills` installer instead, pin both the
installer package version and a reviewed release tag under the
[supply-chain policy](../SUPPLY-CHAIN-SECURITY.md).

See [What the Skill Covers](guide-working-with-agents.md#what-the-skill-covers) for the
full workflow list and examples, and [Agent Workflows](agent-workflows.md) for the
routing manual the skill uses.

## Uninstall

Follow these steps in order so every optional cleanup action runs while the tool that
performs it is still installed:

1. **Clear local WebKit data in the macOS app (optional, while Metabrowser is open):**
   If you signed in to `github.com` inside **View on GitHub** popovers and want to clear
   saved website data before removing the app, choose **Metabrowser > Clear Website
   Data…** and click **Clear**.

2. **Remove the macOS app:** Quit Metabrowser (`⌘Q`) and move
   `/Applications/Metabrowser.app` to the Trash.
   Optionally remove its local logs, saved session, and preferences:

   ```shell
   rm -rf ~/Library/Logs/Metabrowser ~/Library/Application\ Support/Metabrowser
   defaults delete io.github.jlevy.metabrowser
   ```

3. **Remove the Agent Skill (if installed):** While `metab` is still installed (0.22.0
   or later), remove any managed global or project skill copies (add `--claude` if you
   installed the Claude Code companion link, and run `--project` from the repository
   root):

   ```shell
   metab skill uninstall --global
   # or from the repository root:
   metab skill uninstall --project
   ```

   If you already uninstalled `metab` or copied the folder manually, delete
   `~/.agents/skills/metabrowser` and any project `.agents/skills/metabrowser`
   directories (plus `~/.claude/skills/metabrowser` or `.claude/skills/metabrowser` if
   present).

4. **Remove the `metab` CLI and cached data:** Stop any running `metab serve` processes.
   Optionally clear cached repository mirrors with `metab cache clean --all --apply`,
   then uninstall the CLI:

   ```shell
   uv tool uninstall metabrowser
   # or, if installed with pipx:
   pipx uninstall metabrowser
   ```

   Optionally remove any remaining cache, configuration, and state directories (see
   [storage locations](reference-cli.md#storage-locations)):

   ```shell
   rm -rf ~/.cache/metabrowser ~/.config/metabrowser ~/.local/state/metabrowser
   ```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
