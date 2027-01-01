<p align="center"><img src="images/metabrowser-icon.png" alt="Metabrowser app icon" width="192"></p>

<h1 align="center">Metabrowser</h1>

<p align="center"><a href="https://metabrowser.dev">metabrowser.dev</a></p>

Metabrowser is a fast, local browser for files, structured data, Git history, and GitHub
pull requests, running as a native macOS app or in any web browser.
It is *not* an editor or an agent interface: it works with any coding agent environment,
sits alongside the tools you already use, and effectively replaces browsing files in an
IDE or on `github.com`.

Start with Recent to see what just changed, Treemap to see what takes up space, Activity
to follow Git and GitHub events, and Code to inspect language and folder metrics, while
coding agents query the same workspace through the `metab` CLI and hand any file, diff,
or pull request straight into your window.
Its decoupled Python backend and simple, high-performance JavaScript frontend make it
straightforward for you or your agents to extend for new file types, remote or custom
filesystems, and rich text or graphical visualizations.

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

**Metabrowser.app** and `metab` discover each other automatically regardless of install
order: **Metabrowser.app** finds `metab` on your machine, and `metab open` hands targets
to **Metabrowser.app** when installed on macOS or opens your web browser otherwise
(`--open-in app` or `--open-in browser` overrides it).
Local folders work on macOS, Linux, and Windows; Git history needs Git, and cached
GitHub URLs or pull requests need macOS, Linux, or WSL (plus a signed-in
[GitHub CLI (`gh`)](docs/guide-installation.md#git-and-github-setup) for private URLs or
fresh pull-request data):

```shell
metab open https://github.com/owner/repo/pull/123
```

### Agent Skill for Coding Agents

The optional [Agent Skill](docs/guide-installation.md#the-agent-skill) lets your coding
agent open files, diffs, agent logs, and pull requests directly in Metabrowser, inspect
the same workspace from the CLI, and author
[Guided Reviews](docs/spec-guided-pull-requests.md).
With `metab` 0.22.0 or later, install it directly from `metab` so it stays matched to
your CLI release:

```shell
metab skill install --global   # available across all repositories (~/.agents/skills/metabrowser)
metab skill install --project  # run from the repository root (.agents/skills/metabrowser)
```

Re-run the same command after updating `metab` to refresh the skill.
On `metab` 0.21.0 (or as a fallback), copy `skills/metabrowser/` into
`~/.agents/skills/metabrowser` or `.agents/skills/metabrowser` at the repository root (a
pinned `npx skills` install is also supported).
See the [Installation Guide](docs/guide-installation.md) for checksum verification and
upgrade/rollback steps, or run `metab --help` / `metab docs installation` offline.

<!-- vidtk:metabrowser-demo -->
<picture><source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png"><source srcset="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.webp" type="image/webp"><img src="https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.png" alt="Metabrowser: browse files, docs, pull requests, and commits"></picture>

[Watch the demo as an MP4 video](https://github.com/jlevy/metabrowser/releases/download/demos/metabrowser-demo-b46005626ca4.mp4)

<!-- /vidtk:metabrowser-demo -->

*A walkthrough of file browsing, Quick Search, and pull request review, recorded with
[vidtk](https://github.com/jlevy/vidtk).*

## What It’s Built For

- **Folder overview, treemap, and live grouping.** Explore trees of
  [100,000 files or more](docs/benchmark-scale.md) locally or over
  [SSH](docs/reference-cli.md#remote-directories).
  Compare directories by file count or bytes in Treemap, and group files by age or type
  to track live changes with Git-ignored files clearly separated.
- **Pull requests, commits, and offline review.** Scan cached pull requests, trace
  multi-branch Git history, and read 100,000-line split diffs past
  [GitHub.com’s display limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits#diff-limits).
  Follow [Guided Reviews](docs/spec-guided-pull-requests.md) across single pull requests
  and multi-PR stacks, online or offline.
- **Documents, code, and structured data.** Read rendered Markdown with wide tables,
  LaTeX math, Mermaid diagrams, and a docked outline powered by KPress.
  Switch smoothly across syntax-highlighted code, JSON, YAML, CSV, JSONL, SQLite, and
  agent session logs in [built-in views](docs/reference-files.md#reading-files).
- **Quick Search and keyboard-first flow.** Press `T` to jump to any file or `#` to open
  a pull request from anywhere.
  Navigate trees, diffs, and history with single-key
  [shortcuts](docs/reference-keyboard-shortcuts.md), or hold **Shift** to reveal hints
  inline.
- **Built for people and coding agents.** Install the
  [Agent Skill](docs/guide-installation.md#the-agent-skill) so coding agents can inspect
  files, structured data, diffs, and logs with full CLI parity, open any page in your
  window via `metab open`, and follow
  [working with agents](docs/guide-working-with-agents.md) to author reviews.
- **Native macOS app, web browser, and plugins.** One local Python runtime serves both
  **Metabrowser.app** and any web browser, staying fast online and
  [graceful offline](docs/metabrowser-system-design.md#stay-fast-online-and-graceful-offline).
  Extend it with custom views and data handlers using the
  [Plugin Quickstart](docs/plugin-quickstart.md).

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
  [Metabrowser Concepts](docs/metabrowser-concepts.md),
  [System Design and Principles](docs/metabrowser-system-design.md), and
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
