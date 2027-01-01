# Guided Pull Requests

A guided review is an ordered walkthrough of a pull request or stack.
Its steps pair the author’s notes with the changed files, excerpts, pull requests, or
commits the reader needs to see.
Add this block to a GitHub pull request description and replace the example pins and
path with those of the change.

````markdown
```guided-review
softschema:
  contract: metabrowser.collection:Collection/v1
  envelope: collection
  status: enforced
collection:
  comparison:
    merge_base: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    head: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  items:
    - title: Inspect the request path
      note: Does the request return the snapshot before the worker finishes?
      references:
        - {path: src/cache.py}
```
````

## Why Use Guided Reviews

Standard pull request views present changed files alphabetically or commit by commit,
leaving reviewers to reconstruct intent from scratch.
A guided review adds a structured walkthrough on top of the exact diff:

- **Narrative order over flat file lists:** Walk reviewers through key decisions,
  specifications, core changes in dependency or execution order, open questions, and
  testing instead of an alphabetical file dump or noisy intermediate commits.
- **Stack-wide comprehension:** A single `stack-review` block explains an entire
  multi-PR stack against its combined comparison (from the bottom layer’s merge base to
  the top layer’s head) while linking directly to each member pull request (`{pull}`),
  eliminating repetitive layer-by-layer narration.
- **Fast local rendering and offline reading:** Excerpts, whole-file diffs, and rendered
  documents come from Metabrowser’s local Git mirror and cached PR records, with
  adjacent steps prefetched so stepping through a review feels instant and works
  offline.
- **Large diffs past GitHub.com limits:** Comparisons read from the local Git mirror and
  hydrate on demand within measured per-step budgets (`MAX_EXCERPT_BYTES` and
  `MAX_STEP_PATCH_BYTES` in `guided_review.py`), with one-click **Open full diff** into
  Changes, so large PRs and stacks stay navigable even where GitHub.com truncates or
  hides files past its display limits.
- **Agent-authored walkthroughs verified against real diffs:** Coding agents can write
  and refresh guides automatically whenever they open or update a pull request, pairing
  concise rationale and explicit human-verification checklists directly with real diff
  hunks and rendered documents rather than unverified chat summaries.
  Commit pins (`merge_base` and `head`) detect drift immediately when commits move past
  the guide.

## Storage and Lifecycle

A guide lives directly inside the GitHub pull request description as a closed, top-level
fenced YAML block: `guided-review` for a single pull request, or `stack-review` for a
native stack (at most one of each per description).
For a stack, the guide lives on the top-most layer that carries a `stack-review` block
(usually the top layer).

Storing the guide in the PR description keeps review commentary separate from Git
history:

- Editing or refreshing a guide requires no extra commit, leaves branches untouched, and
  triggers no CI run.
- On GitHub.com, the block stays readable in plain text as a fenced YAML code block.
- In Metabrowser, **Conversation** strips readable guide blocks (an invalid block stays
  visible in the description so its author can see what failed) and displays a card
  linking to **Guided Review** for `guided-review`, or to the stack’s page
  (`/stack/<s>`) for `stack-review`. The pull request’s default route (`/pull/<n>`) and
  the stack’s default route (`/stack/<s>`) open directly on the **Guided Review** tab
  (`R`).

## Guided Review

In the UI, a pull request’s guide opens on its overview (the PR description, step 0)
under a list of its steps, and the author’s steps follow in review order.
(A stack’s guide opens directly on step 1, since the carrier PR’s description introduces
only its own layer.)
Choose a step in the list to go straight to it, or use the arrows in the list’s head to
page through them; below each step, the way on names the next step and the way back the
one before. A step can bring changes from several files together, each drawn as Changes
draws it. **Open full diff** goes to the file in Changes.
A guide may gather its steps in groups, such as Decisions, Changes, and Testing: the
list names each group above its steps, which keep their numbers through the groups, a
step’s card names its group before its place, as “Decisions · Step 2 of 12”, and a
group’s note shows above its first step.

