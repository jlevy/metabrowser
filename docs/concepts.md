# Metabrowser Concepts

Open a project folder and select its README. You can read the rendered Markdown, switch
to Source to inspect a link, or look up the file at an earlier commit.
These choices answer two different questions.
The **source** determines which bytes you read.
A **view** determines how Metabrowser presents them.

## Targets, Roots, and Sources

A **target** is what you ask to open, such as a folder, a file, or a GitHub pull-request
URL. The **root** is what one server serves.
For example, `metab ./notes/report.md` serves the file’s parent folder and selects the
report. Its sibling files are available in the same window.
The native Mac app launches and supervises `metab` servers for the roots you open.
A regular browser can display the same pages.
[Command Line](command-line.md) and [Using the macOS App](macos-app.md) describe the
controls.

A **working tree** shows files as they are on disk.
If an agent updates the report, the folder inventory and open views can follow the
change. A **pinned revision** reads the files of one Git commit.
You can inspect that commit while your own edits stay in the working tree.
Opening a repository by its GitHub address uses a **mirror**, a bare Git repository in
Metabrowser’s cache.
[Browsing Files](browsing-files.md) and [Browsing History](browsing-history.md) describe
the two workflows.

## Artifacts, Kinds, and Views

An **artifact** is an item you inspect, such as a Markdown report, a log, or a database.
Its **kind** determines which views are available.
For a JSON file, **Values** lets you read fields and records, **Tree** exposes the
nesting, and **Source** shows how the file was written.
Switching views keeps the same file.
A pinned source keeps the same revision, and a filesystem view can pick up changes as
the file is edited.

A **plugin** can recognize a kind, add a view, or supply data for an existing view.
For example, the SoftSchema plugin recognizes a folder of records on disk and offers
**Table**. A row represents a record, and a reference can lead to another record or back
to its source file. The SQLite plugin reads a different storage format and uses the same
table grid. [Plugin Authoring](plugins.md) explains how to extend the browser.

## What Opening a File Allows

The served root bounds which files a page can request.
A separate trust decision determines what their content may do.
For example, an HTML file in a trusted local folder can run scripts in a sandboxed
preview. Opening the folder with `metab . --untrusted` disables active content.
A pinned Git revision always uses the untrusted profile, even when the repository is on
your disk.

Plugins are executable extensions selected by the operator.
Browsing a folder with a plugin manifest in it does not install that plugin.
The [content trust model](project/architecture/arch-server-and-content.md) and
[plugin discovery rules](plugins.md#trust-model-and-discovery) explain how these
boundaries are enforced.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
