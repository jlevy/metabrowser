# Metabrowser Concepts

Open a project folder and select its README. You can read the rendered Markdown, switch
to Source to inspect a link, or look up the file at an earlier commit.
The **source** determines which bytes you read.
The **address** identifies what you selected in that source.
A **view** determines how Metabrowser presents the selection.

## Targets, Roots, and Sources

A **target** is what you ask to open, such as a folder, a file, or a GitHub pull-request
URL. The **root** is what one server serves and what the page belongs to.
Running `metab serve ./repo/docs/README.md` serves the file’s parent folder and selects
the file. Use `metab serve ./repo --path docs/README.md` to select that file while
serving the whole repository.

| What you are browsing | Where the content comes from | What can change |
| --- | --- | --- |
| A local folder or a repository’s working tree | Files on disk, including local edits and untracked files | File content and folder contents can update while the page is open |
| A checkout pinned to a revision | The tree of one Git commit | The files stay at that commit until you change the selected revision or return to the working tree |
| A repository opened by GitHub URL | A **mirror**, a bare Git repository in Metabrowser’s cache | Fetches can update available branches and pull-request heads. A selected commit still has fixed content |

Use a commit ID to repeat an inspection after a branch or tag moves.
A mirror has no working tree of its own, and because its Git objects and pull-request
catalog live in Metabrowser’s local cache, saved files, history, diffs, and reviews stay
readable even when you go offline.
Metabrowser can also inspect a pinned commit from an existing checkout without switching
branches or clearing local edits.
See [Browsing Files](reference-files.md), [Browsing History](reference-git-history.md),
[Stay Fast Online and Graceful Offline](metabrowser-system-design.md#stay-fast-online-and-graceful-offline),
and [Open Modes](project/architecture/arch-open-modes.md).

## Addresses and Selections

A **selection** is the item you are inspecting.
An address names the page and the selection.
For example, `/view/README.md` selects a file, and `/commit/<rev>/README.md` selects its
change in a commit. A SQLite address can append a segment to the database path to select
a table inside it.

A file address is relative to the root, and the content depends on the selected source.
To reproduce a selection in another Metabrowser instance, give the reader the
repository, commit ID, and selection.
See the [address and route map](project/architecture/arch-views-models-routes.md).

## Artifacts, Kinds, and Views

An **artifact** is an item you inspect, such as a Markdown report, a log, or a database.
A **resource kind** classifies the selection and determines which views are available.
Kinds can also describe resources with their own addresses, such as a commit comparison
and its changed-file entries.

A **model** gives a view the data to render.
A Markdown document starts from a file envelope and its content.
A comparison uses
[File Diff Format](project/architecture/file-diff-format/file-diff-format.md) to
describe the files that changed and their per-file diffs.
A **view** renders the selection using that data.
For a JSON file, **Values** lets you read fields and records, **Tree** exposes the
nesting, and **Source** shows how the file was written.
Selecting a different view keeps the same file in the same source.

A **plugin** can recognize a kind, add a view, or supply data for an existing view.
For example, the SoftSchema plugin recognizes a folder of records and offers **Table**.
A row represents a record, and a reference can lead to another record or back to its
source file. The SQLite plugin reads a different storage format and uses the same table
grid.
A patch file, commit, and pull request can also share a diff renderer through their
common model. [Plugin Authoring](plugin-sdk-reference.md) describes the extension
contracts.

## Inventories and Live Updates

A folder’s **inventory** is the index behind the tree, search, and folder summaries.
It can return partial results while scanning.
Opening an individual file reads its content directly.

When an agent appends to a log in a live root, Metabrowser can refresh the open log and
the file’s entry in the inventory.
A session view interprets supported log records as events in an agent’s work.
See [Files and Live Updates](reference-files.md) and
[Agent Sessions and Logs](reference-plugin-agents.md).

## Snapshots, Comparisons, and Reviews

A **snapshot** answers what files a revision contains.
A **comparison** answers what changed between two sides.
A snapshot can show a complete README at a commit even when that commit made no change
to it. A comparison includes the README only if it changed between the chosen sides.

A pull-request page combines a GitHub record and conversation, a Git comparison, and
reported checks. For Changes, the two sides are the pull request’s merge base and head.
A stack adds a comparison across dependent layers.
An author can add a **guided review** to either comparison and explain the changes in a
chosen order. GitHub activity, checks, and cached data can change independently of the
content of a given commit.
See [Pull Requests and Stacks](reference-plugin-github.md) and the
[Guided Pull Requests specification](spec-guided-pull-requests.md).

## The Same Selection in the Browser and the CLI

The macOS app hosts the same pages as a regular web browser and supervises the `metab`
servers for the roots you open.
From a repository root, use the CLI to inspect the same path in a working tree, at a
revision, or in a comparison.

```shell
metab show README.md -C .
metab show README.md -C . --ref HEAD
metab show /commit/HEAD/README.md -C .
```

The first describes the working-tree file and its available views.
The second describes the file committed at `HEAD`, using the same file-selection model.
The third selects the README’s entry in the commit’s comparison, if the commit changed
it. For the model behind a view, use `metab api` to query its route directly.
See [Command Line](reference-cli.md) and [Agent Workflows](agent-workflows.md).

## What Opening a File Allows

The served root bounds which files a page can request.
A separate trust decision determines what their content may do.
For example, an HTML file in a trusted local folder can run scripts in a sandboxed
preview. Opening the folder with `metab serve . --untrusted` disables active content.
A pinned Git revision always uses the untrusted profile, even when the repository is on
your disk.

Plugins are executable extensions selected by the operator.
Browsing a folder with a plugin manifest in it leaves the installed plugin set alone.
The [content trust model](project/architecture/arch-server-and-content.md) and
[plugin discovery rules](plugin-sdk-reference.md#trust-model-and-discovery) explain how
these boundaries are enforced.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
