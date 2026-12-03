# Pull Request Workflows

Use the local `metab` command or the
[zero-install invocation](agent-workflows.md#choose-the-invocation).
The [Guided Pull Requests reference](spec-guided-pull-requests.md) specifies the blocks
this workflow publishes.
The [Pull Requests and Stacks reference](reference-plugin-github.md) explains what each
comparison contains.

## Read a Pull Request

Fresh pull-request data needs Git and a signed-in GitHub CLI, including for public
repositories. Follow [Git and GitHub Setup](guide-installation.md#git-and-github-setup)
and check `<invocation> --doctor` before the first GitHub task.
Cached records remain readable without new provider work.

Open a GitHub repository URL, a pull-request URL, or an existing checkout; a checkout
whose `origin` is on github.com has a **Pulls** tab.
The commands below read everything without a browser or a port.
With `--format json`, `--api` prints one JSON document.
Each recipe writes it to a file in `<tmp>`, a folder of your own such as one `mktemp -d`
made and never the user’s checkout, and reads the file with `jq` only when `metab`
succeeded.
So a recipe that fails exits nonzero, and standard error says why; a pipe from
`metab` into `jq` would end with `jq`’s status and hide the failure.
When the repository’s own rules name a place for scratch files, as a durable-storage
rule may, use that place, even an ignored folder inside the checkout.

### From a Pull-Request URL

`<url>` is `https://github.com/<owner>/<repo>/pull/<n>`. Clone or reuse the repository
and refresh the record:

```shell
<invocation> <url> --no-serve
```

A first clone can take minutes, so run it in the background.
Missing or outdated GitHub CLI, or a missing sign-in, stop an uncached pull-request open
with an error. Other metadata failures can leave the repository available at its default
branch and exit 0, so inspect the record before treating the pull request as ready.
`--no-serve` takes no `--format`; passing one is a usage error with exit status 2:

```shell
<invocation> <url> --api '/api/plugin/github/pull?number=<n>' --format json > <tmp>/pull.json &&
  jq -r '.state, .reason, .last_refresh.outcome' <tmp>/pull.json
```

- `.state` is `current` or `stale` when a record is cached, `pending` while the first
  fetch runs, so read the record again shortly, and `absent` when no usable record is
  cached, with `.reason` saying why, such as `not_cached`
- `.last_refresh.outcome` says how the last fetch ended: `succeeded`, or a failure such
  as `gh_missing`, `not_logged_in`, or `not_found_or_private`. The
  [guide](reference-plugin-github.md#when-something-does-not-open) lists every name and
  what to do about it
- When a nonblocking metadata failure leaves the default branch selected, `.pin_ref`
  names that branch rather than `refs/pull/<n>/head`
- A record can stand while its diff cannot: `.comparison_route` is then null, and
  `.record.unavailable.comparison` names why
- A repository that is private or does not exist is a failure: the command exits 1, and
  its `Error:` line names the reason

The record (`.record`) holds the description, comments, reviews, review comments, and
checks; `<invocation> <url> --show /pull/<n>` sums them up.
Read the diff from the record the check wrote; `jq -e` stops the recipe when
`comparison_route` is null:

```shell
ROUTE=$(jq -er .comparison_route <tmp>/pull.json) &&
<invocation> <url> --api "$ROUTE" --format json > <tmp>/diff.json &&
  jq -r '.manifest.files[] | "\(.id) \(.kind) \(.new.path // .old.path) +\(.additions) -\(.deletions)"' <tmp>/diff.json
```

The same answer holds the hunks of its first few files only, `.patches["<id>"].hunks`
for the file whose `.id` is `<id>`; every file after them has `.availability` `deferred`
and no patch. Ask for one file by its path, the new one or a deleted file’s old one, and
the answer holds that file alone, with its hunks, whatever its place:

```shell
ROUTE=$(jq -er .comparison_route <tmp>/pull.json) &&
<invocation> <url> --api "$ROUTE&file=<path>" --format json > <tmp>/file.json &&
  jq -r '.patches[].hunks[] | "old \(.old_start)-\(.old_start + .old_count - 1) new \(.new_start)-\(.new_start + .new_count - 1)"' <tmp>/file.json
```

Each line is one hunk, its first and last line on each side; a side a hunk has no lines
on, such as an added file’s old side, ends before it starts.
Percent-encode a path that holds a space, `&`, `#`, `%`, or `+`, as any URL query needs.

To pick a range without a checkout, number the new side’s lines from the same answer:
`--` starts each hunk, `+` marks an added line, and a deleted line, which the new side
lacks, is left out:

```shell
jq -r '.patches[].hunks[] | "--", (reduce .lines[] as $l ({n: .new_start, out: []}; if $l.op == "del" then . else .out += ["\(.n) \({add: "+", context: " "}[$l.op]) \($l.text)"] | .n += 1 end) | .out[])' <tmp>/file.json
```

A range must lie inside one hunk on its side, `old` or `new`. This says whether lines
`<start>` to `<end>` of side `<side>` do:

```shell
jq -r --arg side <side> --argjson start_line <start> --argjson end_line <end> '[.patches[].hunks[] | if $side == "old" then [.old_start, .old_count] else [.new_start, .new_count] end | select(.[0] <= $start_line and $start_line <= $end_line and $end_line < .[0] + .[1])] | if length > 0 then "inside" else "outside" end' <tmp>/file.json
```

Read a file at the head with Git, in the clone that `/api/source/status` names, whose
`location` may start with `~`. The `select` stops the recipe when the pin is not the
pull request’s head, as when the pull request cannot be read:

```shell
<invocation> <url> --api /api/source/status --format json > <tmp>/status.json &&
LOC=$(jq -er --arg home "$HOME" '.location | sub("^~"; $home)' <tmp>/status.json) &&
PIN=$(jq -er 'select(.ref == "refs/pull/<n>/head") | .pin' <tmp>/status.json) &&
git -C "$LOC" show "$PIN:<path>"
```

Borrow objects from an existing checkout of the repository instead of cloning: add
`--checkout <checkout>` to a URL-backed command.
The choice is remembered, and the checkout is never written to.

### Beside a Checkout

Served as a folder, a `<checkout>` whose `origin` is on github.com reads only what is
cached: a pull request not fetched yet answers `absent` with `not_cached`, and no read
fetches it. POST a refresh, which fetches the record and prepares its diff in the cache,
borrowing the checkout’s objects.
The command waits for the refresh and prints the record.
A refresh that fails exits 1, and its `Error:` line names the outcome, such as
`gh_missing`:

```shell
echo '{"number": <n>, "retry": true, "comparison": true}' > <tmp>/refresh.json &&
<invocation> <checkout> --api /api/plugin/github/pull-refresh \
  --data <tmp>/refresh.json --format json > <tmp>/pull.json &&
  jq -r '.state, .last_refresh.outcome, .comparison_route' <tmp>/pull.json
```

`--data` takes the body from a file, or from standard input as `--data -`. The refresh
leaves the record in `<tmp>/pull.json`, so the diff recipe above follows it, with
`<checkout>` in place of `<url>`; the check reads the record again the same way.
Nothing is written to the checkout.
To read a file at the head, open the pull-request URL with `--checkout <checkout>` and
use the file recipe above.

### Give the User the Page

Present `<url>` in the app, or run `<invocation> <url> --no-open` in the background, as
in [Hand the User a Page](agent-presenting-targets.md#hand-the-user-a-page).
The page starts at the pull request’s head, and the same server serves the repository’s
other pull requests.

Metabrowser only reads: to comment, approve, or merge, use GitHub.
The [guide](reference-plugin-github.md) covers private and large repositories, failures,
and offline use, and the [command-line guide](reference-cli.md#pull-requests) is the
reference.

## Write a Guided Review

A guided review is an ordered list of review steps in a pull request’s description,
which the pull page’s **Guided Review** tab walks a reviewer through, one step at a
time, each a note above the diff excerpts it is about.
Add one to every pull request you open, unless the user says not to, and refresh it on
every push: a push moves the head, and the guide reads as out of date until its pins
move with it. This section has what you need to write, publish, and refresh one; the
[guide](spec-guided-pull-requests.md#guide-format) is the format’s full reference, with
its limits.

A guide is the reviewer’s agenda, not an inventory of the change: the Changes tab
already lists every file.
Keep it short:

- Open the description with three to five lines on the end state, what is true once the
  change lands. That is the guide’s orientation, which the tab shows first, and no step
  repeats it.
- Write one step for each area of the change, never one for each file or commit, and a
  step for each concern below that has something to say.
  Leave out a concern with nothing to say rather than write a step to fill it, except
  testing, which every guide has.
- Cite what a reviewer must read, not every file the change touches.
- Write each note in one to three sentences: what is true now, and what to check.
- A layer of a stack says its place in one line of the description, naming the layers
  below and above it by number, such as “Layer 2 of 3: the route, on #811; the page in
  #813 reads it”, and does not explain the stack again.
  A step that depends on another layer cites it, `{pull: 811}`, rather than retelling
  it.

Give each of these concerns a step, or a run of steps, of its own, in this order, and
title each step so the list reads as the agenda.
Use a single outline style throughout each pull request or stack guide.
A short guide uses standalone steps whose titles name their concerns.
When groups help organize a longer guide, put every step in a group.
Name the groups for the concerns they cover and combine related concerns when useful.

1. **Decisions.** Two kinds of step, in this order:
   - **Key decisions.** The few choices everything else follows from: a data shape, a
     contract, a boundary, a trade-off you chose against an alternative.
     Say what was decided, what it rules out, and cite the lines that embody it, each in
     a line or two. A reviewer who disagrees here should stop before reading the rest.
   - **Rationale.** One step after the key decisions, with a line or two for each: what
     else was considered and the fact that decided it, a measurement, a constraint, a
     requirement, or a precedent.
     Split it only when it would run long.
2. **Documents.** The specs, plans, architecture documents, and user guides the change
   adds or rewrites that a reviewer must read, cited whole, with a note on what they now
   promise: one step for them, or one for each only when a document needs its own.
3. **Changes.** One step per area of change, in dependency or execution order (the
   format before its parser, the route before its page), each saying what to verify
   there, not only what changed.
   Cite the ranges that matter.
4. **Open questions.** What you were unsure of, a guess you made where a requirement was
   silent, a behavior you could not measure, a risk you accepted.
   Say plainly that a person should decide or check it, and cite the code in doubt.
   Leave this out only when there is truly nothing; never hide a doubt in another step’s
   note.
5. **Testing.** Keep three things apart, each its own sentence or paragraph of one
   step’s note, or a step of its own when it runs long, never merged into one claim, and
   cite the tests and goldens the change adds or changes:
   - what automated checks cover: those tests and goldens, what each pins, and CI at the
     head. CI is still running when you first publish, so say so, and update the note
     when it ends; editing the description does not move the head, so the guide stays
     current;
   - what you, the agent, checked yourself beyond them: a probe, a measurement, a run in
     a browser, with its result and its conditions;
   - what still needs a person: a look in a real browser or the app, a platform you
     could not run, a judgment no test can make.
     State this as a list the reviewer can tick off.
6. **Future work.** What this change leaves for later: deferred findings with their
   tracker IDs, follow-up plans, and open questions that need more planning before
   anyone builds them. Cite the plan the change adds or updates.

**Keep the rationale concise.** Do not retell the design; cite the lines or the document
where each decision is recorded at length.
A decision whose reason is obvious needs no rationale line.

Every step cites at least one reference: a step without one makes the page refuse the
whole guide. A reference is a file this pull request changes, another pull request, a
file as another pull request changes it, or a commit
([Write the Block](#write-the-block)), so a step about another layer of a stack, a plan
another pull request adds, or the commit that fixed a finding cites that directly.
A file this pull request does not change answers `path_not_changed`: when a step is
about one, such as code you doubt but did not touch, or tests that cover the change
unchanged, cite the changed file closest to it, and say in the note what the step is
about.

Groups are optional, and a guide without them reads as it always has.
A smaller change merges concerns, so one step can be both the key decision and the only
area, and merges or leaves out their groups, but keep the testing step and its three-way
split on every pull request, and the open questions whenever there is anything to say.
A group needs no note.
A group’s note is for orientation, and the page shows it once, before its first step, so
give one only when the group’s steps share something a reader should know first, and
never repeat the description.

A title is plain text, shown as typed.
A note is Markdown, rendered as the description is: code spans, emphasis, links, and
lists render, and raw HTML is cut to a safe subset.
As in the description, a single line break joins two lines into one paragraph, so leave
a blank line between paragraphs; a list needs no blank line before it, only its own
lines. In a note, which GitHub shows as code inside the guide’s block, write a link to a
file as its path from the repository’s root, such as `docs/plan.md`, which Metabrowser
opens at the pull request’s head; write any other link, and every link in the
description, which GitHub renders, as a full URL. A note says what to check and why; the
description says what the change is, so do not repeat it.
When the description or a note warns of a doubt, a risk, or a check still running, make
the warning short, give at most one simple remedy, and leave out internals such as
commit IDs, commit lists, and merge-base or rebase mechanics.

### Write the Block

The guide is one `guided-review` block in the description, after the end-state summary
that introduces it, which the tab shows first.
A short guide is a flat list of steps:

````markdown
```guided-review
softschema:
  contract: metabrowser.collection:Collection/v1
  envelope: collection
  status: enforced
collection:
  comparison:
    merge_base: "<full merge-base commit ID>"
    head: "<full head commit ID>"
  items:
    - title: "Keystone: the snapshot is served before the worker ends"
      note: Check that `fetch` returns the cached snapshot without waiting.
      references:
        - {path: src/cache.py, side: new, start_line: 42, end_line: 51}
    - title: "Testing, by a person: what still needs a human"
      note: |-
        Tick off:
        - open the page in a browser and watch it load
        - read a cache while it is being written
      references:
        - {path: tests/test_cache.py}
```
````

A longer guide can group its steps by concern.
When using groups, put every step in a group.
This example has two steps per group:

````markdown
```guided-review
softschema:
  contract: metabrowser.collection:Collection/v1
  envelope: collection
  status: enforced
collection:
  comparison:
    merge_base: "<full merge-base commit ID>"
    head: "<full head commit ID>"
  items:
    - title: Decisions
      items:
        - title: "Keystone: the snapshot is served before the worker ends"
          note: Check that `fetch` returns the cached snapshot without waiting.
          references:
            - {path: src/cache.py, side: new, start_line: 42, end_line: 51}
        - title: "Rationale: why the snapshot, not a wait"
          note: Waiting took 4.1 s on a cold cache, and the snapshot 90 ms; the plan has the rest.
          references:
            - {path: docs/cache-plan.md}
    - title: Testing
      items:
        - title: "Testing, automated and by the agent: what is covered"
          note: The cache tests pin the snapshot, and CI passed at this head. The agent timed a cold fetch at 90 ms.
          references:
            - {path: tests/test_cache.py}
        - title: "Testing, by a person: what still needs a human"
          note: |-
            Tick off:
            - open the page in a browser and watch it load
            - read a cache while it is being written
          references:
            - {path: tests/test_cache.py}
```
````

- A group is a `title`, an optional `note`, and its own `items`, which are steps only:
  groups do not nest, and an empty group is refused.
  The page numbers the steps 1 to n through the groups, as `step` counts them.
- Pin `merge_base` and `head` to the pull request’s comparison, which the route checks
  them against. When you open the pull request, Git gives the base its record will hold,
  `git merge-base origin/<base branch> HEAD`, and the head is the one you pushed; once
  it exists, take `.record.comparison.base` and `.record.comparison.head` from its
  record, the `left=` and `right=` of its `.comparison_route`.
  [Publish and Confirm It](#publish-and-confirm-it) has both.
  Never take `git merge-base` for a pull request that has merged or closed: once the
  base branch holds the head, it answers the head itself.
- A reference names a changed `path`, alone for the file’s whole diff, or with a `side`,
  `old` or `new`, and lines that lie inside one hunk on that side.
  Test each range against the hunks the comparison route answers for its file
  (`&file=<path>`, as [From a Pull-Request URL](#from-a-pull-request-url) reads them),
  not a local `git diff`, whose options can draw other hunks.
- Three more kinds cite past this pull request, each read from what the reader’s copy
  already has and never out of date:
  - `{pull: 811}`, another pull request, which the page shows as a row with its state,
    title, and place in its stack;
  - `{pull: 811, path: docs/plan.md}`, a file as that pull request changes it, drawn as
    a `path` alone is, whole, and with no range, since that pull request may move;
  - `{commit: "<full commit ID>"}`, a commit, alone, by its full ID, quoted, which the
    page shows as a row with its subject.
- Quote a title or note that contains `: ` or ` #`, or that starts with a backtick or
  another YAML indicator such as `[`, `{`, or `*`, in double quotes.
  Unquoted, a `: ` or a leading indicator makes the page refuse the block as invalid
  YAML, and a ` #` silently cuts the text there.
- Write a note that holds a list or more than one paragraph as a literal block,
  `note: |-`, which keeps its lines as Markdown needs them and needs no quotes; a folded
  block, `>-`, joins them, so its list reads as one paragraph.
- A step’s whole files share one size budget, and a file past it answers
  `patch_too_large`: split the step, or cite the file’s ranges instead.
  A whole Markdown, YAML, or JSON file the page draws rendered answers its format as
  `rendered` and takes nothing from that budget.
  `MAX_REFERENCES` caps a step’s references, so split a step that needs more.
  `MAX_ITEMS` caps the steps and groups together; past it, cite what a reviewer must
  read.

### Publish and Confirm It

The `guided-review` route reads the cached description, so no route checks a block
before it is published: pin, check what you can, publish, then read every step through
the route and fix what it reports.

When you open the pull request with its guide, pin from Git: after
`git fetch origin <base branch>`, the base layer’s branch for a stacked pull request,
pin `merge_base` to `git merge-base origin/<base branch> HEAD` and `head` to the head
you pushed, `git rev-parse HEAD`, and publish the description with
`gh pr create --body-file <tmp>/body.md`. Then refresh the record, confirm the pins
against it, and test the ranges, as below; when either is off, fix the block and publish
it again with `gh pr edit`.

When the pull request exists, as after a push or to change a published guide, or has
merged or closed, take the pins from its record instead: once the base branch holds the
head, `git merge-base` answers the head itself.

Refresh the record after every push and every edit of the description.
From a pull-request URL, run `<invocation> <url> --no-serve` and the record check of
[From a Pull-Request URL](#from-a-pull-request-url), which must show the fetch
succeeded; beside a checkout, POST the refresh of
[Beside a Checkout](#beside-a-checkout) and use `<checkout>` in place of `<url>`. Either
leaves the record in `<tmp>/pull.json`; read its pins, `merge_base` first and `head`
second:

```shell
jq -er '.record.comparison.base, .record.comparison.head' <tmp>/pull.json
```

`-e` stops the recipe when the record has no comparison, and
`.record.unavailable.comparison` says why.
`head` must be the pull request’s head: `git rev-parse HEAD` for a head you just pushed,
and GitHub’s, `gh pr view <n> --json headRefOid --jq .headRefOid`, for any other; when
it is not, the record is older than the push, so refresh it again.
A guide whose pins differ from these reads `stale`.

Before you publish, parse the block’s YAML with a parser you have, such as yq, and test
each range against its file’s hunks with the `&file=<path>` recipe of
[From a Pull-Request URL](#from-a-pull-request-url), which reads the record, and the
range test after it: for a pull request you open with its guide, test them as soon as it
opens. That is all a check can do before publishing: whether the page reads the guide,
and each reference, is the route’s answer alone.
Write the whole description to a file, the prose and then the block, and publish it,
with `gh pr create` as above when you open the pull request, and otherwise:

```shell
gh pr edit <n> --body-file <tmp>/body.md
```

To change a guide that is already published, start from the description GitHub has,
`gh pr view <n> --json body --jq .body`, and replace its block in place.
Never add a second block: the page refuses a description with two.

Refresh the record again, or the route answers for the description you replaced.
Then read the guide without a step: the answer is step 1, and it also holds the whole
guide, its `.step_count`, every step’s title in `.titles`, and `.outline`, its groups
and steps in reading order, a group with its `title`, `note`, and the numbers of its
steps:

```shell
<invocation> <url> --api '/api/plugin/github/guided-review?number=<n>' --format json > <tmp>/guide.json &&
  jq -r '.state, (.message // empty), (.authoring_warnings[]?.message), .step_count, (.outline[]? | if .kind == "group" then "\(.title): steps \([.children[].step] | map(tostring) | join(" "))" else "\(.step) \(.title)" end)' <tmp>/guide.json
```

When the route reports a mixed outline, use one style throughout before presenting the
guide for review. Published mixed guides remain readable.

Then read each step, with `<k>` from 1 to `.step_count`, and check its title, its note,
and each reference’s state, with its range:

```shell
<invocation> <url> --api '/api/plugin/github/guided-review?number=<n>&step=<k>' --format json > <tmp>/step.json &&
  jq -r '.state, (.message // empty), (.title // empty), (.note // empty), (.references[]? | [.kind, .pull, .path, .commit, .side, .start_line, .end_line, .state] | map(select(. != null) | tostring) | join(" "))' <tmp>/step.json
```

A step’s `.group` is the index of its group in `.outline`, or null outside one.
Fix what the steps report in the description, publish it again, refresh, and read again
until every step and reference reads as below:

- `.state` is `ready` when the page can show the guide and its pins are the pull
  request’s, and each reference’s state follows what it names: every one should be
  `ready`, except that another pull request this copy has not read answers `not_cached`,
  which is fine to publish, since a reader who opens it loads it
- `invalid` means the page refuses the guide, and `.message` says why, such as invalid
  YAML, a second block, or a field the schema refuses, with its place below `collection`
- `stale` means the pull request moved past the pins, as a push moves it: refresh the
  guide, as below
- `absent` means the description has no block, or the record is older than your edit
- A reference that is not `ready` says why, such as `path_not_changed`,
  `range_unavailable` for a range outside one hunk, `patch_too_large`, or
  `commit_unavailable` for a commit the store lacks, a full ID mistyped or a commit a
  force push dropped

### Refresh It After a Push

After a push, refresh the record as above, and read which steps cite a file the push
changed:

```shell
<invocation> <url> --api '/api/plugin/github/guided-review?number=<n>' --format json > <tmp>/guide.json &&
  jq -c '.state, .stale.changed_steps, .stale.changed_paths' <tmp>/guide.json
```

`.stale.changed_steps` are those steps, and `.stale.changed_paths` the files; a list is
null when it could not be read, and then every step needs rechecking.
Recheck only those steps’ ranges against the new hunks, read with `&file=<path>`, and
their notes against what is now true, add or change a step only when the push changed
what a reviewer must read, move both pins as above, and publish and confirm the guide
again. A step that cites no changed file still matches the pull request.

## Write a Stack Guide

A stack guide is one guided review of a whole native stack, read against the stack’s
comparison, from the bottom layer’s merge base to the top layer’s head.
The stack’s page, `/stack/<s>`, opens on it in its **Guided Review** tab.
When you open the top layer of a stack you built, write its stack guide in that layer’s
description, beside the layer’s own guide, and refresh it whenever a layer moves.
It is a `stack-review` block, in the format of a `guided-review` block
([Write the Block](#write-the-block)), and a description holds at most one of each.
The stack’s guide is the block of the top-most layer that has one, so a layer added
above it leaves the guide found, and out of date until you refresh it.

A stack guide is a map of the end state, not a retelling of the layers: each layer’s own
guide says what that layer does, so a stack guide cites the layer, `{pull: 811}`, and
does not repeat it. The description that carries the block introduces its own layer, not
the stack, so the stack guide’s first steps are its overview, and the tab opens on its
first step. Give it these groups and steps, in this order:

| Group | Steps | The note says | References |
| --- | --- | --- | --- |
| Orientation | What this stack does | The problem and the outcome, in five lines | The plan, whole |
|  | The system after it | The parts and how they connect | The architecture document, whole |
|  | The layers | One line for each, bottom up | `{pull}` for each |
| Decisions | One step, titled “Decisions: …”, on the key decisions and why | Up to five: decided X because Y, which rules out Z | Where each is recorded |
| Documents | One for the documents a reviewer must read, or one for each only when a document needs its own | What they now promise | The files, whole |
| Areas | Three to five, by subsystem, in dependency order | What it does now and what to verify | Up to two ranges that matter, and the layer’s `{pull}` |
| Open questions | One step, titled “Open questions: …” | What a person must decide | The code in doubt |
| Testing and merging | One or two | Automated, agent-checked, and needs a person; the merge order, while a layer is open; deferred work with its tracker IDs | Tests, the plan |

- Write ten to thirteen steps, as the table adds up to, and more only when the Documents
  step splits. Put every step in a group when using the groups in the table.
  A short stack guide can use standalone steps throughout.
- Keep each note to five lines, in the present tense, about the end state.
- Cite at most three references a step, except in the layers step, which cites every
  layer; split the Documents step when its documents would pass three.
  A step holds at most `MAX_REFERENCES` references, so a stack with more layers than
  that splits its layers step into consecutive steps, bottom up, each titled with the
  places it covers.
- Never write narration by layer or by commit, a file inventory (the page lists every
  file the stack changes), anything a layer’s guide says (cite its `{pull}`), how the
  design evolved, review rounds, commit IDs, or counts the page’s header shows.

A `path` reference is a file some layer changes, read in the stack’s comparison, and a
range lies inside one hunk of that comparison, not of a layer’s.

### Write the Stack’s Block

The block is a `stack-review` block, with the stack’s pins, and its steps gathered in
the groups above:

````markdown
```stack-review
softschema:
  contract: metabrowser.collection:Collection/v1
  envelope: collection
  status: enforced
collection:
  comparison:
    merge_base: "<full ID of the stack's base>"
    head: "<full ID of the top layer's head>"
  items:
    - title: Orientation
      items:
        - title: "What this stack does: the snapshot is served before the worker ends"
          note: A cold page waited 4.1 s for the cache worker. After this stack it draws the last snapshot at once and replaces it when the worker ends.
          references:
            - {path: docs/cache-plan.md}
        - title: The layers
          note: |-
            Bottom up:
            - #811, the snapshot format and its reader
            - #812, the route that serves it
            - #813, the page that draws it
          references:
            - {pull: 811}
            - {pull: 812}
            - {pull: 813}
    - title: Testing and merging
      items:
        - title: Coverage and merge order
          note: The cache tests pin the snapshot and the route's golden pins the response. Merge #811, then #812, then #813.
          references:
            - {path: tests/test_cache.py}
```
````

The rules of [Write the Block](#write-the-block) hold here: quoting a title or note,
writing a list as a literal block, and the bounds on steps and references.

### Publish and Confirm a Stack Guide

`<url>` is the repository’s URL, `https://github.com/<owner>/<repo>`, or any of its pull
requests’ URLs, since the stack’s routes answer from either, and `<s>` is the stack’s
number. Find `<s>` from the number `<n>` of any of its layers:

```shell
<invocation> <url> --api /api/plugin/github/stacks --format json > <tmp>/stacks.json &&
  jq -r '.stacks[] | select(.pulls | index(<n>)) | .number' <tmp>/stacks.json
```

The list is the one the cache holds, so a stack made since it was last read can be
missing. Then POST a refresh, which the command waits for, and read the list again:

```shell
echo '{"retry": true}' > <tmp>/retry.json &&
<invocation> <url> --api /api/plugin/github/stacks-refresh --data <tmp>/retry.json --format json > <tmp>/refresh.json
```

When the stack is still missing, the list’s `.last_refresh.outcome` says how that
refresh ended.
The list needs GitHub’s gh-stack extension: `gh_stack_missing` means it is
not installed, so the list stays empty or as it was, and
[Git and GitHub Setup](guide-installation.md#git-and-github-setup) installs it.
A pull request in two stacks prints both numbers: take the one you are writing the guide
for.

Read the stack: its state, its pins, and its layers, bottom up.
The last layer, `.members[-1].number`, is the top layer, where a new stack guide goes;
`.guide.number` names the layer whose description carries the guide now, which a layer
added above it leaves in place:

```shell
<invocation> <url> --api '/api/plugin/github/stack?number=<s>' --format json > <tmp>/stack.json &&
  jq -r '.state, .reason, .comparison.left, .comparison.right, (.members[] | [.place, .number, .state, .title] | map(tostring) | join(" "))' <tmp>/stack.json
```

- `.state` is `current` when the stack reads as one comparison, `pending` while a layer
  this copy has not read is missing, which reading that layer’s URL with `--no-serve`
  fetches, and `absent` when it cannot be shown, with `.reason` saying why.
- `.comparison.left` is the stack’s base and `.comparison.right` the top layer’s head:
  pin `merge_base` and `head` to them, with no `git merge-base`.
- A stack whose layers have all merged still answers `current`, with `.open` false and
  every layer’s state `merged`, and its guide still reads `ready`: write it as for an
  open stack, but leave the merge order out of its testing step.

The same answer’s `.files` holds the files the stack changes, each with the layers that
change it, bottom up, so an Areas step can cite the `{pull}` of the layer that makes the
change it is about. It holds all of them only when `.truncated` is false and `.lacking`
is empty: `.lacking` names the layers whose heads the top layer does not contain yet,
whose files are left out until a restack brings them in, and a reference to one of those
files answers `path_not_changed`. Write the guide once `.lacking` is empty; for a stack
that will not be restacked, such as one whose layers have all merged, write it anyway
and cite a lacking layer by its `{pull}`, or a file of it by `{pull, path}`:

```shell
jq -r '.files[] | "\(.path) → \([.layers[].number] | map(tostring) | join(" "))"' <tmp>/stack.json
```

Read a file’s hunks in the stack’s comparison, which a range must lie inside, with
`&file=<path>` on its route, as [From a Pull-Request URL](#from-a-pull-request-url)
reads a pull request’s, and pick and test its ranges with the two range recipes there:

```shell
<invocation> <url> --api "$(jq -r .comparison.route <tmp>/stack.json)&file=<path>" --format json > <tmp>/file.json &&
  jq -r '.patches[].hunks[] | "old \(.old_start)-\(.old_start + .old_count - 1) new \(.new_start)-\(.new_start + .new_count - 1)"' <tmp>/file.json
```

List the documents the stack changes, which the Orientation and Documents steps cite.
`&group=type:docs` narrows the comparison to the Documentation file type, which holds
changelog fragments, test transcripts, and fixtures too, so the filter below drops the
folders those usually sit in; cite only the plans, specs, architecture documents, and
guides a reviewer must read:

```shell
<invocation> <url> --api "$(jq -r .comparison.route <tmp>/stack.json)&group=type:docs" --format json > <tmp>/docs.json &&
  jq -r '.manifest.files[] | select((.new // .old).path | test("(^|/)(changelog\\.d|tests?|fixtures|golden)/") | not) | "\(.kind) +\(.additions) \((.new // .old).path)"' <tmp>/docs.json
```

The folder names are common conventions, not rules: adjust them to the repository’s own,
such as a testdata or .changeset folder, and read what the filter dropped, the same
command without `| not`, before you rely on it.

Read each layer’s description from its record, which a `current` stack has cached for
every layer, rather than from GitHub, and its own guide with the outline and step
recipes of [Publish and Confirm It](#publish-and-confirm-it), `<n>` the layer’s number:

```shell
<invocation> <url> --api '/api/plugin/github/pull?number=<n>' --format json > <tmp>/layer.json &&
  jq -r '.state, .record.pull.body_truncated, .record.pull.body' <tmp>/layer.json
```

- `.state` is `current` for a record fetched moments ago and `stale` for an older one,
  whose description may predate an edit made since: when the exact wording matters, read
  that layer’s URL with `--no-serve` first.
- When `.record.pull.body_truncated` is true, the record holds only the start of a long
  description: read it from GitHub, `gh pr view <n> --json body --jq .body`.

Only the description you edit starts from the copy GitHub has, `gh pr view`, as in
[Publish and Confirm It](#publish-and-confirm-it).
Publish to the layer that carries the guide, `.guide.number`, or to the top layer,
`.members[-1].number`, when the stack has no guide yet, so a stack keeps one block.
Write that layer’s whole description to a file, its own prose and guide and then the
`stack-review` block, and publish it with
`gh pr edit <layer> --body-file <tmp>/body.md`. An edit of a description moves no head,
so it starts no CI run and leaves the layer’s own guide current.
As for a pull request’s guide, nothing checks the block before it is published: refresh
the record of the layer you published to with `<invocation> <layer-url> --no-serve`,
`<layer-url>` being its pull-request URL, since `--no-serve` fetches a record only for a
pull-request URL, and check it as in [Publish and Confirm It](#publish-and-confirm-it);
then read the guide’s outline from `/api/plugin/github/guided-review?stack=<s>` with
that section’s outline recipe, then read each step, with `<k>` from 1 to `.step_count`,
and fix and publish again until every step reads as below:

```shell
<invocation> <url> --api '/api/plugin/github/guided-review?stack=<s>&step=<k>' --format json > <tmp>/step.json &&
  jq -r '.state, .carrier, (.message // .reason // empty), (.title // empty), (.note // empty), (.references[]? | [.kind, .pull, .path, .commit, .side, .start_line, .end_line, .state] | map(select(. != null) | tostring) | join(" "))' <tmp>/step.json
```

- `.carrier` is the layer whose block the page reads, which should be the layer you
  published to.
- `.state` and each reference’s state read as for a pull request’s guide: every one
  `ready`, or `not_cached` for a pull request this copy has not read.
- `not_cached` for the whole guide means a layer is still being fetched, and
  `stack_unavailable` that the stack cannot be shown, with `.reason` from the stack’s
  answer.

After a push to any layer, or a restack, read `.state` and `.stale.changed_steps` from
`/api/plugin/github/guided-review?stack=<s>` as in
[Refresh It After a Push](#refresh-it-after-a-push), fix those steps, move both pins to
the stack’s new ones, and publish and confirm the guide again.
A new top layer needs no move of the block: the guide is still found where it is, and
reads out of date until you refresh it.
Its pins are always the whole stack’s pair, `.comparison.left` and `.comparison.right`,
never the pair of the layer that carries it, so moving them to a new top is the refresh.

`--present` cannot name a stack’s page.
To show the user the guide, present the top layer’s pull-request URL and tell them to
choose **Stack Overview** in its stack menu, or serve the repository’s URL with
`--no-open` ([Serve It](agent-presenting-targets.md#serve-it)) and give them
`<origin>/stack/<s>/guided`, `<origin>` being the start of the address on its
`Serving <root> at <url>` line.
`<invocation> <url> --show /stack/<s>` reports `guide=#N tab=guided` when the page opens
on the guide, `N` being the layer that carries it.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
