# Feature: Holistic Redesign of the `metab` CLI

**Date:** 2026-12-23

**Author:** Joshua Levy (with Antigravity)

**Status:** Done — Phases 1–3 merged to `main` (PRs #1153, #1169, #1170, #1182; epics
`mb-p573` and `mb-anv9` closed).

## Overview

The `metab` command-line interface has accumulated substantial accidental complexity.
Although the underlying capabilities are strong—serving local folders and Git mirrors,
in-process ASGI inspection, inventory walks, File Diff Format computation, desktop app
handoff, repository cache maintenance, recent-target tracking, settings, plugins,
diagnostics, and bundled manuals—the CLI exposes them as **20 modes (default serve plus
19 mutually exclusive mode flags) and 67 parameters stuffed into a single flat
command**. Its `--help` output alone spans 358 lines (~33.7 KB) across 12 boxed panels.

This document first conducts a full forensic assessment of the current CLI’s
inconsistencies, overlapping concepts, and accumulated cruft, compares it against the
project’s CLI guidelines (`python-cli-patterns`, `typescript-cli-tool-rules`,
`rust-cli-rules`) and the `tbd` reference CLI, and then proposes a clean,
subcommand-based redesign built on a small set of composable concepts.

## Goals

- **Organize around irreducible, composable concepts** (Target, View, Inspect, Manage,
  Diagnose/Docs) rather than accumulating one-off mode flags.
- **Move to a clean subcommand architecture** (`metab open`, `metab serve`,
  `metab remote`, `metab fetch`, `metab show`, `metab api`, `metab walk`, `metab diff`,
  `metab config`, `metab cache`, `metab recent`, `metab plugins`, `metab logs`,
  `metab doctor`, `metab check`, `metab docs`, `metab help`) with concise, grouped,
  scannable help modeled on `tbd --help`.
- **Eliminate flag and output-format schisms**: one global `--json` flag everywhere, one
  `--color <auto|always|never>` policy respecting `NO_COLOR`/`FORCE_COLOR`/TTY, one
  unified `OutputManager` separating stdout data from stderr diagnostics, and consistent
  error formatting and exit codes.
- **Unify operator configuration**: bring every `config.yml` preference
  (`inventory_max_files`, `open_in`, `present_browser`) under one `metab config`
  surface.
- **Eliminate the hand-rolled secondary parser and eager import tax** in `cli/main.py`
  by letting Click/Typer command groups own option scoping and importing heavy handlers
  lazily per command.
- **Keep every consumer and contract in lockstep** (`apps/macos/metab-contract.toml`,
  `skills/metabrowser/SKILL.md`, `devtools/check_parity.py`, remote SSH, browser UI
  hints, bundled manuals, and golden transcripts) with zero speculative compatibility
  layers.

## Non-Goals

- Changing `/api/*` HTTP route paths, query parameters, or JSON response envelopes.
- Changing core server, inventory, diff, cache, or plugin runtime semantics.
- Introducing new third-party Python CLI dependencies (the redesign stays on the
  existing `typer`/`click` stack in `pyproject.toml`).
- Renaming existing `METABROWSER_*` / `METAB_*` environment variables in the same change
  (their inconsistencies are documented in the audit below and can be addressed
  separately if desired).
- Implementing unbuilt features such as Host Mode (`mb-ycjx`), enclosing-repo root
  resolution (`mb-2wfk`), or native app installation (`mb-92d9`)—though the redesign
  ensures each has an obvious, conflict-free home.

* * *

## Background and Forensic Assessment

### 1. How the Current CLI Became Cruft

Metabrowser originally shipped subcommands (`serve`, `walk`, `plugins`, `remote`). It
was later flattened into a single command (`metab [OPTIONS] [ROOT]`) so bare `metab .`
would work like macOS `open .`, with every other operation selected by a flag.

That single decision broke down as Metabrowser grew from 4 operations to **20 modes**
(default serve plus 19 mode flags, alongside `--event-log`, `--version`, and 40+
mode-specific options).
Because each new capability was added incrementally by different sessions onto the same
`_metab()` function in `src/metabrowser/cli/main.py`:

- `_metab()` now has **67 parameters** (`ctx`, `root`, and 65 `typer.Option` parameters)
  in a **1,546-line** module.
- `metab --help` renders **358 lines / 33,710 bytes** across **12 Rich-boxed panels**—8
  to 10 terminal screens of narrow-column prose that cannot be scanned.
- Because Click/Typer can no longer scope options per command, `cli/main.py` maintains a
  **hand-rolled secondary CLI parser** on top of Click:
  - `_resolve_mode()` manually checks 19 mutually exclusive mode flags.
  - `_MODE_OPTIONS` (103 lines) hand-maps 20 modes to allowed Click parameter names.
  - `_MODE_LABELS` and `_OPTION_LABELS` duplicate option names solely for error
    messages.
  - `_MODE_FORMATS` hand-checks `--format` domains per mode.
  - `_explicit_params()` reaches into Click’s internal `ParameterSource` by string name
    (`source.name == "COMMANDLINE"`) because Typer vendors Click.
  - `_reject_root()` / `_require_root()` / `_root_required()` manually enforce whether
    the single positional `ROOT` is required or forbidden per mode.
