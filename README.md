<p align="center"><img src="images/metabrowser-icon.png" alt="Metabrowser app icon" width="192"></p>

<h1 align="center">Metabrowser</h1>

<p align="center"><a href="https://metabrowser.dev">metabrowser.dev</a></p>

Metabrowser is a fast, local browser for files, structured data, Git history, and GitHub
pull requests. It gives people and coding agents one shared view of a folder or
repository in a native macOS app or your web browser.

Use Recent to see what changed, Treemap to see what takes up space, Activity to follow
Git and GitHub events, and Code to inspect language and folder metrics.
Agents can inspect the same workspace from the `metab` CLI and open any file, diff, or
pull request directly in your window.

## Quick Start

Choose one of two install paths (both share the `metab` CLI and update independently):

### On macOS (Recommended): Native macOS App and CLI

Requires **Apple silicon (`arm64`) and macOS 26 or later** (no Intel Mac build).
Starting with the native app walks you through installing `uv` and `metab`, giving you
**both** the desktop app and the CLI:

1. Download the signed macOS disk image (`Metabrowser-<version>-arm64.dmg`) from
   [metabrowser.dev](https://metabrowser.dev) or
   [GitHub Releases](https://github.com/jlevy/metabrowser/releases) (look for **macOS
   App v\***; Developer ID signed and Apple notarized).
2. Open the disk image, drag **Metabrowser.app** to **Applications**, and launch it.
3. Follow the welcome setup prompt to install `uv` and `metab` (includes copyable
   commands and a one-click prompt for your coding agent).

### On Linux, Windows, Intel Mac, or CLI and Web Browser Only

Install `metab` with [uv](https://docs.astral.sh/uv/) (no Mac app required):

```shell
uv tool install metabrowser@latest
metab open .
```

Or run once without installing:

```shell
uvx metabrowser@latest serve .
```

`metab open` opens targets in **Metabrowser.app** when installed on macOS, or in your
web browser otherwise (`--open-in app` or `--open-in browser` overrides it).
Local folders work on macOS, Linux, and Windows; Git history needs Git, and cached
GitHub URLs or pull requests need macOS, Linux, or WSL (plus a signed-in
[GitHub CLI (`gh`)](docs/guide-installation.md#git-and-github-setup) for private URLs or
fresh pull-request data):

```shell
metab open https://github.com/owner/repo/pull/123
```

For coding agents, install the optional
[Agent Skill](docs/guide-installation.md#the-agent-skill) with
`npx skills add jlevy/metabrowser --skill metabrowser`. See the
[Installation Guide](docs/guide-installation.md) for checksum verification and
upgrade/rollback steps, or run `metab --help` / `metab docs installation` offline.

<!-- vidtk:metabrowser-demo -->
<picture><source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png"><source srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.webp" type="image/webp"><img src="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png" alt="Metabrowser: browse files, docs, pull requests, and commits"></picture>

[Watch the demo as an MP4 video](https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.mp4)

<!-- /vidtk:metabrowser-demo -->

*A walkthrough of file browsing, Quick Search, and pull request review, recorded with
[vidtk](https://github.com/jlevy/vidtk).*

## What It’s Built For

- **Fast, live folder browsing.** Explore trees of
  [100,000 files or more](docs/benchmark-scale.md) on local disks or
  [remote filesystems](docs/reference-cli.md#remote-directories), with Git-ignored files
  clearly separated.
- **Reading and code review.** Read Markdown, LaTeX math, tables, and Mermaid with
  KPress and configurable font themes.
  Review Git history, 100,000-line diffs, and multi-PR stacks, including large
  comparisons past
  [GitHub.com’s display limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits#diff-limits)
  and [guided reviews](docs/spec-guided-pull-requests.md) that pair narrative
  walkthroughs with real diff excerpts across single pull requests and whole stacks.
- **Native macOS app or web browser, one extensible runtime.** A lightweight Python
  server serves the same interface to **Metabrowser.app** or any browser.
  [Plugins](docs/plugin-quickstart.md) add custom file and folder views with web code
  and optional Python data handlers.
- **Fast online, resilient offline.** Retains rendered surfaces and prefetches within
  rate-limit headroom while online; cached repositories, Git history, diffs, pull
  requests, and fonts keep working offline.
  See
  [Stay Fast Online and Graceful Offline](docs/metabrowser-system-design.md#stay-fast-online-and-graceful-offline).
- **CLI and Agent Skill for coding agents.** Install the
  [Agent Skill](docs/guide-installation.md#the-agent-skill) so coding agents can inspect
  files, structured data, diffs, and logs with full CLI parity, open any page directly
  in your window with `metab open TARGET`, read bundled offline manuals via
  `metab docs`, and author or refresh guided PR and stack reviews.
  See [Working With Agents](docs/guide-working-with-agents.md).
- **Keyboard navigation.** Use single-key shortcuts for common actions; hold **Shift**
  to reveal shortcut hints inline.

See [Metabrowser System Design and Principles](docs/metabrowser-system-design.md) for
the architecture and design rationale.

## Built-In Views

- **Folder Overview, Treemap, and Activity** show recursive file counts, byte sizes, and
  a unified Git and GitHub event timeline.
  [Folder views](docs/reference-files.md#folders-overview-and-treemap)
- **Code Analysis** measures code, comment, and blank lines by language and folder with
  complexity and dependency views (optional
  [`fdu`](docs/guide-installation.md#code-analysis-setup-fdu)).
- **JSON and YAML** provide Values, Tree, and Source views, including Markdown
  frontmatter and structured code blocks.
  [Structured data](docs/reference-files.md#data-logs-and-code),
  [Markdown](docs/reference-files.md#markdown)
- **Tables** open CSV, TSV, PSV, JSONL/NDJSON, SQLite, and
  [SoftSchema](https://github.com/jlevy/softschema) collections with filtering, sorting,
  and record inspection.
  [SoftSchema collections](docs/reference-files.md#softschema-collections)
- **Format-specific plugins** render images, PDFs, syntax-highlighted code, HTML, and
  agent logs, with Source and Bytes fallbacks.
  [File types and views](docs/reference-files.md#reading-files)

## Scale

Metabrowser indexes trees in the background so the first view opens without waiting for
a full crawl ([scale benchmark](docs/benchmark-scale.md)). Indexing stops at 1,000,000
files by default; adjust the
[global inventory limit](docs/reference-cli.md#global-settings) for larger trees.

## Documentation

- [metabrowser.dev](https://metabrowser.dev) for the quick start, feature demos, and
  online manuals
- [Installation Guide](docs/guide-installation.md) and
  [The macOS App](docs/guide-macos-app.md)
- [UI Walkthrough](docs/guide-ui-walkthrough.md) for a tour of Files, Commits, and Pulls
- [Working With Agents](docs/guide-working-with-agents.md) and
  [Agent Workflows](docs/agent-workflows.md) for the Agent Skill, page handoffs, and CLI
  parity
- [Guided Pull Requests](docs/spec-guided-pull-requests.md) for narrative single-PR and
  stack walkthroughs
- [Command Line](docs/reference-cli.md),
  [Metabrowser Concepts](docs/metabrowser-concepts.md), and
  [Documentation index](docs/README.md)
- [Plugin Quickstart](docs/plugin-quickstart.md) for extending Metabrowser

## Security

> [!WARNING]
> **Never host Metabrowser as a public-facing website.** Metabrowser is not designed or
> considered secure for public internet exposure.
> It is for local browsing over secure channels only: locally on your own machine (it
> binds to `127.0.0.1` by default) or through an SSH tunnel to trusted filesystems.
> Load only plugins you trust, and see the [security policy](SECURITY.md).

## Contributing

See [Contributing](CONTRIBUTING.md) and [Development](docs/dev-workflow.md).

## License

AGPL-3.0-or-later; see [LICENSE](LICENSE). [NOTICE.md](NOTICE.md) lists vendored
components and their licenses.
Provided “as is”, without warranty of any kind.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
