# Installation

To open a folder in a web browser, install the Python package `metabrowser` with uv and
run its command, `metab`. The [native macOS preview](#the-macos-app) uses the same
command to serve its windows.
The [agent skill](#the-agent-skill) lets a coding agent open the same files and reviews
for you.

## Release Status

The CLI is published on [PyPI](https://pypi.org/project/metabrowser/). Run
`metab --version` to see which release you have.
These guides follow `main`. For changes since the latest release, see the
[changelog](../CHANGELOG.md) and its [unreleased entries](../changelog.d/).

The macOS app is a developer preview built from source on your Mac.
A public disk image and Homebrew cask are pending.
Published downloads appear on
[GitHub Releases](https://github.com/jlevy/metabrowser/releases).
For this preview, the app needs `metab` 0.14.0 or later, available from PyPI.
[The macOS App](#the-macos-app) explains how to select a compatible runtime.

## Requirements

| To | You need |
| --- | --- |
| Run `metab` | Python 3.12 or later, which uv downloads when the machine has none |
| Read commits, open repositories, and review pull requests | Git, and the GitHub CLI for GitHub, as [Git and GitHub Setup](#git-and-github-setup) describes |
| Run the macOS app | A Mac with Apple silicon, on macOS 26 or later |
| Build the macOS app | Xcode 26.6 or later, with Swift 6.3 or later |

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

To open a folder once, let uv run the latest release in a tool environment:

```shell
uvx metabrowser@latest ./path/to/directory
```

For a reproducible local, CI, or agent run, replace `<version>` with the release you
reviewed:

```shell
uvx 'metabrowser@<version>' ./path/to/directory
```

On macOS and on x86-64 or ARM64 Linux, install `metab` with the YAML accelerator for
everyday use. The native parser speeds up indexing folders with many YAML records.

```shell
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]'
metab ./path/to/directory
```

The `3.14+gil` selector chooses a standard, GIL-enabled CPython build with a parser
wheel. On other platforms, use `uv tool install metabrowser` for the pure-Python parser.
To keep a free-threaded Python, use the plain install with its interpreter selector,
such as `--python 3.14t`.

The package installs both `metab` and `metabrowser`. The second name lets `uvx` run the
package by name. To upgrade an accelerated install, name the reviewed release and keep
the accelerator in the requirement:

```shell
uv tool install --upgrade --python 3.14+gil 'metabrowser[yaml-accelerator]==<version>'
```

For a plain install, use `uv tool install --upgrade 'metabrowser==<version>'`. For a
pipx install, use `pipx upgrade metabrowser`. To repair a uv install, add `--reinstall`
to the matching install command and check it with `metab --doctor`.

Metabrowser installs KPress, its Markdown renderer, at the exact version that
`pyproject.toml` and `uv.lock` record.
Do not install a second KPress beside it or override it with a workspace source.
No Node.js, npm, or database is needed to run Metabrowser.

To run the code on `main` before it is released, use a source checkout:
[Development](development.md#set-up) has the setup, and then

```shell
make install
uv --config-file uv.toml run --frozen metab ./path/to/directory
```

### The Experimental fdu Engine

The `fdu` extra adds a second, experimental
[inventory engine](command-line.md#the-inventory-engine), the native index of
[fdu](https://github.com/jlevy/fdu), at the one fdu release this Metabrowser runs.
Python stays the engine unless a command or `config.yml` names `fdu`. fdu publishes
builds for standard, GIL-enabled CPython on macOS, Linux, and Windows, and none for a
free-threaded Python, so install it with the same interpreter selector as the
accelerator, and both extras together if you use both:

```shell
uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator,fdu]'
metab --inventory-provider fdu ./path/to/directory
```

`metab --doctor` lists fdu as installed, with its release, or not installed, or
installed at a release this Metabrowser does not run.
Choosing fdu where it is not installed, or not at that release, stops the command with
the step that installs it, and never serves with Python instead.
[Its engine document](project/architecture/arch-inventory-engine-fdu.md) says what it
does differently while it is experimental.
In a source checkout, `make test-fdu` installs the extra and runs the tests with fdu
selected; `uv sync` without `--extra fdu`, as `make install` runs it, removes the extra
again, so pass `--extra fdu` to each `uv run` that should have it.

## Git and GitHub Setup

Git and the GitHub CLI (`gh`) are separate tools; installing Metabrowser installs
neither.

| What you want to do | Extra tools |
| --- | --- |
| Browse local files | None |
| Read commits and diffs | Git |
| Open a public repository URL | Git; cloning is anonymous |
| Fetch a repository’s pull requests | `gh`, signed in to github.com |
| Open a private GitHub repository | Git and `gh`, signed in with access to it |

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

Check the tools and the signed-in account in the terminal that runs `metab`:

```shell
git --version
gh --version
gh auth status --active --hostname github.com
```

`metab --doctor` runs the same check Metabrowser runs before GitHub work and prints
`gh`’s path and version, the account, its token scopes, and the step that fixes a
problem. It also checks Git against both floors, `metab` itself, and the configuration
and cache directories ([Diagnostics](command-line.md#diagnostics-and-plugins)), so it is
the first thing to run when something does not work.
A private repository needs a token with the `repo` scope, which `gh auth login` grants
by default.

If `gh` says you are not signed in, run `gh auth login --hostname github.com` and check
again. A saved login is enough; for headless use `gh` also reads an
[environment token](https://cli.github.com/manual/gh_help_environment). Metabrowser
takes GitHub credentials only from `gh` and never asks for a token itself.

If a command is not found, install it or put it on `PATH` in the terminal that starts
Metabrowser.
If `gh auth status` reports a connection failure, restore the network first;
signing in again does not fix it.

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
[Reviewing pull requests](reviewing-pull-requests.md) covers what these tools enable.

## The macOS App

### Build the preview

Use an Apple silicon Mac with the Xcode version in [Requirements](#requirements).
Install the repository’s [pinned uv and Node versions](development.md#set-up).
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
[Opening From a Terminal or an Agent](macos-app.md#opening-from-a-terminal-or-an-agent).

### Choose the runtime and open a folder

If the published CLI meets the app’s minimum, follow [Install metab](#install-metab) to
install or upgrade it where the app can find it.
If your preview needs a newer runtime, choose **Metabrowser > Settings… > Runtime >
Choose metab…** and select the checkout’s `.venv/bin/metab`. Use **File > Open Folder…**
to open a folder. The app starts its server and displays its files in a window.

If a folder fails to open, **Help > Check Setup…** checks the runtime, tools, and paths
the app uses. If you installed or updated `metab` while the app was running, click
**Refresh** in the Runtime tab.
Restart any folder servers the app offers to restart.
See [Choosing a metab](macos-app.md#choosing-a-metab) for discovery and trust checks and
[Checking the Setup](macos-app.md#checking-the-setup) for the report.

To update the preview, rebuild it from an updated checkout.
The CLI updates separately.
A disk image you build with `make macos-dmg` is signed for the Mac that built it.
Drag the app from the image to Applications and open it there.
The [macOS build guide](../apps/macos/README.md) has the build, test, and signing
details.

## The Agent Skill

The repository publishes a Metabrowser skill for coding agents:

```shell
npx skills add jlevy/metabrowser --skill metabrowser
```

That shorthand follows the installer’s own defaults, which suits interactive use.
Automation should pin the installer version and a source tag, reviewed under the
[supply-chain policy](../SUPPLY-CHAIN-SECURITY.md) like any other dependency.

The skill installs no Metabrowser: it runs a local `metab` when there is one and
otherwise `uvx metabrowser@latest`. It carries no version pin, so it does not go stale
between releases. Enforce the release cool-off in uv configuration instead, wherever the
agent runs: set `exclude-newer` in the uv configuration of the agent’s environment, or
`UV_EXCLUDE_NEWER` in that environment, as the
[supply-chain policy](../SUPPLY-CHAIN-SECURITY.md) requires.
The skill is tested against the `metab` of its own commit, so a skill installed from a
release tag matches that release, and the skill on `main` can name a flag or route that
no release has yet; it then needs the `metab` of a source checkout, as
[Install metab](#install-metab) describes for the code on `main`.
[Working with agents](working-with-agents.md) describes what the skill does.

## Uninstall

```shell
uv tool uninstall metabrowser
```

That removes both commands.
The cache of cloned repositories and pull-request records, and `config.yml`, stay in the
directories [storage locations](command-line.md#storage-locations) names; delete them,
with no server running, to remove those too.
To remove the macOS app, quit it and move it to the Trash; Help > Reveal Logs Folder
shows the logs it leaves, and it keeps its saved session in its folder under
`~/Library/Application Support`. Remove the agent skill with the installer that added
it.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