- **Startup tax on lightweight commands:** `cli/main.py` eagerly imports `cli.serve`
  (pulling `uvicorn`, `webbrowser`, `server_utils`, `delivery`, `git.process`),
  `cli.plugins` (`plugin_loader`, `keymap`), `cli.remote`, and `cli.walk_cli` at import
  time before knowing which mode was requested.
  As [CLI Architecture](../../architecture/arch-cli.md#presenting-to-the-app) already
  observes, lightweight invocations like `--version`, `--recent`, and
  `--present --dry-run` pay serve mode’s import cost unnecessarily.

### 2. Complete Inventory of Current Modes

| # | Current invocation | Takes `ROOT`? | JSON / format flags | Primary consumers |
| --- | --- | --- | --- | --- |
| 1 | `metab ROOT` (default) | Required (or `--event-log`) | None | Humans, macOS app supervisor, `--remote`, `--present` browser fallback |
| 2 | `metab ROOT --present` | Required | `--format text\|json` | Agents, skill, macOS app (`--dry-run`) |
| 3 | `metab --remote HOST --path DIR` | Forbidden | None | Humans, agents |
| 4 | `metab ROOT --no-serve` | Required (Git URL only) | None | Humans, agents, macOS app failure hint |
| 5 | `metab ROOT --show PATH` | Required (or `--event-log`) | `--format text\|json` | Humans, agents, parity goldens |
| 6 | `metab ROOT --api ROUTE` | Required (or `--event-log`) | Unset (headers+JSON), `--format json\|yaml` | Agents, macOS app (cache/event-log), parity goldens |
| 7 | `metab ROOT --walk` | Required (or `--event-log`) | `--format text\|json\|yaml` + `--stream` | Humans, agents, benchmarks, goldens |
| 8 | `metab ROOT --diff SPEC` | Required | `--format text\|json` | Humans, agents, diff goldens |
| 9 | `metab ROOT --check-api` | Required (or `--event-log`) | None | Dev workflow, wheel smoke check, parity |
| 10 | `metab --settings` (`--set`, `--reset`) | Forbidden | `--json` | Humans, agents, browser UI cap hint |
| 11 | `metab --cache-list` | Forbidden | `--format text\|json` | Humans, agents |
| 12 | `metab --cache-clean` | Forbidden | `--format text\|json` | Humans, agents |
| 13 | `metab --recent` | Forbidden | `--json` | Humans, macOS app Open Recent / Dock |
| 14 | `metab ROOT --recent-add` | Required | None | macOS app |
| 15 | `metab ROOT --recent-forget` | Required | None | Humans, macOS app |
| 16 | `metab --recent-clear` | Forbidden | None | Humans, macOS app |
| 17 | `metab --plugins` | Forbidden | `--json` | Humans, agents, macOS app Settings |
| 18 | `metab --plugin NAME` | Forbidden | `--json` | Humans, agents, plugin authors |
| 19 | `metab --doctor` | Forbidden | `--json` | Humans, agents, macOS app Check Setup |
| 20 | `metab --help-topic TOPIC` | Forbidden | None (Markdown) | Humans, agents, skill |

### 3. Taxonomy of Inconsistencies and Needless Complexity

Every finding below was verified directly in `src/metabrowser/cli/`,
`docs/reference-cli.md`, `apps/macos/metab-contract.toml`, and open beads.

#### A. The `--json` vs `--format json` Schism (6 Incompatible Behaviors)

Different modes accept mutually incompatible flags to request JSON, and reject the other
with a usage error:

| Mode family | How to request JSON | Accepts YAML? | Behavior when omitted | Refuses |
| --- | --- | --- | --- | --- |
| `--plugins`, `--plugin`, `--doctor`, `--recent`, `--settings` | `--json` | No | Human text | `--format json` |
| `--show`, `--present`, `--cache-list`, `--cache-clean` | `--format json` | No (refused in `_MODE_FORMATS`) | Human text | `--json` |
| `--diff` | `--format json` | No (**not in `_MODE_FORMATS`**; checked inside `run_diff`, prints `diff error:` and exits 2) | Human text | `--json` |
| `--walk` | `--format json` | Yes (`--format yaml`) | Human text | `--json` |
| `--api` | `--format json` (bare JSON) | Yes (`--format yaml`, bare YAML) | **Magic third mode**: Click default is `"text"`, explicit `--format text` is **refused**, and unset `"text"` is silently reinterpreted as `("json", headers=True)` | `--json` and `--format text` |
| `--no-serve`, `--check-api`, `--recent-add/forget/clear` | None | No | Human text | Both |

No human or agent can predict from memory whether a given `metab` command takes `--json`
or `--format json`.

#### B. Subcommands Disguised as Hyphenated Top-Level Flags

Four resource families already have subcommand semantics, forcibly flattened into
hyphenated flags:

- **Recent targets (4 top-level flags):** `--recent`, `--recent-add`, `--recent-forget`,
  `--recent-clear`.
- **Repository cache (2 top-level flags + 1 negative verb):** `--cache-list`,
  `--cache-clean`, and `--no-serve` (which acquires a Git source into the cache).
- **Plugins (plural vs singular flag):** `--plugins` (list) vs `--plugin NAME` (show).
- **Settings (flag-on-a-flag):** `--settings --set NAME VALUE` and
  `--settings --reset NAME`.
- **Diff (namespace-prefixed flags):** `--diff SPEC` with `--diff-patch PATH` and
  `--diff-check`, prefixed solely because all 67 parameters share one flat namespace.

#### C. Overloaded, Contradictory, and Unintuitive Option Names

1. **`--path` has three incompatible meanings across modes:**
   - In serve and `--present`: optional relative subpath inside `ROOT` to select.
   - In `--walk`: optional subtree directory (and rejected unless `--format json|yaml`
     with `--all-at-once`).
   - In `--remote`: **required** remote root directory (while `ROOT` is forbidden).
2. **`--port` vs `--base-port`:** Both mean “first TCP port to try, walking upward”
   (default 8411), named `--port` in serve mode and `--base-port` in `--remote`.
3. **`--age` vs `--older-than`:** `--walk --age` takes a recency window (`live`, `1h`,
   `24h`, `7d`, `30d`, meaning *newer than*);
   `--cache-list`/`--cache-clean --older-than` takes `<N>d` (whole days only, meaning
   *older than*).
4. **`--no-serve` is a negative verb:** It means “acquire/fetch a Git source into the
   cache and refresh its PR record,” yet is named after what it does *not* do because
   serving is implicit.
5. **`--present` is design-doc jargon:** Users naturally expect `open` (as in “open this
   file or PR in the app or browser”), not `--present`. Worse, because `ROOT` is
   positional, agent sandbox allow-rules in
   [Working With Agents](../../../guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)
   must instruct agents to *always write `--present` before `ROOT`*
   (`metab --present ROOT`) just so prefix matching works!
   A subcommand (`metab open ...`) makes prefix matching automatic by construction.
6. **`--help-topic index` uses a magic sentinel string** instead of a subcommand
   (`metab docs` / `metab help`).
7. **`--event-log` is a pseudo-`ROOT` flag** that replaces `ROOT` inside `_metab()` and
   forbids passing `ROOT`. Even more tellingly, to implement **Help > Open Event Log**,
   the macOS app currently launches
   `metab <AppSupportDir> --api /api/event-log?limit=1 --format json`
   (`apps/macos/metab-contract.toml` `event-log`)—spinning up an entire in-process ASGI
   server pointed at its own Application Support folder solely to ask where the event
   log directory is and what its newest segment filename is!
8. **Redundant argument spelling in `--show`:** Inspecting a GitHub URL requires
   repeating information the URL already carries, e.g.
   `metab https://github.com/owner/repo/pull/123 --show /pull/123` or
   `metab https://github.com/owner/repo/blob/main/README.md --show README.md`.
   Similarly, local inspection always forces a leading `.` (`metab . --api /api/routes`,
   `metab . --diff main..feature`, `metab . --show README.md`, `metab . --walk`).

#### D. Settings vs. `config.yml` Schism

All three operator preferences live side-by-side under the `config:` mapping in
`config.yml`:

- `inventory_max_files` (`src/metabrowser/user_settings.py`)
- `open_in` (`src/metabrowser/open_in.py`)
- `present_browser` (`src/metabrowser/open_in.py`)

Yet `metab --settings` only knows about `inventory_max_files`. Running
`metab --settings --set open_in browser` fails with `Unknown setting 'open_in'`, and
[Using the Metabrowser Command Line](../../../reference-cli.md#choosing-the-app-or-a-browser)
instructs users to hand-author a 10-line YAML file with `softschema:` boilerplate to set
`open_in` or `present_browser`! Meanwhile, `metab --settings` is not even named `config`
despite editing `config.yml`.

#### E. Error Formatting, Exit Codes, Color, and Terminal Hygiene Gaps

- **Inconsistent error prefixes and exit codes:**
  - Most commands raise `CLIError` → `Error: <msg>` on stderr, exit `1`.
  - `diff_cli.py` prints `diff error: <msg>` and exits **`2`** even for runtime failures
    (Git errors, missing patches, unapplicable diffs)—conflating Click’s usage-error
    code `2` with operational failures.
  - `plugins.py` (`--plugin NAME --json`) emits
    `{"error": ..., "discovery_errors": ...}` JSON on stderr, while every other `--json`
    / `--format json` command prints plain `Error: ...` text on stderr.
- **No color/terminal presentation policy:** `metab` has no
  `--color <auto|always|never>` flag, does not explicitly enforce
  `NO_COLOR`/`FORCE_COLOR` precedence across help and command output, and renders
  Typer’s heavy Rich Unicode boxes (`╭─ ... ─╮`) whenever `rich` is installed (which
  `typer>=0.26.8` pulls in transitively).
- **Silent option-ignoring and literal duplication (tracked as open bugs):**
  - `mb-j6zd`: CLI accepts options it then silently ignores (e.g., `--detail` with
    `--format json`, `--stream` with `--format text`, `--zone`/`--project` without
    `--gcp`).
  - `mb-iktn`: `--diff` help text claims `--format` accepts `yaml` and omits `A...B`.
  - `mb-4brq`: CLI option defaults (`max_depth=20`, `index_timeout=60.0`,
    `zone="us-central1-b"`) duplicate constants as literals in `main.py`.
  - `mb-1t99`: Hand-maintained `_MODE_OPTIONS` / `_MODE_LABELS` / `_OPTION_LABELS`
    tables drift and require mechanical duplication on every CLI change.
  - `mb-1cpe`: `metab --api` prints C1 control and bidi characters raw to the terminal
    because there is no centralized `OutputManager` boundary.

#### F. Environment Variable Prefix Drift (Noted for Awareness)

Across [Environment Variables](../../../reference-cli.md#environment-variables), three
naming conventions coexist:

- `METABROWSER_*` (20+ variables: `METABROWSER_CACHE_DIR`, `METABROWSER_CONFIG_DIR`,
  `METABROWSER_OPEN_IN`, `METABROWSER_LOG_LEVEL`, …)
- `METAB_*` (3 trust variables: `METAB_UNTRUSTED`, `METAB_ACTIVE_CONTENT`,
  `METAB_ALLOW_EDITS`)
- Unprefixed (2 variables: `STRUCTURED_PARSE_MAX_BYTES`, `STRUCTURED_CACHE_SIZE`)

Standardizing env vars is outside the CLI command redesign’s first pass (kept as a
Non-Goal to avoid unnecessary churn), but worth tracking so new flags do not widen the
drift.

### 4. Lessons From `tbd` and CLI Guidelines

Reviewing `tbd`’s CLI source (`packages/tbd/src/cli/`: `cli.ts`, `commands/`,
`lib/output.ts`, `lib/base-command.ts` in `github.com/jlevy/tbd`) alongside
`tbd guidelines python-cli-patterns`, `typescript-cli-tool-rules`, and `rust-cli-rules`
highlights five high-leverage practices that directly fix `metab`’s problems:

1. **Grouped, unboxed, 1-screen root `--help`:** `tbd --help` organizes 40+ commands
   into short titled groups (`Documentation:`, `Setup & Configuration:`,
   `Working With Issues:`, `Maintenance:`), 2-space indented, with 1-line descriptions,
   concise global options at the top, and a brief Getting Started footer—no heavy
   Unicode boxes, terminal width capped at ~88 characters, colored only when stdout is a
   TTY (or `--color always`).
2. **One command file per command/group + shared `lib/`:** `tbd` separates command
   registration (`cli.ts`), per-command files (`commands/*.ts`), and shared CLI
   infrastructure (`lib/context.ts`, `lib/output.ts`, `lib/errors.ts`,
   `lib/exit-codes.ts`). This aligns directly with `python-cli-patterns` (`cli.py`,
   `commands/`, `lib/`).
3. **Uniform global options & `OutputManager`:** `--json`,
   `--color <auto|always|never>`, `--version`, `--help` work uniformly everywhere.
   `OutputManager` owns stream separation (primary data → stdout,
   diagnostics/warnings/progress → stderr), JSON error wrapping, color control, and
   terminal sanitization.
4. **Noun-verb subcommand groups for managed resources:** `tbd config show|get|set`,
   `tbd docs list|show`, `tbd dep`, `tbd label`, `tbd attic` keep the top-level help
   compact while making every resource CRUD lifecycle obvious and self-documenting.
5. **Explicit `help [command]` and `docs` commands:** No `--help-topic index` flag
   hacks; running `tbd` with no arguments prints root help; `tbd web [path]` defaults
   `[path]` to `.`.

### 5. Consumer and Contract Footprint

A repository-wide audit shows the exact blast radius of changing the CLI surface:

| Surface | Count / Scope | Key Files |
| --- | --- | --- |
| macOS app contract | 15 commands (12 `app_runs = true`, 3 `app_runs = false`) across 10 Swift files | `apps/macos/metab-contract.toml`, `apps/macos/Sources/ShellCore/` |
| Parity & distribution gates | 2 checker scripts | `devtools/check_parity.py`, `devtools/check_distribution.py` |
| Remote SSH & detached serve | 2 internal callers of `metab` | `src/metabrowser/cli/remote.py`, `src/metabrowser/cli/present.py` |
| Browser UI CLI hint | 1 inline command string | `src/metabrowser/static/app.js` (line 2166) |
| Agent skill | 1 skill file | `skills/metabrowser/SKILL.md` |
| Human-authored docs & manuals | ~111 docs referencing flags (19 bundled manuals) | `docs/reference-cli.md`, `docs/agent-*.md`, `docs/guide-*.md`, `docs/project/architecture/arch-cli.md` |
| Automated tests & goldens | ~618 test files (`tests/test_*.py`), 255 golden transcripts | `tests/test_cli*.py`, `tests/golden/cli-*.tryscript.md`, `tests/golden/*.txt` |

Because `AGENTS.md` states that the server, shell, built-in plugins, and macOS app
develop together—and forbids speculative compatibility layers—the CLI redesign should
ship as a clean break in the next minor release, updating
`apps/macos/metab-contract.toml` and `MetabrowserMinimumMetab` in lockstep.

* * *

## Design

### Core Composable Concepts

Everything Metabrowser’s CLI does is an expression of **four small, orthogonal
concepts**. Once these concepts are explicit, every command and option falls into place
without special cases:

#### Concept 1: The Target (`TARGET`)

A **Target** is anything Metabrowser knows how to open or inspect:

- a local directory (explicit `<target>` such as `.` on target commands; `-C`/`--root`
  defaults to `.` on primary-arg inspection commands),
- a local file,
- a local checkout at a Git revision (`--ref <branch|tag|commit>`),
- a Git or GitHub URL (`https://…`, `file://…`, `github.com/owner/repo`, optionally
  borrowing objects with `--checkout <path>`), or
- Metabrowser’s own event log (`--event-log`, or via `metab logs`).

One target-resolution layer and one trust-profile option group (`--untrusted`,
`--no-active-content`, `--allow-edits`) serve every command that opens a target.

#### Concept 2: Four Command Families

Every user and agent need belongs to exactly one of four families:

1. **View & Serve (interactive, for humans and desktop shells):**
   - `open <target>` — hand off to the macOS app or open in a browser (replaces
     `--present`)
   - `serve <target>` — run a foreground loopback HTTP server (replaces bare
     `metab ROOT`)
   - `remote <host> <path>` — serve a remote directory over SSH/GCP tunnel (replaces
     `--remote`)
   - `fetch <url>` — clone or refresh a Git/GitHub source into the cache without serving
     (replaces `--no-serve`)
2. **Inspect Data (headless, for agents, scripts, and UI/CLI parity):**
   - `show <selection>` — report route, object identity, kind, views, and model summary
   - `api <route>` — issue one `/api/*` route in-process through the real ASGI stack
   - `walk <target>` — walk the filesystem inventory (text, JSON, YAML, streaming JSONL)
   - `diff <spec>` — compute a File Diff Format change set, patch hunks, or apply check
3. **Manage State & Extensions (noun-verb resource groups):**
   - `config` (`show | get | set | reset`) — manage all `config.yml` preferences
   - `cache` (`list | clean`) — inspect and clean cached repositories
   - `recent` (`list | add | forget | clear`) — manage recent targets shared with the
     app
   - `plugins` (`list | show`) — inspect discovered plugins and manifests
   - `logs` (`list | path | open | serve`) — inspect or open Metabrowser’s own event log
4. **Diagnose & Documentation:**
   - `doctor` — diagnose runtime, Git, GitHub CLI, paths, app handoff, and plugins
   - `check <target>` — run the in-process navigation API smoke check (replaces
     `--check-api`)
   - `docs [topic]` — list or read bundled manuals (replaces `--help-topic`)
   - `help [command...]` — display help for `metab` or any subcommand

#### Concept 3: One Global Output & Diagnostics Contract

- **Global options** are accepted both before and after subcommands (attached to the
  root group and every leaf command via shared option factories merged into
  `CommandContext`):
  - `--json` — machine-readable JSON on stdout (supported uniformly by every structured
    command). Commands that intentionally return structured JSON payloads to **stdout**
    on non-zero exit (`open --dry-run --json` on exit `3–5`, `plugins list --json` on
    exit `1`, `doctor --json` on exit `1`, and `api --json` on HTTP 4xx/5xx) write no
    second JSON object to stderr, preserving `apps/macos/metab-contract.toml`’s
    `json-framing` contract (at most one `{ ... }` object across the combined pipe).
    Operational `CLIError` failures print plain `Error: <message>` on stderr (preserving
    `GitHubFailure.swift`’s `^Error: .+ \([a-z_]+\)` parser), while
    `plugins show <name> --json` preserves its documented
    `{"error": ..., "discovery_errors": [...]}` error object when a plugin is missing.
  - `--color <auto|always|never>` — default `auto`; precedence: `--color` > `NO_COLOR` >
    `FORCE_COLOR` > destination-stream `isatty()`. Never emits ANSI in `--json` mode or
    redirected streams.
  - `--cache-dir <path>` and `--config-dir <path>` — storage overrides.
    Both root-level and subcommand-level `--config-dir` are refused by `open` and
    `logs open` (to preserve the `present_browser: false` sandbox boundary), and
    `docs`/`help` refuse `--cache-dir` and `--config-dir` as `--help-topic` does today.
  - `--log-level <level>` — `debug | info | warning | error | critical`.
  - `--version` (root option), `--help` (`-h`).
- **`--format` is narrow and never fights `--json`:** Only commands that genuinely
  produce non-JSON structured formats expose `--format` (`walk`: `text|json|yaml`;
  `api`: `json|yaml`). On `api`, `--format` defaults to `None` (no Click `"text"`
  sentinel): bare `metab api <route>` prints the readable `api: <route>` /
  `status: <code>` transcript followed by formatted JSON (preserving parity goldens);
  `--json` or `--format json` emits the bare JSON body alone on stdout; `--format yaml`
  emits bare YAML; passing `--json` together with `--format yaml` is a usage error.
- **Consistent exit codes** (aligned with `error-handling-rules` and
  `python-cli-patterns`):
  - `0` — success
  - `1` — operational failure / refusal (including `diff` runtime failures, fixing its
    current misuse of exit `2`, and non-2xx `api` responses)
  - `2` — CLI usage / argument validation error (Click)
  - `3` / `4` / `5` — `open` target refused / no destination / LaunchServices blocked
    (preserved for agents and the macOS app)
  - `129` / `130` / `143` — SIGHUP / SIGINT / SIGTERM

#### Concept 4: One Configuration Surface (`metab config`)

Unify all three `config.yml` settings into `src/metabrowser/user_settings.py`’s
declarative registry so `metab config` manages them identically:

| Key | Type | Default | Scope |
| --- | --- | --- | --- |
| `inventory_max_files` | `int` (`1..2^53-1`) | `INVENTORY_MAX_FILES` | Inventories, Git revision trees, walks |
| `open_in` | `enum` (`auto\|app\|browser`) | `auto` | `metab open` destination |
| `present_browser` | `bool` (`true\|false`) | `true` | Whether `metab open` may start a browser server |

Reading `open_in` and `present_browser` on `metab open --dry-run` keeps its lightweight
YAML reader (`open_in.py`) so fast startup is preserved; `metab config show` and
`metab config get` also read through `config_file.configured_value` (staying inside the
lazy-import budget, without importing `softschema` or `metabrowser.cache`). Writing
through `metab config set` and `reset` widens `cache/layout.py:serialize_config_setting`
to accept `int | str | bool | None` and uses the existing locked atomic writer in
`user_settings.py`. `metab config get <key>` prints the bare scalar value (`auto`,
`true`, `50000`) in text mode for shell scripting, and `metab config show` reports
strictly `config.yml` vs.
`default` (not transient env overrides).
In `--json` mode, each setting entry includes `"type": "integer" | "choice" | "boolean"`
plus type-specific bounds (`minimum`/`maximum` for integers, `choices` for choices).

* * *

### Proposed `metab --help` Layout

Modeled directly on `tbd --help`—unboxed, scannable in one screen, semantic colors only
on a TTY, width capped at 88 columns:

```text
Usage: metab [options] <command> [args]

Browse local files, Git history, and GitHub pull requests from your browser or terminal.

Global Options:
  --json                       Output structured JSON to stdout
  --color <when>               Colorize output: auto, always, never (default: auto)
  --cache-dir <path>           Override repository cache directory
  --config-dir <path>          Override configuration directory
  --log-level <level>          Log verbosity: debug, info, warning, error, critical
  --version                    Show version and exit
  -h, --help                   Display help for command

Viewing & Serving:
  open [options] <target>      Open a folder, file, or GitHub URL in the app or browser
  serve [options] <target>     Serve a target on a local HTTP server until stopped
  remote [options] <host> <path>
                               Serve a remote directory through an SSH or GCP tunnel
  fetch [options] <url>        Clone or refresh a Git/GitHub source into the cache

Inspecting Data:
  show [options] <selection>   Show route, kind, views, and model for one selection
  api [options] <route>        Issue one /api/ route in-process without a listening port
  walk [options] <target>      Walk a local directory inventory (text, JSON, YAML)
  diff [options] <spec>        Compute a change set, patch hunks, or apply check

State & Extensions:
  config                       Manage global settings (show, get, set, reset)
  cache                        Manage the repository cache (list, clean)
  recent                       Manage recent targets (list, add, forget, clear)
  plugins                      Inspect discovered plugins (list, show)
  logs                         Inspect or open Metabrowser's own event log

Diagnostics & Docs:
  doctor [options]             Diagnose runtime, Git, gh, storage, app handoff, plugins
  check [options] <target>     Run the in-process navigation API smoke check
  docs [topic]                 List or read bundled manuals
  help [command...]            Display help for any command

Quick Start:
  metab open .                                 Open the current folder
  metab serve . --no-open                      Serve locally without opening a browser
  metab open https://github.com/owner/repo/pull/123
  metab show README.md                         Inspect how Metabrowser renders a file
  metab api /api/routes --json                 List all server API routes
  metab doctor                                 Check your installation and tools

Run `metab help <command>` for command options, or `metab docs` for full manuals.
Guide: https://github.com/jlevy/metabrowser/blob/main/docs/reference-cli.md
```

Compare this **~50-line** root help against today’s **358-line** boxed sprawl: every
capability is immediately visible, logically grouped, and self-explanatory.

* * *

### Complete Old → New Command Mapping

| Current flat CLI | Proposed subcommand CLI | Key improvements |
| --- | --- | --- |
| `metab` (no args) | `metab` (no args) | Prints concise grouped help (~50 lines vs 358) |
| `metab ROOT` | `metab serve <target>` | Explicit verb and explicit target (e.g. `metab serve .`); no folder-name collision |
| `metab ROOT --present` | `metab open <target>` | Intuitive verb; natural `metab open` sandbox allow-rule prefix; `--json` works |
| `metab ROOT --present --dry-run --format json` | `metab open <target> --dry-run --json` | Unified `--json` |
| `metab --remote HOST --path DIR --base-port N` | `metab remote <host> <path> --port N` (also accepts `<host>:<path>`) | Positional host & path; unified `--port` name; `--path` overload removed |
| `metab URL --no-serve` | `metab fetch <url>` | Replaces negative flag with clear top-level positive verb; supports `--json` |
| `metab ROOT --show PATH` | `metab show <selection>` (`-C`/`--root` default `.`) | Drops boilerplate `.`; `metab show <github-url>` needs no redundant path |
| `metab ROOT --api ROUTE` | `metab api <route>` (`-C`/`--root` default `.`) | Drops boilerplate `.`; `--json` emits bare JSON; no unset-default magic |
| `metab ROOT --walk` | `metab walk <target>` | Explicit target (e.g. `metab walk .`); `--json` shorthand for `--format json`; rejects ignored option combos |
| `metab ROOT --diff SPEC --diff-patch P --diff-check` | `metab diff <spec> --patch P --check` (`-C`/`--root` default `.`) | Drops `--diff-*` prefixes and boilerplate `.`; fixes exit code 2→1 on runtime error |
| `metab ROOT --check-api` | `metab check <target>` | Explicit target (e.g. `metab check .`); sits cleanly under Diagnostics |
| `metab --settings` | `metab config show` | Unifies `inventory_max_files`, `open_in`, `present_browser`; bare `metab config` prints concise subcommand help |
| `metab --settings --set K V` | `metab config set <key> <value>` | Matches `tbd config set`; supports all `config.yml` keys |
| `metab --settings --reset K` | `metab config reset <key>` | Clean verb instead of flag-on-flag |
| *(none)* | `metab config get <key>` | Direct scriptable read of a single setting |
| `metab --cache-list --format json` | `metab cache list --json` | Clean resource group + unified `--json` |
| `metab --cache-clean ... --apply` | `metab cache clean ... --apply` | Clean resource group + unified `--json` |
| `metab --recent --json` | `metab recent list --json` | Clean resource group; bare `metab recent` prints concise subcommand help |
| `metab ROOT --recent-add` | `metab recent add <target>` | Clean resource group |
| `metab ROOT --recent-forget` | `metab recent forget <target>` | Clean resource group |
| `metab --recent-clear` | `metab recent clear` | Clean resource group |
| `metab --plugins --json` | `metab plugins list --json` | Clean resource group |
| `metab --plugin NAME --json` | `metab plugins show <name> --json` | Eliminates plural/singular flag pair |
| `metab --doctor --json` | `metab doctor --json` | Clean top-level diagnostic |
| `metab --event-log` | `metab logs open` / `metab logs serve` (plus `logs list`, `logs path`, and `--event-log` on `serve`/`open`/`api`/`show`/`walk`/`check`) | Eliminates macOS app’s ASGI-server hack via instant `metab logs list --limit 1 --json` |
| `metab --help-topic index` | `metab docs` (or `metab docs list`) | Eliminates magic `'index'` sentinel |
| `metab --help-topic TOPIC` | `metab docs <topic>` | Clean manual reader; `metab help [cmd...]` handles command help |

* * *

### Detailed Per-Command Contracts and Subtle Design Points

#### 1. Pure Subcommands vs. Bare `metab .`

Moving to **pure subcommands** (no implicit positional `ROOT` on the root command)
solves four structural problems at once:

- Zero ambiguity with directories or files named `open`, `serve`, `show`, `api`, `walk`,
  `diff`, `config`, `cache`, `recent`, `plugins`, `logs`, `doctor`, `check`, `docs`,
  `help`.
- Typos (`metab serv`) get command suggestions instead of confusing
  `"serv is not a directory"` errors.
- Native Click/Typer subcommand routing completely deletes `_resolve_mode()`,
  `_MODE_OPTIONS`, `_MODE_LABELS`, `_OPTION_LABELS`, `_MODE_FORMATS`, and
  `_explicit_params()`.
- `metab open` is an unambiguous two-token prefix for agent sandbox rules without any
  flag-ordering caveat.

Target-oriented commands (`open`, `serve`, `walk`, `check`) require an explicit
`<target>` (such as `metab open .` or `metab serve .`, unless `--event-log` names the
target), so invoking `metab serve` without an argument prints its usage line, error, and
`Try 'metab serve --help' for help.` rather than silently serving the current directory.
More generally, every usage error—unknown command, unknown option, or missing/extra
argument—prints the exact failing command’s usage line, concise error, and pointer to
that command’s `--help` (and bare resource groups like `metab config` or `metab cache`
print their concise subcommand help).
No legacy flat flags are preserved or special-cased.

#### 2. Argument Order for `show`, `api`, and `diff`: Primary Argument First + `--root` / `-C`

Every developer knows `git diff main..feature` and `git -C ./repo diff main..feature`.
Putting the command’s primary argument first—with `--root <target>` (`-C <target>`)
defaulting to `.`—eliminates the noisy leading `.` from the 90% local case while
remaining completely explicit for external roots and GitHub URLs:

```shell
# Local CWD (default --root .)
metab show README.md
metab show /commit/HEAD/README.md
metab api /api/routes --json
metab api '/api/tree?depth=2' --json
metab diff main..feature
metab diff main..feature --patch src/main.py
metab diff main..feature --check

# Another folder or GitHub URL
metab show README.md -C ./notes
metab show README.md -C ./repo --ref v2.0
metab show https://github.com/owner/repo/pull/123      # URL carries both root & selection!
metab show /pull/123/files -C https://github.com/owner/repo/pull/123
metab api '/api/plugin/github/pull?number=123' -C https://github.com/owner/repo/pull/123 --json
metab diff main..feature -C ./repo --json
```

For `metab show <selection>`:
- If `--root`/`-C` is omitted and `selection` is a Git/GitHub URL (including bare-host
  URLs such as `github.com/owner/repo/pull/123` promoted via `root_in_full`, or
  `file://` clone URLs), `show` uses that URL as the root and inspects the selection the
  URL names (defaulting to `/view/` for a bare repo URL, `/pull/<n>` for a PR URL,
  `/view/<path>` for a blob URL, `/commit/<sha>` for a commit URL).
- Passing a Git/GitHub URL as `<selection>` together with an explicit `-C`/`--root` is a
  usage error (exit `2`) rather than silently ignoring one.
- Pass `.` (`metab show .` or `metab show . -C ./notes`) to inspect the root folder
  selection (`/view/`).

For `metab remote <host> [path]` and `metab fetch <url>`:
- `remote` accepts either `metab remote <host> <path>` or `metab remote <host>:<path>`
  (with bracket-aware splitting for IPv6 literals such as `[::1]:/srv/data`). Missing
  `<path>` when `<host>` has no `:` separator, or passing both `<host>:<path>` and a
  second `PATH` argument, is a usage error (exit `2`). Because `remote.py` invokes
  `metab serve <path>` on the remote host, both local and remote hosts must run the
  redesigned CLI minor release.
- `fetch <url> --json` emits one JSON object on stdout (`acquired`, `slug`, `store`,
  `revision`, `borrows`, and optional `selection` with `kind`, `pin`, `path`,
  `pull_request`), while clone progress and cache-hit lines remain on stderr so stdout
  stays parseable JSON.

#### 3. Eliminating Option-Ignoring Bugs by Construction (`mb-j6zd`, `mb-iktn`, `mb-4brq`)

With dedicated subcommands, each command declares **only** its own options and binds
defaults directly to their owning constants (`DEFAULT_BROWSER_PORT`,
`INDEX_READY_TIMEOUT_S`, etc.):

- `walk`: rejects `--detail` when `--format` is not `text`, rejects `--stream` when
  `--format` is `text`, rejects `--path` or filters with `--stream` (existing
  validation, now kept cleanly inside `commands/walk.py`).
- `remote`: rejects `--zone`/`--project` when `--gcp` is not set (fixing `mb-j6zd`).
- `diff`: exposes `--patch <path>`, `--check`, `--json` (no `--format yaml`, fixing
  `mb-iktn`; runtime failures raise `CLIError` → exit `1`, usage errors → exit `2`).
- `serve` / `open` / `api` / `show` / `check`: share typed option helper factories in
  `cli/core/options.py` for target (`--ref`, `--checkout`, `--event-log`), trust
  (`--untrusted`, `--no-active-content`, `--allow-edits`), and plugins
  (`--plugins-dir`).

#### 4. Event Log as a First-Class Resource (`metab logs`)

Adding `metab logs`:
- `metab logs path` — resolves `event_log.log_directory()` without requiring the
  directory to exist yet and prints the directory path (or
  `{"directory": ..., "exists": <bool>}` with `--json`). Exits `0` even on a fresh
  install (failing only if `log_directory()` raises `ValueError` for invalid state-dir
  config). Zero server startup.
- `metab logs list [--limit N]` — resolves `event_log.log_directory()` without requiring
  `events/` to exist yet (`--limit` requires an integer `>= 1`, newest-first
  truncation). When `events/` does not exist yet, exits `0` with
  `{"directory": "<path>", "state": "absent", "exists": false, "files": []}` (matching
  `/api/event-log?limit=1` so `EventLogLocation.swift` maps a fresh install to `.empty`
  rather than regressing to `.unavailable`). Zero server startup—replacing the app’s
  workaround of booting an ASGI server on its Application Support folder.
- `metab logs open` — opens the event log directory / newest segment via `open`
  semantics (requires an existing event-log directory; refuses `--config-dir`).
- `metab logs serve` — serves the event log directory at its newest segment (requires an
  existing event-log directory).
- Keeping `--event-log` on `open`, `serve`, `api`, `show`, `walk`, and `check` preserves
  compact debugging commands like `metab api /api/plugin/event-log/errors --event-log`.

#### 5. Future Extensibility Check

The proposed tree accommodates planned roadmap work without adding root-level clutter:

- **Host Mode (`mb-ycjx`, `mb-77x9`, `mb-1zyp`):** `metab api <route> --live`,
  `metab open` reusing a running server, and a future `metab servers` group (`list`,
  `stop`) slot in cleanly.
- **Object Model Phase 4 (`mb-i2xz`):** ViewState / present intents become options on
  `metab open` (e.g., `--view`, `--tab`).
- **Native App Lifecycle (`mb-92d9`):** `metab app` (`install`, `status`, `uninstall`)
  slots directly into **State & Extensions**.
- **Enclosing-Repo Resolution (`mb-2wfk`):** `--exact-root` attaches cleanly to `open`
  and `serve` (and `recent add`) via the shared open-target resolver.
- **Shell Completions:** Standard Click/Typer subcommands unlock accurate
  `metab completion <bash|zsh|fish>` generation later for free.

* * *

### Internal Code Architecture

Mirroring `python-cli-patterns` and `tbd/packages/tbd/src/cli/`, split the 1,546-line
`cli/main.py` monolith into focused modules with **lazy handler imports**:

```text
src/metabrowser/cli/
├── entrypoint.py          # Thin Ctrl-C-safe console entry point (unchanged role)
├── app.py                 # Root Click/Typer group, global options, PipeTrackingStream, command registration
├── core/                  # Shared CLI core (named `core/`, not `lib/`, because root `.gitignore` ignores `lib/`)
│   ├── context.py         # Typed CommandContext (json, color, cache/config dirs, log_level)
│   ├── help.py            # Custom grouped, unboxed, 88-col colored help formatter (tbd style)
│   ├── options.py         # Reusable option decorators (target, trust, plugins, storage)
│   ├── output.py          # OutputManager (stdout/stderr split, color, bidi/C1 sanitization)
│   └── target.py          # Unified Target classification (_classified_root, _root_in_full)
├── commands/              # Thin command definitions; each lazily imports its runtime module
│   ├── open_cmd.py        # `metab open` -> lazy imports cli/present.py
│   ├── serve_cmd.py       # `metab serve` -> lazy imports cli/serve.py, cli/git_pin_cli.py
│   ├── remote_cmd.py      # `metab remote` -> lazy imports cli/remote.py
│   ├── fetch_cmd.py       # `metab fetch` -> lazy imports cli/acquire_cli.py
│   ├── show_cmd.py        # `metab show` -> lazy imports cli/show_cli.py
│   ├── api_cmd.py         # `metab api` -> lazy imports cli/api_cli.py, cli/acquire_cli.py
│   ├── walk_cmd.py        # `metab walk` -> lazy imports cli/walk_cli.py
│   ├── diff_cmd.py        # `metab diff` -> lazy imports cli/diff_cli.py
│   ├── config_cmd.py      # `metab config show|get|set|reset` -> lazy imports cli/settings_cli.py
│   ├── cache_cmd.py       # `metab cache list|clean` -> lazy imports cli/cache_cli.py
│   ├── recent_cmd.py      # `metab recent list|add|forget|clear` -> lazy imports cli/recent_cli.py
│   ├── plugins_cmd.py     # `metab plugins list|show` -> lazy imports cli/plugins.py
│   ├── logs_cmd.py        # `metab logs list|path|open|serve` -> lazy imports cli/event_log_cli.py
│   ├── doctor_cmd.py      # `metab doctor` -> lazy imports cli/plugins.py, cli/doctor.py
│   ├── check_cmd.py       # `metab check` -> lazy imports cli/check_api.py
│   ├── docs_cmd.py        # `metab docs [topic]` -> lazy imports cli/help_topics.py
│   └── help_cmd.py        # `metab help [command...]` -> invokes Click context help
└── ...                    # Existing domain CLI implementation modules (present.py, serve.py, etc.)
```

**Key architectural wins:**

1. **Zero eager heavy imports:** `metab --version`, `metab --help`,
   `metab open --dry-run`, `metab recent list`, `metab config show`, `metab logs list`,
   and `metab docs` never import `uvicorn`, `starlette`, `server.py`, `plugin_loader`,
   or `git`.
2. **No Rich box clutter, zero new dependencies:** Subclassing Click’s `Group` /
   `Command` formatter in `cli/core/help.py` gives exact `tbd`-style grouped, unboxed
   help with ANSI colors gated by `should_colorize(color_opt)`—without relying on
   Typer’s heavy Rich boxes and without adding any package to `pyproject.toml`.
3. **One `OutputManager` & broken-pipe boundary:** `cli/app.py` retains `cli/main.py`’s
   `PipeTrackingStream` and `silence_broken_pipe` wrapping around `sys.stdout` /
   `sys.stderr` so downstream pipe closes (`| head`) never turn exit `0` into Python’s
   flush error `120`. `OutputManager` fixes `mb-1cpe` (terminal sanitization for control
   and bidi chars), enforces stdout-data / stderr-diagnostics separation, honors
   `--color` / `NO_COLOR` / `FORCE_COLOR`, and preserves `apps/macos`’s `json-framing`
   and `error-state` contracts.

### macOS App Contract Updates (`apps/macos/metab-contract.toml`)

All 15 `[[command]]` entries (12 `app_runs = true`, 3 `app_runs = false`) across 10
Swift files in `apps/macos/metab-contract.toml` update cleanly in the same PR/release,
alongside `devtools/check_app_contract.py` (`probe_commands` / `accepts` probing
subcommands via `--help` rather than appending root-only `--version`, plus
`_probe_problems` validating `MetabRequirement.requiredFlags` + `--version`) and
`apps/macos/Sources/ShellCore/Setup/MetabVersion.swift` (`MetabRequirement`):

| Contract ID | Old `argv` | New `argv` |
| --- | --- | --- |
| `version-probe` | `["--exit-on-eof", "--present", "--recent", "--version"]` | `["--color", "never", "--version"]` (distinguishes post-redesign builds from pre-redesign `.devN` builds of the same minor version in one subprocess: pre-redesign `metab` exits `2` naming `--color`, while post-redesign `metab` prints its version and exits `0`; matches `_probe_problems` via `MetabRequirement.requiredFlags`) |
| `version` | `["--version"]` | `["--version"]` |
| `unknown-option` (`app_runs = false`) | `["--no-such-option-for-the-app-contract", "--version"]` | `["serve", "--no-such-option-for-the-app-contract"]` (exits `2`, naming the option) |
| `serve` | `["{root}", "--no-open", "--exit-on-eof", "--host", "127.0.0.1", "--port", "{port}"]` | `["serve", "{root}", "--no-open", "--exit-on-eof", "--host", "127.0.0.1", "--port", "{port}"]` |
| `serve-path` (`app_runs = false`) | `["{root}", ..., "--path", "{path}"]` | `["serve", "{root}", ..., "--path", "{path}"]` |
| `present-dry-run` | `["{link}", "--present", "--dry-run", "--format", "json"]` | `["open", "{link}", "--dry-run", "--json"]` |
| `recent-list` | `["--recent", "--json"]` | `["recent", "list", "--json"]` |
| `recent-add` | `["{target}", "--recent-add"]` | `["recent", "add", "{target}"]` |
| `recent-forget` | `["{root}", "--recent-forget"]` | `["recent", "forget", "{root}"]` |
| `recent-clear` | `["--recent-clear"]` | `["recent", "clear"]` |
| `cache-sources` | `["{folder}", "--api", "/api/cache/sources?limit={limit}{after}", "--format", "json"]` | `["api", "/api/cache/sources?limit={limit}{after}", "--root", "{folder}", "--json"]` |
| `event-log` | `["{folder}", "--api", "/api/event-log?limit=1", "--format", "json"]` | `["logs", "list", "--limit", "1", "--json"]` (no ASGI server startup; exits `0` with `files: []` when absent!) |
| `plugins` | `["--plugins", "--json"]` | `["plugins", "list", "--json"]` |
| `doctor` | `["--doctor", "--json"]` | `["doctor", "--json"]` |
| `acquire` (`app_runs = false`, shown) | `["{url}", "--no-serve"]` | `["fetch", "{url}"]` |

* * *

## Implementation Plan

Phases 1 and 2 shipped the subcommand cutover atomically in PRs #1169 and #1170 (stack
`#1171`). Phase 3 extends the CLI backward-compatibly with systematic output formats
(`text`, `json`, `yaml`) and clean, colorized terminal tables.

### Phase 1: Core Subcommand CLI, Unified Output/Config, and Lazy Architecture

- [x] Build `src/metabrowser/cli/core/` (`context.py`, `output.py`, `help.py`,
  `options.py`, `target.py`) with `tbd`-style grouped unboxed help, `--color` /
  `NO_COLOR` / `FORCE_COLOR` policy, terminal sanitization, and `PipeTrackingStream`
  broken-pipe handling.
- [x] Extend `src/metabrowser/user_settings.py` so `open_in` and `present_browser` join
  `inventory_max_files` in the declarative settings registry (keeping `open_in.py`’s
  fast read path for `metab open --dry-run`).
- [x] Implement `src/metabrowser/cli/app.py` and `src/metabrowser/cli/commands/*.py`
  with lazy handler imports for all 17 top-level commands/groups (`open`, `serve`,
  `remote`, `fetch`, `show`, `api`, `walk`, `diff`, `config`, `cache`, `recent`,
  `plugins`, `logs`, `doctor`, `check`, `docs`, `help`).
- [x] Fix `cli/diff_cli.py` error prefix/exit code (`CLIError` → exit `1`) and
  `cli/remote.py` (`metab serve ...`, `--port`, `<host>:<path>` support, reject
  `--zone`/`--project` without `--gcp`), and update `cli/present.py` detached serve
  invocation (`metab serve ...`).
- [x] Update `cli/entrypoint.py` to route through `cli/app.py` and delete the legacy
  `_metab()` monolith and its `_MODE_OPTIONS` / `_MODE_LABELS` / `_OPTION_LABELS`
  tables.
- [x] Add focused CLI unit tests covering every subcommand, global option (`--json`,
  `--color`, `NO_COLOR`), lazy-import budget (proving `version`, `open --dry-run`,
  `logs list`, `recent list`, `config show` do not import `uvicorn`/`server`), broken
  pipes, and error exit codes.

### Phase 2: Lockstep Contract, Parity, Goldens, Skill, and Documentation Migration

- [x] Update `apps/macos/metab-contract.toml`, the 10 Swift callers in
  `apps/macos/Sources/ShellCore/` (including `Setup/MetabVersion.swift`),
  `apps/macos/Tests/ShellCoreTests/`, `apps/macos/Resources/Info.plist`
  (`MetabrowserMinimumMetab`), `devtools/check_app_contract.py` (`probe_commands`,
  `accepts`, and `_probe_problems`), and `tests/golden/app-contract.txt` in lockstep.
- [x] Update `devtools/check_parity.py`, `devtools/check_distribution.py`, and
  `src/metabrowser/static/app.js` (the inventory-cap hint).
- [x] Update `tests/test_cli*.py` and regenerate/verify all CLI golden transcripts under
  `tests/golden/`.
- [x] Update `skills/metabrowser/SKILL.md`, `docs/reference-cli.md`,
  `docs/project/architecture/arch-cli.md`, `docs/agent-*.md`, `docs/guide-*.md`,
  `README.md`, and add changelog fragments in `changelog.d/` and
  `apps/macos/changelog.d/`.
- [x] Close superseded CLI-cruft beads (`mb-1t99`, `mb-j6zd`, `mb-iktn`, `mb-4brq`,
  `mb-6n8j`) and run the full `make verify` + macOS Swift test gates.

### Phase 3: Systematic Output Formats (`text` | `json` | `yaml`) & Colorized Terminal Tables

Tracked under epic `mb-anv9` (`mb-60er`, `mb-9e92`, `mb-nz2a`, `mb-392e`). Fully
backward-compatible with Phase 1–2 (`--json` payloads, exit codes, non-TTY ASCII output,
and `apps/macos/metab-contract.toml` remain unchanged).

- [x] **Core format model and table renderer (`mb-60er`):** Add global
  `--format <text|json|yaml>` (default `text`), `--json` shorthand, and `--yaml`
  shorthand in `cli/core/context.py` and `cli/core/options.py`; reject conflicting flag
  combinations (`--json --yaml`, `--json --format yaml`, etc.)
  with exit `2`; suppress ANSI color for both `json` and `yaml`; add lazy-imported YAML
  serialization and a shared ANSI-aware, zero-trailing-whitespace table renderer
  (`render_table` / `OutputManager.table`) in `cli/core/output.py`.
- [x] **Uniform command wiring (`mb-9e92`):** Wire `text` / `json` / `yaml` through all
  13 structured commands (`plugins list|show`, `config show|get|set|reset`,
  `cache list|clean`, `recent list`, `logs list|path|open`, `show`, `api`, `walk`,
  `diff`, `doctor`, `open`, `fetch`, `docs`); drop duplicate local `--format` options on
  `api` and `walk`; enforce exit `2` rejection of `--format`, `--json`, and `--yaml` on
  all 8 text-only commands (`serve`, `remote`, `check`, `help`,
  `recent add|forget|clear`, `logs serve`).
- [x] **Compact `plugins list` and colorized terminal polish (`mb-nz2a`):** Redesign
  `metab plugins list` to display a right-aligned `HOOKS` count instead of a wide
  comma-separated hook list (fitting ≤ 88 columns with zero trailing spaces), add
  `-v`/`--verbose` for wrapped hook route names, and apply semantic `Palette` styling
  (TTY / `--color always` only) across `plugins list|show`, `config show`, `cache list`,
  `logs list`, `recent list`, `docs`, and `doctor`.
- [x] **Docs, changelog, tests, and goldens (`mb-392e`):** Update
  `docs/reference-cli.md`, `docs/project/architecture/arch-cli.md`, changelog fragment,
  parametrized CLI tests (including lazy-import verification for PyYAML), and affected
  tryscript goldens; pass `make verify`, PR review, merge, and local reinstall.

* * *

## Testing Strategy

- **Help & formatting contract tests:** Pin `metab --help` structure, section grouping,
  width cap (≤88 cols), ANSI absence when piped or under `NO_COLOR` / `--color never`,
  ANSI presence under `--color always` (never in `--json` mode), bare resource groups
  printing concise subcommand help, and incorrect usage (unknown command/option,
  missing/extra argument) exiting `2` with the failing command’s usage line and `--help`
  pointer.
- **Startup & lazy-import guard tests:** Extend
  `test_present_dry_run_loads_little_beyond_version` to assert that `metab --version`,
  `metab --help`, `metab open . --dry-run`, `metab recent list`, `metab config show`,
  `metab logs list`, and `metab docs` do not import `uvicorn`, `starlette`, or
  `metabrowser.server`.
- **Uniform `--json` & error contract tests:** Verify every structured command accepts
  `--json`, emits pure parseable JSON to stdout, writes diagnostics to stderr, and
  returns documented exit codes (`0`, `1`, `2`, `3–5`).
- **Config unification tests:** Verify `metab config show|get|set|reset` round-trips
  `inventory_max_files`, `open_in`, and `present_browser` atomically without creating
  `config.yml` on defaults/resets or clobbering user comments.
- **Golden & parity suite:** Regenerate and review `tests/golden/cli-*.tryscript.md` and
  `tests/golden/app-contract.txt`; run `devtools/check_parity.py`,
  `devtools/check_app_contract.py`, `devtools/check_distribution.py`, Swift
  `AppContractTests`, and full `make verify`.

* * *

## Rollout Plan

1. Create implementation beads linked to this spec
   (`--spec plan-2026-12-23-metab-cli-redesign.md`).
2. Land Phase 1 + Phase 2 onto `main` targeting the next minor release (per
   [Choosing a Version](../../../dev-publishing.md#choosing-a-version), since the macOS
   app contract changes).
3. Publish the CLI minor release first, then qualify and release the matching macOS app
   build whose `MetabrowserMinimumMetab` requires that CLI minor version.
4. Refresh the agent skill from the release tag so zero-install `uvx` and local `metab`
   users receive the matching documentation and commands.

* * *

## Settled Decisions

Owner decisions recorded 2026-12-23 (no open questions remain):

1. **Pure subcommands with explicit `<target>`:** `metab open .`, `metab serve .`,
   `metab walk .`, and `metab check .` require an explicit target (unless `--event-log`
   names it); bare `metab .` is dropped.
2. **Primary argument first on inspection commands:** `metab show <selection>`,
   `metab api <route>`, and `metab diff <spec>` take their primary argument first, with
   `-C` / `--root` defaulting to `.`, matching standard CLIs such as `git`.
3. **Top-level `metab fetch <url>`:** Replaces `--no-serve` as a concise top-level verb
   rather than nesting under `metab cache fetch`.
4. **`metab walk <target>`:** Keeps `walk` (rather than renaming to `tree`).
5. **Bare resource groups print concise help:** `metab config`, `metab cache`,
   `metab recent`, `metab plugins`, and `metab logs` print concise subcommand help
   pointing to their verbs (matching `tbd`); `metab docs` with no topic lists manuals.
6. **Zero preservation of old flat flags, with accurate usage-error help:** Clean break
   with no legacy flag aliases or migration-hint maps.
   Incorrect usage (unknown option, unknown command, missing/extra argument) exits `2`
   and prints the exact command’s usage line, concise error, and pointer to its `--help`
   (and bare command groups print their concise help).

* * *

## References

- [CLI Architecture](../../architecture/arch-cli.md)
- [Using the Metabrowser Command Line](../../../reference-cli.md)
- [Metabrowser Concepts](../../../metabrowser-concepts.md)
- [Open Modes](../../architecture/arch-open-modes.md)
- [App Contract Architecture](../../architecture/arch-app-contract.md)
- [Working With Agents](../../../guide-working-with-agents.md)
- [Global CLI Settings Plan](plan-2026-11-30-global-cli-settings.md)
- [Open-Anything Plan](../active/plan-2026-11-17-open-anything-from-cli-and-app.md)
- Related open beads: `mb-1t99`, `mb-j6zd`, `mb-iktn`, `mb-4brq`, `mb-1cpe`, `mb-tcub`,
  `mb-6n8j`, `mb-ycjx`, `mb-i2xz`, `mb-92d9`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
