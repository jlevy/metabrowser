<p align="center"><img src="images/metabrowser-icon.png" alt="Metabrowser app icon" width="192"></p>

<h1 align="center">Metabrowser</h1>

Metabrowser is a lightweight browser for reading files, data, and Git changes.
As agents take on more work, people and agents need a shared view of what changed across
a large file tree or GitHub repository.

Use Recent to find what an agent just changed and Treemap to see where its output takes
up space. From a folder or stack overview, open the diff, report, log, or dataset behind
a result. Agents can inspect the same work from the CLI and open a page for you in your
browser or the [Mac app](docs/guide-macos-app.md).

## Quick Start

Start with the CLI and web browser UI, or download the native macOS app—both use the
same `metab` CLI and can be installed or updated independently.

**CLI and local web browser UI:** with [uv](https://docs.astral.sh/uv/) installed, run
the latest release on the current folder directly in your browser without installing the
Mac app:

```shell
uvx metabrowser@latest serve .
```

Or [install `metab`](docs/guide-installation.md#install-metab) permanently for everyday
use:

```shell
uv tool install metabrowser@latest
metab open ~/notes/todo.md
metab doctor
```

`metab open` automatically discovers and opens targets in the installed native macOS app
when available, or falls back to your web browser.
Pass `--open-in app` or `--open-in browser` (or `--app-bundle-id <id>`) to pick a
destination explicitly, or run `metab open --help`.

**Native macOS app (preview):** download `Metabrowser.app` from
[GitHub Releases](https://github.com/jlevy/metabrowser/releases) and open it (see
[The macOS App](docs/guide-installation.md#the-macos-app) for checksum verification and
alpha launch steps).
If `metab` is missing or needs an update for that app build, the app opens a guided
setup flow with `uv` commands and a button to copy setup instructions for your coding
agent.

Local files need no GitHub account.
For Git history and public repository URLs, install Git.
For private GitHub URLs or fresh pull-request data, also install
[GitHub CLI and sign in](docs/guide-installation.md#git-and-github-setup), then open the
pull request:

```shell
metab open https://github.com/owner/repo/pull/123
```

Run `metab --help` for commands and `metab docs installation` for setup help bundled
with your build.

<!-- vidtk:metabrowser-demo -->
<picture><source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png"><source srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.webp" type="image/webp"><img src="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png" alt="Metabrowser: browse files, docs, pull requests, and commits"></picture>

[Watch the demo as an MP4 video](https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.mp4)

<!-- /vidtk:metabrowser-demo -->

*A walkthrough of file browsing, Quick Search, and pull request review, recorded with
[vidtk](https://github.com/jlevy/vidtk).*

## What It’s Built For

- **Fast, live folder browsing.** Explore trees of
  [100,000 files or more](docs/benchmark-scale.md) on local disks or
  [remote filesystems](docs/reference-cli.md#remote-directories).
  See which files Git ignores in the working tree.
- **Reading and review.** Read Markdown, math, tables, and Mermaid with KPress.
  Review Git history, changes in 100,000-line files, and large pull-request stacks.
  The diff view loads changes progressively, including large comparisons that hit
  [GitHub.com’s display limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits#diff-limits).
  Read a stack’s combined change, open an individual layer, or follow the author’s
  [guided review](docs/spec-guided-pull-requests.md).
- **A small, extensible runtime.** A lightweight Python server serves the same HTML and
  JavaScript interface to your browser or the Mac app, currently in developer preview.
  [Plugins](docs/plugin-quickstart.md) add views for files and directories with web code
  and optional Python data handlers.
- **Fast online, resilient offline.** While online, Metabrowser fetches and prefetches
  within rate-limit headroom for instant transitions; when disconnected or on flaky
  networks, cached local mirrors, Git history, diffs, pull requests, and search stay
  usable from disk. See
  [Stay Fast Online and Graceful Offline](docs/metabrowser-system-design.md#stay-fast-online-and-graceful-offline).
- **CLI for agents.** Run `metab docs` for the installed manuals and `metab open TARGET`
  to show someone a page.
- **Keyboard navigation.** Use one-key shortcuts for common actions.
  Hold **Shift** to reveal the keys beside the controls they operate.

[Metabrowser System Design and Principles](docs/metabrowser-system-design.md) explains
the choices behind these features and how Metabrowser fits alongside file managers,
editors, and agent desktops.

## Built-In Views

- **Folder Overview and Treemap** show recursive file counts and total file sizes.
  Size the map by bytes or file count, color by file type, and open a folder or file
  from its rectangle. [Folder views](docs/reference-files.md#folders-overview-and-treemap)
- **JSON and YAML** have Values, Tree, and Source views.
  Inspect nested fields, Markdown frontmatter, or structured code blocks.
  [Structured data](docs/reference-files.md#data-logs-and-code),
  [Markdown](docs/reference-files.md#markdown)
- **Tables** open CSV, TSV, and SQLite, and turn
  [SoftSchema](https://github.com/jlevy/softschema) collections into rows of records
  with a common JSON Schema.
  Open a collection row to reach its source file.
  [SoftSchema collections](docs/reference-files.md#softschema-collections)
- **Format-specific plugins** also render images, PDFs, code, HTML, and agent logs.
  Source and Bytes provide general-purpose fallbacks, and a plugin can give a new file
  type its own view. [File types and views](docs/reference-files.md#reading-files)

## Installation

Start from either path in [Installation](docs/guide-installation.md):

- **CLI and web browser UI:** install `metab` with `uv tool install metabrowser@latest`
  (or run once with `uvx metabrowser@latest serve .`), with optional Git and GitHub CLI
  setup.
- **Native macOS app (preview):** download `Metabrowser.app` from
  [GitHub Releases](https://github.com/jlevy/metabrowser/releases) and follow its guided
  CLI setup, or build from source.
- **Agent skill (optional):** install
  [the Metabrowser agent skill](docs/guide-installation.md#the-agent-skill) to let a
  coding agent inspect repositories and open files or reviews for you.

## Scale

Metabrowser indexes a tree in the background, so the first view does not wait for a full
crawl. [The scale benchmark](docs/benchmark-scale.md) measures how soon a large tree
shows counts, how long its scan takes, and the server’s memory, on a corpus anyone can
regenerate. Indexing stops at 1,000,000 files by default.
Adjust the [global inventory limit](docs/reference-cli.md#global-settings) to suit your
trees and available memory.
Higher limits use more memory and discovery time.
Improving large-tree performance remains part of the
[load-time plan](docs/project/specs/active/plan-2026-08-21-load-time-performance.md).

## Documentation

- [Documentation index](docs/README.md) for features, formats, and contributor
  procedures
- [UI Walkthrough](docs/guide-ui-walkthrough.md) for a tour of Files, Commits, and Pulls
- [Metabrowser Concepts](docs/metabrowser-concepts.md) for sources, models, and views
- [Command Line](docs/reference-cli.md) and [Agent Workflows](docs/agent-workflows.md)
  for using Metabrowser.
  Run `metab --help` for commands
- [Plugin Quickstart](docs/plugin-quickstart.md) for extending the browser

## Security

> [!WARNING]
> Metabrowser is a local tool for trusted users, not a public web server.
> It listens only on your own machine by default; load only plugins you trust, and never
> expose it to the internet.
> See the [security policy](SECURITY.md).

## Contributing

See [Contributing](CONTRIBUTING.md) and [Development](docs/dev-workflow.md).

## License

AGPL-3.0-or-later; see [LICENSE](LICENSE). [NOTICE.md](NOTICE.md) lists vendored
components and their licenses.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