The CLI exposes the exact same parsed guide, rendered notes, resolved references, and
staleness details without a browser via `metab api` on
`/api/plugin/github/guided-review` (with `?number=<n>` for a pull request or
`?stack=<s>` for a stack, plus optional `&step=<k>`). See
[Verifying and Refreshing a Guide](#verifying-and-refreshing-a-guide) and
[A Stack’s Guide](#a-stacks-guide) for the exact commands.
Separately, `metab show /stack/<s>` summarizes the stack envelope (state, members,
comparison route, guide carrier, and default tab).

## Writing a Guide

To publish a guide, have the author or their agent add one top-level `guided-review`
fenced YAML block to the GitHub PR description.
Give the agent the PR description and the diff from its merge base to its head.
Ask it to choose the code to review in dependency or execution order.
Each step should explain why the reviewer is looking there and what to verify.
Keep a guide short: one step for each area of the change and one for each concern that
has something to say, such as the key decisions, open questions, and testing, each note
one to three sentences and citing what a reviewer must read rather than every changed
file, which Changes already lists.
Use standalone steps throughout a short guide.
When using groups, put every step in a group.
The [pull request workflow](agent-pull-request-workflows.md#write-a-guided-review) has
the full recipe, including how to read back the published guide and refresh it after a
push.

The description is the guide’s overview.
Guided Review opens with it, rendered as Conversation renders it and without the block,
so write it to be read first: a few lines on what is true once the change lands, then
why, then how its parts fit together.
The block itself has no prose of its own.

## Guide Format

The pull request description may contain one closed, top-level fence of each kind,
`guided-review` for the pull request and `stack-review` for a stack.
The YAML has exactly the `softschema` and `collection` keys shown in the example.
Use full lowercase Git object IDs.
For the guide to resolve, its merge base must be an ancestor of its head.

The block is a collection (`metabrowser.collection:Collection/v1`), a general format for
ordered annotated items that guided reviews are the first use of
([Collection Format](project/architecture/arch-collection-format.md)). In a guided
review it requires `comparison` with `merge_base` and `head`, and a nonempty ordered
`items` list. Each entry is a step with a `title`, a `note` saying what to verify, and
one or more `references`, or a group of steps with a `title`, an optional `note`, and
its own `items`. A title is plain text, shown as typed.
A note is Markdown, rendered as the description is, inert, in every guide: raw HTML is
cut to the same safe subset, a single line break joins two lines into one paragraph, and
a blank line starts the next.
A Mermaid block in a note shows as code.
Write a link to a file in a note as its path from the repository’s root, such as
`docs/plan.md`: it opens that file at the pull request’s head, here when Metabrowser can
show it and on GitHub otherwise.
GitHub shows the guide’s block as code, so such a link costs nothing there; in the
description, which GitHub renders, a path like this leads nowhere on GitHub, so write a
full link there if its readers matter.
A full GitHub link into the repository opens its page in Metabrowser when there is one
([Links in a Pull Request’s Text](reference-plugin-github.md#links-in-a-pull-requests-text)).
A note whose render takes too long, or fails, shows as typed, with its line breaks kept
and the line a description’s refusal says under it; when the renderer was only busy,
returning to the step or reloading the page renders it.

### Groups and Steps

Groups are optional.
A longer guide may gather its steps in groups, as
[Collection Format](project/architecture/arch-collection-format.md#the-record) shows: a
group holds steps only, so groups do not nest, and a group without steps is refused, as
a guide without steps is.
A mixed outline has an `authoring_warnings` advisory in the guide response and still
shows each step in its original reading order.
A group’s note is for orientation, so the page shows it once, above the group’s first
step.

### References

| Form | Resolves to |
| --- | --- |
| `{path: src/cache.py}` | A whole changed file in this comparison |
| `{path: src/cache.py, side: new, start_line: 42, end_line: 51}` | An excerpt from a changed file in this comparison |
| `{pull: 805}` | A pull request in the same repository |
| `{pull: 805, path: docs/plan.md}` | A whole file as that pull request changes it |
| `{commit: "cccccccccccccccccccccccccccccccccccccccc"}` | A commit in the same repository |

Use a normalized repository-relative changed path as shown in Changes, without `./`,
`..`, or a trailing slash.
A null optional reference field is treated as absent.
An excerpt requires all three range fields: `side` is `old` or `new`, and both endpoints
are positive, inclusive line numbers in ascending order within one diff hunk.
For a single line, use the same number at both ends.
An excerpt shows a replacement whole: a line that exists only on the other side, a
deleted line for a `new` range or an added line for an `old` range, is shown when it
lies inside the range or touches either end of it, so a changed line appears with what
it replaced. A step’s excerpts share one size budget (`MAX_EXCERPT_BYTES` in
`guided_review.py`); an excerpt past it says it is too large to show.
A reference that names a whole file starts as Changes draws it.
A whole Markdown document starts as Docs draws it.
Eligible files offer **Rendered** and **Source**. Use the comparison chooser above the
step’s file cards to switch their presentation.
Full is available when the block has a whole-file citation it can read.
An excerpt stays within its cited range, and a citation of old lines keeps those lines
visible. A step’s other whole files share that budget (`MAX_STEP_PATCH_BYTES` in
`guided_review.py`); a file past it says its diff is too large to show in the step, and
**Open full diff** shows it in Changes.
A binary change or a rename without a text diff says it has no text changes to show.

A pull request shows as a row the way the stack menu lists a member: its state, its
title, its place in a stack when it has one, its number, and its author; it opens that
pull request.
The place is bare in the guide’s own stack and names any other stack, “⧉300
2/2”, and hovering it names the stack in words.
A file of another pull request is drawn as a file of this one is, from that pull
request’s own changes, under a bar that names the pull request, and its **Open full
diff** opens the file there.
It takes no line range, since that pull request may move after the guide is written.
A commit shows as a row of its short ID, its subject, and when it was made, and opens
the commit.
These are read from what this copy already has: a pull request not loaded yet
shows by its number, a file of one not loaded yet says to open it, and a commit the copy
lacks says it is unavailable.
A commit fetched with a pull request but missing from the checkout you are browsing
shows without a link, since its page reads that checkout.
None of them makes the guide out of date, except a file this pull request itself
changes, cited with its own number, which counts as a file of the guide.

The
[compiled SoftSchema](../src/metabrowser/builtin_plugins/github/collection-v1.schema.yaml)
specifies the payload fields and disallows unknown fields.
The [parser](../src/metabrowser/builtin_plugins/github/guided_review.py) also checks
reference paths and range order.
Its `MAX_ITEMS` bounds steps and groups together, and `MAX_REFERENCES` bounds each
step’s references.

## Verifying and Refreshing a Guide

The guide is read from the cached description, and its excerpts come from the pull
request’s current comparison, so a guide stays readable after new commits.
When the pull request’s head or merge base has moved past the guide’s pins, the guide is
out of date: one warning at the top of Guided Review says so and that its author can
update the guide, and each step that cites a file whose content changed since is marked
changed, in the step list and on the step.
A reference whose file changed says so above its excerpt, or in its place when its range
no longer resolves. When the local copy lacks the guide’s head, as after a force push,
what changed is unknown: no step is marked, the warning says some steps may not match,
and each excerpt says its file may have changed.
When the guide cites no file whose content changed, as after merging the base branch in
or a rebase that leaves them alone, a quiet line says so instead of the warning.
When GitHub reports a newer head than the cached copy has, the page’s header says new
commits were pushed, and, when this copy matches the guide, the guide adds nothing until
the pull request is fetched again.
The route’s answer, below, keeps the details: the guide’s pins and the current ones, the
commits since, and the paths and steps that changed.
It also gives the guide’s `outline`, its groups and steps in reading order, and the
`group` each step is in.
To bring the guide current, update its pins and ranges in the PR description.

A guide the page cannot read says why in place of the steps: invalid YAML, a second
block, another contract, a field that fails the schema (with its place below
`collection`, such as `items.0.references.0`), more steps and groups than `MAX_ITEMS`
allows, or pins whose `merge_base` is not an ancestor of their `head`. Its block then
stays in the description, so its author sees what they wrote.
The same answer is the `guided-review` route’s, which this prints from the cached pull
request:

```shell
metab api '/api/plugin/github/guided-review?number=123' \
  -C https://github.com/owner/repo/pull/123 --json
metab api '/api/plugin/github/guided-review?number=123&step=1' \
  -C https://github.com/owner/repo/pull/123 --json
```

Read the route’s `state` and the returned pins, then request each step to check its
references.
[Publish and Confirm It](agent-pull-request-workflows.md#publish-and-confirm-it)
includes the loop. The parser ignores fences nested inside other blocks.

## A Stack’s Guide

A native stack can have a guide of its own: one guided review of the whole stack, read
against the stack’s comparison, from its bottom layer’s merge base to its top layer’s
head.
The stack’s page, which **Stack Overview** in the stack menu opens, then leads with
a **Guided Review** tab and opens on it; without a guide it opens on Changes.

To publish one, add one top-level `stack-review` block, in the format above, to a
layer’s description, usually the top layer’s, beside that layer’s own `guided-review`
block. Pin its `merge_base` to the stack’s base and its `head` to the top layer’s head.
A description may hold one block of each kind; two of either is refused.
The stack’s guide is the block of the top-most layer that has one, so a layer added
above it leaves the guide in place, and out of date until its author moves the pins.
Editing a description starts no CI run and leaves the layer’s own guide current.

The description that carries the block introduces its layer, not the stack, so a stack’s
guide opens on its first step, and its first steps orient the reader.
On that layer’s page, Conversation leaves the block out and shows a card that says it
has a stack guide and opens the page of each stack the layer belongs to.
A step’s files open in the stack’s Changes, and a step can cite each layer as
`{pull: <n>}`. The guide is read at the comparison the page shows, as the Diff summary,
Docs, and Changes are.
While a layer is being fetched, or the stack cannot be shown as one comparison, the
guide on screen stays, and a step you have not read yet says why in its place.
When the stack moves, as when its layers’ records arrive one by one on a page just
opened, the page shows the new comparison at once until you scroll, click, press a key,
or open a tab or a file; after that it shows one that would look different only when you
ask: the status line says what changed, such as “#845 has 2 new commits and #843 was
merged.”, with **Show the new comparison**, and while a layer it waits on is fetched it
says so instead. A new comparison with the same two commits and the same files changes
nothing on the page.
The guide is read again at the comparison shown, out of date where a layer moved past
its pins. Until you take it, a step written for the new comparison, as one is once the
guide’s layer moved and its author pinned it again, says the stack has moved, and the
guide’s steps stay. The same answer is the `guided-review` route’s, by stack, at the
current comparison or at one the stack’s page named, by the `left`, `right`, and `key`
of its `comparison`:

```shell
metab api '/api/plugin/github/guided-review?stack=45' \
  -C https://github.com/owner/repo/pull/123 --json
```

The [stack workflow](agent-pull-request-workflows.md#write-a-stack-guide) has the recipe
for selecting the carrier, writing the steps, and verifying the published guide.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
