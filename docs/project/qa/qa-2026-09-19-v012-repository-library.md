# QA: v0.12 Repository Library and HTML Trust

**Status:** Record. This is the acceptance procedure for the v0.12 Repository Library,
which shipped in 0.12.0 (tagged 2026-11-08). HTML trust is included, as it was in
v0.11.0. Git acquired from a `file://` or `https://` origin, including a GitHub URL, is
inspectable through data modes and served in the browser as an immutable pin under the
forced untrusted profile.
The served mirror refreshes from its origin in the background, and the pin can switch to
another branch, tag, or commit of the same mirror; ssh stays closed.

The [v0.12 alpha test plan](../specs/done/plan-2026-09-22-v012-alpha-testing.md) defines
the milestones, the manual browser matrix, and what remains before the release.
This runbook holds the step-by-step checks those milestones run.

This runbook tests the Git mirror, GitHub browsing, and inherited HTML behavior:
automated coverage first, then numbered manual checks against **this** repository, with
an explicit pass/fail for each step and a list of what this procedure cannot prove.

`metab --help` is the flag reference for the build you are running.
The [command-line guide](../../reference-cli.md) is the other half: what each mode is
for. Where the two disagree, believe `--help`. Test layering lives in
[end-to-end testing](../../dev-e2e-testing.md).
Acquisition, GitPath wires, and the one-subject rule live in
[repository sources and provider mirrors](../architecture/arch-mirror-acquisition-and-refresh.md).
The HTML-trust invariant lives in
[full-page HTML rendering and an explicit trust model](../specs/done/plan-2026-08-06-html-rendering-and-trust-model.md)
and [SECURITY.md](../../../SECURITY.md).

Validate post-landing stability fixes on top of current `main`. Archive containers
(`mb-380k`) are not part of this release or of this procedure.

## Walk Through This Yourself

An ordered path for one person at a keyboard, about 45 to 60 minutes.
Each part names the numbered steps that hold its commands and full pass and fail
conditions; the lines here are the summary to tick off.
Parts 1 and 2 need no network.
Part 3 reads GitHub, and nothing in it writes there.
Part 4 adds browser-specific rendering, private access and external-plugin checks.
The historical [acceptance record](qa-2026-09-24-v012-alpha-acceptance.md) and the
current release-preparation record name the build and browser each run covered; a pass
on an older build is not relabeled as a new run.

### Part 1: Set Up and Pick the Tip (About 5 Minutes)

1. Select the main or stability-fix commit: [Pins](#pins).
2. Check it out, install, isolate the cache and configuration, and read the help: 0.1 to
   0.3.
3. Check the installation: 0.4.

**Pass:** `HEAD` is the selected `QA_HEAD`, and the required checks for that commit have
all passed. `METABROWSER_CACHE_DIR` names a path that does not exist.
`metab --doctor` reports every plugin OK.

**Fail:** A checkout of any other commit; a check that fails or is still running;
`~/.cache/metabrowser` in use.

### Part 2: The Standard Features on a Plain Folder (About 15 Minutes)

What 0.11.0 did for a folder on disk must still work, in a real browser, with nothing
acquired.

1. Data modes, names that look like URLs, and an unreadable folder: 3.1 to 3.3.
2. The folder in a browser: every numbered check of 3.4, in the light theme and the dark
   one.

**Pass:** Each step’s pass line.
The only differences from 0.11.0 are the ones 3.4 lists under “Changed since 0.11.0”.

**Fail:** Any other difference from 0.11.0 on a folder served without flags; a control
that does nothing when clicked.

### Part 3: GitHub With Your Own Account (About 20 Minutes)

This part needs the network, a Git the floor admits, and a signed-in `gh`
(`gh auth status`). Every request reads.
Run each step on the public repository it names, then repeat steps 1 to 3 with a
repository and a pull request of your own.

1. **A repository URL.** The two `metab` commands of 4.8, and its served check.
   **Pass:** the first clone says on stderr where it goes
   (`cloning … into <scratch cache>`), shows its progress, and ends with a `cloned …`
   line; `acquired:` names the canonical `https://github.com/<owner>/<repo>`; and the
   second command answers from the cache with no clone.
   The served page is headed by the repository’s name, not a commit ID, and says where
   the mirror is kept, as steps 1 and 2 of 5.3 describe.
2. **A file URL with lines.** Serve
   `https://github.com/<owner>/<repo>/blob/<branch>/<path>#L10-L20` the way 4.8 serves
   its `README#L1`, for a file of at least 20 lines.
   **Pass:** the banner’s `Selection:` line names the file and `#L10-L20`, and the page
   opens on that file with lines 10 to 20 highlighted and line 10 in view, as in step 10
   of 5.3.
3. **A pull-request URL.** The command at the end of 5.7, and its steps 1 to 6.
   **Pass:** the page matches the pull request on github.com, including its Files
   changed list.
4. **Switch branch.** On the server from step 1, steps 2 to 5 of 5.10, with a branch and
   a tag the repository already has.
   **Pass:** the page reloads on the chosen ref, on the same file when that revision has
   it.
5. **View on branch from a diff.** The last paragraph of 5.11, on the pull request from
   step 3. **Pass:** each file opens at the pull request’s head its tooltip names, with
   the ref selector naming the pull request.
6. **Offline reopen.** Stop the servers, turn the network off, and run the commands of
   steps 1 and 3 again.
   **Pass:** the same `Revision:` and the same pages.
   The freshness row reads `Refresh failed · fetched …` as a warning, and the
   pull-request page shows its cached record and says the last refresh failed.
   These are rows M05 and M09 of the acceptance record.

**Fail:** A token, a prompt, or `gh` output in any message; a clone on a cache hit; a
page that changes commit without **Switch** or a reload; an offline reopen that refuses
or shows a different revision.

A pull request beside a checkout has its own step:
[4.11](#411-a-pull-request-beside-a-checkout).

### Part 4: What Only a Person Can Check (About 15 Minutes)

1. **Safari and Firefox, as well as Chrome.** Repeat 3.4 and 5.3 in each.
   Look at what a hidden pane cannot show: focus rings while tabbing, the layout at each
   width, what gives way as a mirror’s headings narrow (steps 1 and 2 of 5.3), the HTML
   Preview frame, the print preview, the Shift reveal’s keycaps and strip in checks 13
   and 14 of 3.4, and Back in check 12 of 3.4 and in steps 4 and 6 of 5.11, which each
   browser’s back/forward cache treats differently.
   Check 12 has been measured only in Chrome; `mb-etqi` tracks the other two.
   **Pass:** the same results in all three.
   **Fail:** a check that passes in one browser only.
2. **A private repository your account can read.**
   `metab https://github.com/<owner>/<private-repo>` with the scratch home.
   **Pass:** it is acquired and served like a public one, and no token, scope, or
   account name beyond `gh:<login>` appears in any output.
   Sign out of `gh`, or switch its account, and open it again: the cached content is
   still served, and the refresh reports a typed failure and no prompt.
3. **A repository your account cannot read.** The same command for a private repository
   of another account, or a name that does not exist.
   **Pass:** exit 1 with `not_found_or_private`, the hint to sign in with
   `gh auth login`, and `nothing was published`; the scratch home holds no source for
   it. `tests/golden/cli-github-not-found.txt` holds the exact messages.
   **Fail:** a message that says whether the repository exists, or a prompt.
4. **A third-party plugin against Plugin SDK 0.7,** where you have one: 0.5. Then serve
   a folder with it and click every copy and Load more button it draws.
   **Pass:** each button acts.
   **Fail:** a button that silently does nothing, which is what a control without the
   owner mark does; the `CHANGELOG.md` entry for the break gives the migration.

Steps 2 and 3 are row M10 of the alpha plan’s manual matrix.
Record each outcome for the selected build.
Keep private repository names and contents out of public evidence.

## Pins

Verify the live SHAs before a run.
They move.

The v0.12 stack has landed, and [#268](https://github.com/jlevy/metabrowser/pull/268)
above it. For post-landing QA, fetch and pin `origin/main` before installing anything,
then read the commit’s CI, naming the run’s `databaseId` in the second command:

```shell
git fetch origin main
QA_HEAD="$(git rev-parse origin/main)"
export QA_HEAD
gh run list --repo jlevy/metabrowser --branch main --commit "$QA_HEAD" \
  --json databaseId,workflowName,status,conclusion,url
gh run view <databaseId> --repo jlevy/metabrowser \
  --json jobs --jq '.jobs[] | [.name, .conclusion] | @tsv'
```

**Pass:** The commit has a CI run, and every job in it has completed successfully.
A commit with no run yet, a pending check, or a failed dependency audit is an
outstanding gate, even when the product tests pass.
Record the commit and the run URLs with the QA results.

To test a branch candidate instead, such as a proposed stability fix, pin the reviewed
head of its pull request explicitly, and record the pull request and its check results:

```shell
: "${QA_PR:?Set QA_PR to the pull request under test}"
QA_HEAD="$(gh pr view "$QA_PR" --repo jlevy/metabrowser --json headRefOid --jq .headRefOid)"
export QA_HEAD
gh pr checks "$QA_PR" --repo jlevy/metabrowser
```

Do not silently move the checkout during a QA run.

The [review ledger](../reviews/review-2026-10-01-v012-stack-review-ledger.md) records
the original stack and its review limits.
Its GitHub stack is [#218](https://github.com/jlevy/metabrowser/stack/218). The
reference branch `reference/v012-hosted-review` is not a release candidate.
The separate page-connection fix [#262](https://github.com/jlevy/metabrowser/pull/262)
was superseded by #268 and closed unmerged, so there is nothing of it to test apart from
`main`.

After the checkout of 0.1, confirm the merge ancestry of the selected commit: it holds
the HTML trust work, the landing through #268, and current `main`.

```shell
git fetch origin main
git merge-base --is-ancestor fd65812ba911e7fa0f6b5967d9240556c8c01c54 HEAD; echo "exit:$?"
git merge-base --is-ancestor 0b016e4b024445668b2c21a385d797701e311c23 HEAD; echo "exit:$?"
git merge-base --is-ancestor origin/main HEAD; echo "exit:$?"
```

Each must print `exit:0`. If only the last prints `exit:1`, `main` has moved since you
pinned it, or a branch candidate has not merged it: pin again or update the candidate
before going on. Run all checks on this same selected commit.

## Constraints That Are Part of the Product

- **Isolate `METABROWSER_CACHE_DIR`.** Every acquire or refuse step in this runbook uses
  a scratch home. A refuse that creates `~/.cache/metabrowser` is a failure.
  Discard any home an earlier v0.12 development build wrote: its records are not
  migrated, and every `file://` mode refuses it with one message that says to move the
  cache directory aside or set `METABROWSER_CACHE_DIR` to a different directory.
- **Git acquisition floor.** Acquisition requires Git **2.43.7** or a patched release on
  a newer track (see `ACQUISITION_PATCHED_TRACKS` in `src/metabrowser/git/process.py`
  and `tests/fixtures/repository-cache/git-version-gates.json`). Ubuntu’s
  `git version 2.43.0` is below the floor: it must refuse acquire and **must not create
  the cache directory**. Do not weaken the floor to make a local run pass.
- **ssh stays closed.** It is not acquired and not opened.
- **`file://` and `https://` are the origins acquired**, including GitHub web URLs,
  which the GitHub reducer rewrites to `https://github.com/<owner>/<repo>`. A bare
  filesystem path is never rewritten into a clone URL. Only the steps that say so use
  the network: 4.8, the live halves of 4.10, 5.7, and 5.11, the live tier of 1.2, and
  Parts 3 and 4 of the walk-through.
- **Nothing binds a port** on `--no-serve`, `--show`, `--api`, or `--check-api`.
  “Serving” in the output is a failure on those modes.
- **A served pin is always untrusted.** `metab file://…` or `metab https://…` with no
  mode flag acquires or reuses the store and serves the commit its URL selects; ssh
  refuses. Serving a **local filesystem** root (v0.10) is a different product and is in
  scope for the regression steps below.
- **Acquisition and refresh are separate from cached reads.** Opening an unacquired
  source URL can acquire its Git store, and PR startup can fetch missing metadata and
  required Git head/ref data, including when the store already exists.
  After URL selection resolves, cache-only GETs and ordinary reads do not fetch or
  implicitly repair missing Git objects.
  Server background refresh and explicit source or GitHub refresh actions can fetch,
  including when an explicit refresh route is called through `--api`.
- **Investigate every test failure.** Watch-backend and overlay-dependent failures
  require a recorded cause and comparable CI evidence.
  Do not regenerate goldens to conceal a host difference or count a failed local
  `make verify` as passed.

## Related Documentation

- [Using the command line](../../reference-cli.md)
- [End-to-end testing](../../dev-e2e-testing.md)
- [Development](../../dev-workflow.md)
- [Repository library and open from a Git URL](../specs/active/plan-2026-08-11-open-repo-from-git-url.md)
- [CLI-first delivery map](../specs/done/plan-2026-08-28-cli-first-delivery-map.md)
- [Views, models, and routes](../architecture/arch-views-models-routes.md)

## Phase 0: Setup

### 0.1 Checkout and install

```shell
# The selected main or stability-fix commit, from Pins.
: "${QA_HEAD:?Set QA_HEAD as Pins shows}"
QA_CHECKOUT_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-checkout.XXXXXX")"
git fetch origin "$QA_HEAD"
git worktree add --detach "$QA_CHECKOUT_ROOT/checkout" "$QA_HEAD"
cd "$QA_CHECKOUT_ROOT/checkout"
git rev-parse HEAD
make install
```

**Pass:** `HEAD` matches `QA_HEAD`. `make install` uses the locked uv Python environment
and npm toolchain (`uv --config-file uv.toml sync --locked` and `npm ci` via Make).
Do not activate `.venv` or invoke raw `python` / `pip`.

**Fail:** A different tip with no note; a second environment manager; a contaminated
`uv.lock`.

### 0.2 Isolate cache and configuration

```shell
git version
REPO="$(pwd)"
FILE_URL="file://${REPO}"
QA_HOME="${TMPDIR:-/tmp}/mb-qa-home.$$"
# Do not mkdir. A refuse must leave this path absent.
export METABROWSER_CACHE_DIR="${QA_HOME}"
export METABROWSER_CONFIG_DIR="${QA_HOME}-config"
export REPO FILE_URL
printf 'git=%s\nrepo=%s\nfile_url=%s\nhome=%s\n' "$(git version)" "${REPO}" "${FILE_URL}" "${METABROWSER_CACHE_DIR}"
test ! -e "${METABROWSER_CACHE_DIR}"
```

`FILE_URL` must be `file://` plus an absolute POSIX path (three slashes after the scheme
when the path is `/…`).

**Pass:** `METABROWSER_CACHE_DIR` is a path that does not exist yet.
`git version` is recorded.
The floor is **not** changed when the installed Git is `2.43.0`.

**Fail:** Using `~/.cache/metabrowser`. Creating the home with `mkdir` or `mktemp -d`
before the refuse steps (that hid a write-on-refuse hole).
Rewriting a below-floor Git to “make acquire work.”

### 0.3 Confirm the live CLI surface

```shell
uv --config-file uv.toml run --frozen metab --help
```

**Pass:** Help lists `--no-serve`, `--show`, `--api`, `--walk`, `--check-api`,
`--cache-dir`, and `--config-dir`. `--no-serve` is described as acquiring a `file://` or
`https://` Git source, or a GitHub web URL, without starting a server.

**Fail:** Missing `--no-serve`, or help that claims ssh acquire or serve.

### 0.4 Check the installation

`--doctor` validates every discovered plugin and the cache record schemas the package
ships.

```shell
uv --config-file uv.toml run --frozen metab --doctor; echo "exit:$?"
uv --config-file uv.toml run --frozen metab --doctor --json; echo "exit:$?"
uv --config-file uv.toml run --frozen metab --plugins
```

**Pass:** Exit 0 both times.
The first prints `metab --doctor: <N> plugin(s) OK`, where N is the number of rows
`--plugins` lists, all of them `builtin`. The JSON answer has `"ok": true` and an empty
`problems` list.

Then damage one schema in this throwaway checkout and ask again:

```shell
SCHEMA=src/metabrowser/data/cache-format/schemas/cache-layout-v1.schema.yaml
sed -i.bak 's/created_by/created_with/' "${SCHEMA}"
uv --config-file uv.toml run --frozen metab --doctor; echo "exit:$?"
mv "${SCHEMA}.bak" "${SCHEMA}"
git status --short
uv --config-file uv.toml run --frozen metab --doctor; echo "exit:$?"
```

**Pass:** The damaged run exits 1 and names the problem on stderr: a
`cache record contracts:` line, and
`cache record schema 'cache-layout-v1.schema.yaml' does not match its model`. After the
schema is put back, `git status --short` prints nothing and `--doctor` is healthy again.
`tests/test_plugins_cli.py` asserts the same on a copy of the schemas.

**Fail:** `OK` printed with a damaged schema; exit 0; a traceback.

### 0.5 A plugin from outside the repository

The documentation’s `hello` example stands in here for a third-party plugin, to show
what one left at an older SDK version gets.

```shell
QA_PLUGINS="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-plugins.XXXXXX")"
mkdir "${QA_PLUGINS}/hello"
cat > "${QA_PLUGINS}/hello/manifest.toml" <<'EOF'
[plugin]
name = "hello"
display_name = "Hello"
version = "0.1.0"
sdk_version = "0.6"

[[kind]]
id = "hello-document"
match = { ext = ".md", frontmatter_has_key = "hello" }
priority = 100

[[view]]
kind = "hello-document"
id = "card"
label = "Hello"
default = true
EOF
cat > "${QA_PLUGINS}/hello/index.js" <<'EOF'
(function () {
  const mb = window.metabrowser;

  mb.registerView("hello-document", "card", {
    render(container, ctx) {
      container.innerHTML = mb.render(
        '<section class="mb-plugin-hello">Hello, {{frontmatter.hello}}!</section>',
        ctx,
      );
    },
  });
})();
EOF
uv --config-file uv.toml run --frozen metab --doctor --plugins-dir "${QA_PLUGINS}"; echo "exit:$?"
sed -i.bak 's/sdk_version = "0.6"/sdk_version = "0.7"/' "${QA_PLUGINS}/hello/manifest.toml"
rm "${QA_PLUGINS}/hello/manifest.toml.bak"
uv --config-file uv.toml run --frozen metab --doctor --plugins-dir "${QA_PLUGINS}"; echo "exit:$?"
```

**Pass:** The first run exits 1 and says
`plugin 'hello' targets browser SDK '0.6', but this Metabrowser provides '0.7'`. The
second exits 0 and counts one plugin more than 0.4 did.
For a plugin of your own, point `--plugins-dir` at its parent directory instead.

**Fail:** A manifest at `0.6` accepted; a problem reported for a manifest at `0.7`.

The version is a gate, not a migration: a plugin that wrote copy or Load more markup by
hand must also stamp those controls, as the `CHANGELOG.md` entry for Plugin SDK 0.7
says. Part 4 of the walk-through checks that in a browser.

## Phase 1: Automated Tests

### 1.1 The focused selection

In the default tier these tests substitute the acquisition floor where a real acquire is
needed (`_allow_installed_git` in `tests/test_cache_acquire.py`), so they pass on any
Git, including one below the floor.
That is deliberate. The `admitted-git` CI job, and `make test-admitted-git` locally, run
them with nothing substituted on each Git release that job builds; 1.2 lists the tiers.
The manual acquire steps in Phase 4 are unpatched too, and refuse on a Git below the
floor. A missing Node or Git stops the run with one message instead of skipping
(`tests/required_tools.py`).

```shell
uv --config-file uv.toml run --frozen pytest -rs \
  tests/test_cli_git_pin_golden.py \
  tests/test_cli_acquire.py \
  tests/test_cli_cache_acquire_golden.py \
  tests/test_cli_cache_recovery_golden.py \
  tests/test_cli_no_serve_surface.py \
  tests/test_cli_github_url_golden.py \
  tests/test_github_url_reducer.py \
  tests/test_github_credentials.py \
  tests/test_github_provider.py \
  tests/test_cache_resolve.py \
  tests/test_cache_origin.py \
  tests/test_acquire_stall_and_hangup.py \
  tests/test_cache_acquire.py \
  tests/test_cache_urls.py \
  tests/test_cache_layout.py \
  tests/test_cache_routes.py \
  tests/test_git_process.py \
  tests/test_git_tree_source.py \
  tests/test_source_session.py \
  tests/test_cli_show_mode.py \
  tests/test_cli_api_mode.py \
  tests/test_serve_pin.py \
  tests/test_cache_update.py \
  tests/test_source_refresh.py \
  tests/test_cli_git_refresh_golden.py \
  tests/test_refresh_signals.py \
  tests/test_source_freshness_session.py \
  tests/test_source_refs.py \
  tests/test_source_ref_selector_session.py \
  tests/test_source_kind_session.py
```

**Pass:** Every selected test passed, or was skipped for a reason that `-rs` prints and
[End-to-End Testing](../../dev-e2e-testing.md#skips) lists for a developer machine: on a
Mac, `the macOS filesystem rejects undecodable byte names`; below the floor,
`needs a Git the acquisition floor admits`. `tests/test_cli_git_pin_golden.py` pins the
`cli-git-pin-*.txt` transcripts, one per scenario, against a multi-entry `file://`
origin with nested directories, Markdown, JSON, JSONL, an image, a binary, an oversized
blob, a symlink, an executable, a gitlink, and names containing a newline, a tab, and a
byte that is not UTF-8. They record `--show` kinds and routes, index counts, `/api/tree`
nesting with its lazy sentinel past `depth`, name order in `/api/tree` against blob
order in `/api/catalog`, file content on `g1-` wires, and the 400, 404, 409, and 416
refusals.
Nothing in those goldens prints `Serving`. `tests/test_serve_pin.py` runs serve
mode in-process with only uvicorn and the port search patched, then drives the real
application lifespan and routes over HTTP: the banner golden `serve-pin-banner.txt`, the
forced profile, a fresh pin per start and a clean close at shutdown, tree, file, raw and
its sandbox headers, history, commit detail and comparison, and a populated-cache
isolation sweep over every registered GET route.
`tests/test_cache_update.py` refreshes real stores from real origins: new commits, a
force-push that keeps the old commit readable, a deleted branch pruned by name and
readable by ID, a fetch lock another process holds, stale lock files, a fetch cancelled
mid-transfer, a removed origin, and on a case-insensitive filesystem a ref the fetch
folded into its case twin, which is put back and reported as `ref_case_collision`.
`tests/test_refresh_signals.py` runs the real command and interrupts a refresh
mid-fetch: Ctrl-C or a terminal hangup leaves no Git running and the fetch lock free,
and a killed server’s Git keeps the lock until it exits; it needs an admitted Git and
skips below the floor.
`tests/test_source_refresh.py` drives the served routes over HTTP, including the
newer-revision offer and switch, joined refreshes, refresh on open, shutdown
cancellation, and the cross-origin, form, and GET refusals.
`cli-git-refresh.txt` and `cli-ui-source-freshness.tryscript.md` pin the refresh and
switch transcripts and the browser’s freshness session.
`tests/test_source_refs.py` lists a real mirror’s branches and tags through
`/api/source/refs` and checks the address a switch keeps; the ref selector’s browserless
session and `cli-ui-source-ref-selector.tryscript.md` replay responses recorded from a
real mirror.

**Fail:** A failed assertion, a 500-shaped CLI envelope, or a golden update performed
without an intended product change.

This selection does not cover watcher/overlay behavior.
The complete `make verify` gate still applies.
Diagnose any failure before attributing it to the environment and record unresolved
failures as failures.

### 1.2 The test tiers

`make test` is the default tier, and three outer tiers hold what it cannot run on every
machine. [End-to-End Testing](../../dev-e2e-testing.md#test-tiers) defines them; this is
what each needs from the machine you are on.

| Command | Needs | Touches the network |
| --- | --- | --- |
| `make test` | Node and Git on `PATH` | No |
| `make test-admitted-git` | A Git the acquisition floor admits; below it the tests skip, and in CI that skip is a failure | No |
| `make test-macos` | macOS, with the checkout on a case-insensitive volume | No |
| `make test-live-github` | The network, a Git the floor admits, and `gh` signed in to github.com | Yes, read-only: anonymous clones of public repositories and `gh` reads of public pull requests. Nothing is written to GitHub |

Run the two that CI never runs, on a Mac, before a release:

```shell
make test-macos
make test-live-github
```

**Pass:** Each exits 0. `make test-macos` reports no skips: a skip of one of its tests
is a failure there, so it cannot pass on a machine that cannot run them.
In the live tier a test may skip only for what github.com holds that day; the skips’
reasons, printed by `-rs`, are `has no branch with a slash today` and
`has no open pull request today`.

**Fail:** Any failed test; any other skip in the live tier; a tier that selects no test.

In CI, `make test` runs with strict skips: a skip that belongs to no tier fails the job
(`tests/suite_gates.py`).

### 1.3 Regenerating the goldens changes nothing

`make golden-update` rewrites every recording and transcript in dependency order and
fails if a test it needed was skipped; see
[End-to-End Testing](../../dev-e2e-testing.md#one-harness-and-one-update-command).
On a tree with no intended change it must be a no-op:

```shell
git status --short
make golden-update; echo "exit:$?"
git status --short
```

**Pass:** `exit:0`, and both `git status --short` listings are empty.

**Fail:** A file listed after the run, or a non-zero exit.
The run takes several minutes on a quiet machine and several times longer on a loaded
one. Tryscript gives each command 30 seconds, so a timeout under heavy load says the
machine was busy; run it again when it is quiet before calling the goldens changed.

Regenerate the goldens for real only after an intended change, and read the diff.

### 1.4 The startup-script budget

`make lint-check` holds what a folder’s page fetches before it can paint a tree to the
budget in `explorations/performance-loop/performance-budgets.toml`. The check alone:

```shell
uv --config-file uv.toml run --frozen python -m devtools.check_startup_scripts; echo "exit:$?"
```

**Pass:** `exit:0`, and the first line reports the requests and kilobytes transferred as
within their budgets.
Two more lines report the page of a pull-request address and of a pinned revision, which
carry one script more and are not gated.

**Fail:** A non-zero exit; a total over the budget; a script reported as requested by
another script before the page is ready.

Then the whole gate, which also runs the parity, golden, and Markdown format checks:

```shell
make lint-check
```

**Pass:** Exit 0.

### 1.5 The size of the suite

```shell
make test-report
make test-report REFS="origin/main ."
```

**Pass:** The first prints test files, lines, and test functions by area, then totals
for `tests/dom`, the goldens, the fixtures, and the tryscript commands.
The second prints the same for `main` and the working tree side by side, with the
change.
[Measuring the Suite](../../dev-e2e-testing.md#measuring-the-suite) says how each
number is taken and how to add run times from a CI job log.

**Fail:** A non-zero exit, or a tryscript command count that differs from the `passed`
count tryscript prints at the end of `make test`.

## Phase 2: Classify and Refuse (No Acquire)

These steps must run even when Git is below the floor.
After each refuse, the scratch home must still be absent.

```shell
test ! -e "${METABROWSER_CACHE_DIR}"
```

### 2.1 ssh is not acquired

```shell
uv --config-file uv.toml run --frozen metab \
  'ssh://git@example.com/owner/repo.git' --no-serve; echo "exit:$?"
uv --config-file uv.toml run --frozen metab \
  'ssh://git@example.com/owner/repo.git' --api /api/cache/layout; echo "exit:$?"
```

**Pass:** Non-zero exit.
stderr contains `ssh Git sources are not acquired yet`. No `acquired:`. No `Serving`.
`test ! -e "${METABROWSER_CACHE_DIR}"` still holds.

**Fail:** Acquire proceeds; home is created; a 500; a wrong transport in the message
(for example “not served” on `--no-serve`).

### 2.2 ssh is not opened as a pin

```shell
uv --config-file uv.toml run --frozen metab \
  'ssh://git@example.com/owner/repo.git' --show README.md; echo "exit:$?"
uv --config-file uv.toml run --frozen metab \
  'ssh://git@example.com/owner/repo.git' --api /api/tree; echo "exit:$?"
```

**Pass:** Non-zero exit.
`--show` says `ssh Git sources are not opened yet`. `--api /api/tree` says
`ssh Git sources are not served yet`. `${METABROWSER_CACHE_DIR}` is still absent.

**Fail:** Home created; pin attached; message claims the source was acquired.

### 2.2a GitHub URL shapes that are refused

```shell
for url in \
  'https://github.com/octo/demo/issues/5' \
  'http://github.com/octo/demo' \
  'https://github.com/settings/profile' \
  'https://ghp_example@github.com/octo/demo' \
  'https://github.com/octo/demo/pull/0'; do
  uv --config-file uv.toml run --frozen metab "$url" --no-serve; echo "exit:$?"
done
test ! -e "${METABROWSER_CACHE_DIR}"
```

**Pass:** Each exits 1 with `invalid ROOT (<reason>): <message>`:
`unsupported_github_url` offering `https://github.com/octo/demo`, `insecure_http`,
`reserved_owner`, `credentials_in_url`, and `invalid_pull_request`. No message repeats
`ghp_example`. The home is still absent.
`tests/golden/cli-github-urls.tryscript.md` pins what these and the other refusals
print, and `tests/test_github_url_reducer.py` holds the full set of shapes.

**Fail:** A refused URL reaches Git or the network; a token echoed; the home created.

### 2.3 ssh is not served; `--walk` and `--allow-edits` refuse a pin

```shell
uv --config-file uv.toml run --frozen metab \
  'ssh://git@example.com/owner/repo.git' --no-open; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --walk; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-open --allow-edits; echo "exit:$?"
```

**Pass:** Non-zero exit.
ssh serve: `ssh Git sources are not served yet` and “ssh stays closed.”
Walk: `--walk runs the filesystem inventory walker` and names
`--api '/api/tree?depth=N'`. `--allow-edits`:
`--allow-edits is not available on an acquired Git source`. Nothing listens.
`${METABROWSER_CACHE_DIR}` is still absent.

**Fail:** A server banner, a bound port, a walk dump, or a created home.

### 2.4 Below-floor Git refuses acquire without creating the home

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-serve; echo "exit:$?"
test ! -e "${METABROWSER_CACHE_DIR}"
```

On Git **2.43.7+** (or a patched newer track) this command is Phase 4, not a refuse.
On Git **2.43.0** (ubuntu default):

**Pass:** Non-zero exit.
stderr contains `unsupported Git version` and names the detected line plus the required
floor (`2.43.7` / patched tracks).
No `acquired:`. The `METABROWSER_CACHE_DIR` path is still absent.
This is a **known environment limit**, not a product bug, and not a reason to lower the
floor.

Repeat once with an empty directory already at `METABROWSER_CACHE_DIR` (the `mktemp -d`
case). The refusal must leave the cache empty and the configuration directory absent.
Remove only that empty scratch directory with `rmdir "${METABROWSER_CACHE_DIR}"` and
confirm `test ! -e "${METABROWSER_CACHE_DIR}"` before continuing.
If it is not empty, record the failure instead of deleting its contents.

The pin modes acquire through the same mapper, so repeat the refusal through them:

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show README.md; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api '/api/tree?depth=1'; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --check-api; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-open; echo "exit:$?"
test ! -e "${METABROWSER_CACHE_DIR}"
```

**Pass:** The same one-line `unsupported Git version` error as `--no-serve`, with no
Python traceback and no staging or home path.
Serve prints no banner and binds nothing.

**Fail:** Home created on refuse; an empty existing directory written into an `f01`
skeleton; a 500; acquire succeeds on 2.43.0; the error omits the version fact; a pin
mode prints a traceback or a different message than `--no-serve`.

## Phase 3: A Folder on Disk Still Works

These steps use a **local path**, not `file://`. Nothing is acquired, and the folder is
trusted: it is what 0.11.0 served.
3.1 to 3.3 are data modes, so nothing binds a port; 3.4 serves the folder to a browser.

### 3.1 Data modes on this repository

```shell
uv --config-file uv.toml run --frozen metab . --show README.md
uv --config-file uv.toml run --frozen metab . --show AGENTS.md
uv --config-file uv.toml run --frozen metab . --show docs/dev-workflow.md
uv --config-file uv.toml run --frozen metab . --show src/metabrowser/cli/main.py
uv --config-file uv.toml run --frozen metab . --api /api/cache/layout
```

**Pass:**

- Each `--show` prints `show:`, `route: /view/…`, a `kind`, `views`, and `model:` with
  no `Serving`.
- `README.md` and `AGENTS.md` are markdown (rendered + source).
- `docs/dev-workflow.md` is markdown.
- `src/metabrowser/cli/main.py` is source.
- `/api/cache/layout` is HTTP 200. If the scratch home was never created, the envelope
  reports the home as `absent` and does **not** create `CACHEDIR.TAG`.
- Exit 0 on 2xx `--api`; the body is a JSON envelope, not a traceback.

**Fail:** HTTP 500; “is not a selection the browser can open”; a GitPath `g1-` wire on a
filesystem `--show` (filesystem identity is the inventory path, not the Git wire); cache
layout creating the home; `Serving` in the output.

Optional filesystem walk (large tree; not required for the pin lane):

```shell
uv --config-file uv.toml run --frozen metab . --walk --max-depth 1
```

A filename with a backslash (POSIX only) lists and opens instead of failing the index:

```shell
QA_BS="$(mktemp -d)" && printf 'x\n' > "$QA_BS/a\\b.txt"
uv --config-file uv.toml run --frozen metab "$QA_BS" --api /api/tree
uv --config-file uv.toml run --frozen metab "$QA_BS" --api '/api/file?path=a%255Cb.txt'
rm -r "$QA_BS"
```

**Pass:** both are HTTP 200; the tree lists `"path": "a%5Cb.txt"`, and in a served
browser the row reads `a\b.txt` and opens at `/view/a%5Cb.txt`. **Fail:** HTTP 500 or
`dirty path must be a canonical POSIX-relative path`.

### 3.2 A folder whose name looks like a URL

An argument that names an existing path is that path, whatever it resembles.
The one exception is an argument that starts with `scheme://`, which is always a source.
The last two commands use an issues address because it is refused before any network
request, which shows how the argument was read.

```shell
QA_NAMES="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-names.XXXXXX")"
mkdir -p "${QA_NAMES}/file:notes" "${QA_NAMES}/a::b" \
  "${QA_NAMES}/https:/github.com/octo/demo/issues/5"
printf '# Notes\n' > "${QA_NAMES}/file:notes/README.md"
printf '# Colons\n' > "${QA_NAMES}/a::b/README.md"
printf 'local\n' > "${QA_NAMES}/https:/github.com/octo/demo/issues/5/local.txt"
(
  cd "${QA_NAMES}"
  metab() { uv --config-file "${REPO}/uv.toml" run --frozen --project "${REPO}" metab "$@"; }
  metab file:notes --show README.md; echo "exit:$?"
  metab a::b --walk; echo "exit:$?"
  metab 'https://github.com/octo/demo/issues/5' --walk; echo "exit:$?"
  metab 'https:/github.com/octo/demo/issues/5' --walk; echo "exit:$?"
)
test ! -e "${METABROWSER_CACHE_DIR}"
```

**Pass:** The first two exit 0: `file:notes` shows `README.md` as `kind: markdown` at
`/view/README.md`, and `a::b` walks one file.
The `https://` spelling exits 1 with `invalid ROOT (unsupported_github_url)` and offers
`https://github.com/octo/demo`, although a folder of that name exists.
The one-slash spelling exits 0 and walks that folder, listing `local.txt`. The home is
still absent.

**Fail:** `file:notes` or `a::b` refused as a malformed source; the `https://` argument
served as the folder; the home created.

### 3.3 An unreadable folder, and an empty argument

```shell
mkdir "${QA_NAMES}/locked" && printf 'x\n' > "${QA_NAMES}/locked/a.txt"
chmod 000 "${QA_NAMES}/locked"
uv --config-file uv.toml run --frozen metab "${QA_NAMES}/locked" --walk; echo "exit:$?"
uv --config-file uv.toml run --frozen metab "${QA_NAMES}/locked" --no-open --port 8791; echo "exit:$?"
chmod 700 "${QA_NAMES}/locked"
uv --config-file uv.toml run --frozen metab "" --walk; echo "exit:$?"
```

**Pass:** Both commands on the locked folder exit 2 with a usage error that ends
`is not readable.`, and the second prints no `Serving` line.
The empty argument exits 1 with `invalid ROOT (empty)`. This step means nothing when run
as root, which no mode denies.

**Fail:** The locked folder walked or served as an empty tree with exit 0; a traceback.

### 3.4 The folder in a browser

Build a small folder that has one of each kind of file, with a Git history, and serve
it. Keep this terminal open.

```shell
QA_PLAIN="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-plain.XXXXXX")"
cp -R tests/manual-fixtures/. "${QA_PLAIN}/"
cp docs/project/qa/qa-2026-09-19-v012-repository-library.md "${QA_PLAIN}/guide.md"
cp images/metabrowser-overview.jpg "${QA_PLAIN}/photo.jpg"
printf '<!doctype html>\n<title>Page</title>\n<h1>Hello</h1>\n<script>document.querySelector("h1").textContent = "Hello from the script"</script>\n' > "${QA_PLAIN}/page.html"
awk 'BEGIN { for (i = 1; i <= 40000; i++) printf "line %06d: the quick brown fox jumps over the lazy dog, again and again\n", i }' > "${QA_PLAIN}/long.txt"
git -C "${QA_PLAIN}" init -q -b main
git -C "${QA_PLAIN}" add -A
git -C "${QA_PLAIN}" -c user.name=QA -c user.email=qa@example.invalid commit -q -m "QA first commit"
uv --config-file uv.toml run --frozen metab "${QA_PLAIN}" --no-open --port 8792
```

The banner prints `Serving <folder> at http://127.0.0.1:8792/view/` and a `Plugins:`
line. Open that address with the browser’s developer tools open.

1. **Markdown and its contents list.** Open `guide.md` in a window about 1,700 pixels
   wide. It renders as a document, with **Document** and **Source** tabs and a
   **Contents** list beside it.
   Narrow the window to about 1,000 pixels: the list folds away.
   Scroll to the end of the document: a table-of-contents button stays at the trailing
   edge of the pane. Click it: the Contents drawer opens over the pane, not over the file
   tree. Click an entry: the document scrolls to that heading, the address gains its
   fragment, and the drawer closes.
   Open it again and click outside it: it closes.

2. **Source, line numbers, and anchors.** Open `example.py` with `#L3-L5` added to its
   address: line numbers run beside the code and lines 3 to 5 are highlighted.
   Click line number 8: the address ends `#L8`, and Back leaves the file rather than
   returning to `#L3-L5`. Shift-click line number 10: `#L8-L10`. The line numbers now
   have the keyboard focus: Down gives `#L11`, Shift+Down `#L11-L12`, Home `#L1`, and
   End `#L12`, the last line.
   Edit the address to end `#L99999`: no line is highlighted, and a notice reads
   `Line 99,999 is past the end of this file, which has 12 lines.`

3. **Markdown source.** Open `overview.md` with `#L3-L5` added, then with `?plain=1` and
   no anchor. Both open the **Source** tab instead of the document, and the first
   highlights lines 3 to 5.

4. **JSON.** `record.json` opens on **Tree**, with a **Source** tab.
   Click the `metrics` row: its two entries fold into one line, and a second click
   unfolds them. The **Source** tab shows the file with line numbers.

5. **Copy.** On `record.json`, click the copy button at the top right of the tree: its
   tooltip reads `Copied!`, and pasting gives the record as YAML. Hover the file name in
   the header and click the copy button beside it: pasting gives `record.json`.

6. **Images.** `photo.jpg` and `status.svg` each open as an image, scaled to fit the
   pane.

7. **HTML preview.** `page.html` opens on **Preview**, with a **Source** tab and an
   **Open as full page** link.
   The preview reads **Hello from the script**: the page’s own script ran inside the
   sandboxed frame, which a trusted folder allows.
   6.2 checks that `--untrusted` withdraws the preview.

8. **Load more.** `long.txt` opens with `Partial file. Showing 2.0 MB of 2.8 MB.` and a
   **Load more** button above and below the text.
   Click one: both notices go, the line numbers run to 40,000, and the text continues at
   the next line without repeating.

9. **Print.** On `overview.md`, click the printer button in the file header.
   The browser’s print dialog opens, and its preview shows the document alone: no file
   tree, header, tabs, or buttons.
   Cancel it.

10. **The Git panel after a commit.** Select the **Commits** tab beside **Files**: the
    history is one commit, `QA first commit`. From a second terminal:

    ```shell
    printf '\nA second line.\n' >> "${QA_PLAIN}/overview.md"
    git -C "${QA_PLAIN}" -c user.name=QA -c user.email=qa@example.invalid commit -q -am "QA second commit"
    ```

    The list does not change by itself.
    Select **Files** and then **Commits** again: `QA second commit` is first, carrying
    the `main` label. Click it: the address becomes `/commit/<id>`, and the pane shows
    the subject, the short commit ID, `1 M file`, `+2 −0 lines`, and the diff of
    `overview.md` in **Split**, with a **Unified** switch.
    The file bar has no View file control, because a folder has no file at a commit to
    open. Reload: the same commit opens.

11. **Themes.** Open the menu on the gear button at the top of the navigation pane and
    choose the dark theme, then the light one.
    Repeat checks 1, 2, 4, and 10 in each.

12. **Repeated page loads.** Type or paste ten of these files’ addresses, one after
    another, into one tab: each page is ready about at once, and the network panel shows
    no request waiting for a connection.
    Set a type filter on the tree, type another address, and go Back: the tree is still
    filtered, and where the browser restored the page from its back/forward cache, the
    network panel shows one new `/api/events` request.
    On 0.11.0 the sixth page waited for a connection, for up to about a minute, because
    each page kept for Back held its event stream open (`mb-tdmd`, closed).
    The fix is #268’s, and the landing gate measured it in stock Chrome (`mb-2g6f`).
    Back in Safari and Firefox is unmeasured; `mb-etqi` tracks it, in Part 4 of the
    walk-through.

13. **The Shift key reveal, and its three provisional numbers.** With focus on a tree
    row, hold Shift alone: after about a fifth of a second a keycap appears on the Files
    tab (`F`), the Commits tab (`H`), the view tabs of the open file, and the header’s
    Up (`U`), Group by shows `1`, and the stand-ins beside the drawer’s chevron show `2`
    (Modified within) and `3` (File type).
    The header’s Copy has no keycap.
    The strip lists Help, Quick Search, the tabs, and Up.
    Release Shift: all of them go.
    Type `?`, a capital, and Shift+`↑` at your normal speed: no keycap flashes.
    Hold Shift and press `H`: Commits opens with its first row focused, and the keycaps
    follow; press `F`: Group by and the filters get `1`, `2`, and `3` back.
    Click while holding Shift, or scroll: the keycaps go.
    Check 14 looks at how they are drawn.

    Two constants are set by hand, not yet by measurement, and a third from Chrome’s
    rows alone; this check measures all three.
    Paste each snippet into the developer tools console, in Chrome and then Safari, and
    note the largest number it logs.

    - `REVEAL_HOLD_MS` in `static/key-reveal.js`, now 200. Paste
      `let s; addEventListener("keydown", (e) => { if (e.key === "Shift") s = e.timeStamp; else if (s !== undefined) { console.log(e.key, Math.round(e.timeStamp - s)); s = undefined; } }, true);`
      then type `?`, capitals, and Shift+`↑` twenty times each at your normal speed.
      The constant should be the smallest round number above every gap logged.
    - `REVEAL_POINTER_SLOP_PX` in `static/key-reveal.js`, now 4. Paste
      `let o; addEventListener("pointermove", (e) => { o ??= [e.clientX, e.clientY]; console.log(Math.round(Math.hypot(e.clientX - o[0], e.clientY - o[1]))); }, true);`
      then rest a hand on the mouse for five seconds, reload, and do the same on a
      trackpad. The constant should be just above the largest drift logged.
    - `REVEAL_STRIP_MAX_ITEMS` in `static/keyboard-help.js`, now 7. Drag the navigation
      pane to its narrowest, open a file of a mirror’s pin, hold Shift at 100% and 200%
      zoom, and count the rows the revealed strip takes.
      The cap should be the most items that keep the strip within the panel’s bottom
      quarter at 100% zoom.
      Headless Chrome 152 measured them beside the constant: at the 180px minimum, five
      to seven items take four rows, 135px, which is 21% of the panel in a 1280 by 800
      window at 100% zoom, and all eight take five, 167px, which is 27%. So the strip
      lists seven, and Branch, the eighth, stays in Help.
      At 200% zoom even two items cover 31% of the panel, so no cap meets the rule
      there; the strip shows only while Shift is held, so the cap targets 100% zoom.
      Record Safari’s rows beside the constant.

    Record each measurement beside its constant.

14. **How the Shift reveal is drawn.** Open `overview.md` in the light theme, with focus
    on its tree row, and hold Shift alone.
    - Each keycap is a small yellow key with a deeper yellow border and dark text.
      A tab’s keycap sits inside the tab at its end, centered top to bottom, over the
      label’s last letter, which still reads through it.
      In the file’s view header, the Up keycap sits over the Up button at the start of
      the eyebrow. It covers no text outside its own control: the address, the mirror
      note, the file name, and the size read in full.
      (In 0.12, Up’s control for a file was its folder’s crumb; at the root, the `/`
      crumb, whose keycap reached back over the dimmed root name.)
      No keycap is cut off, and nothing beside one moves.
    - The Copy path button, which shows only on hover and has no key, stays hidden while
      Shift is held with the pointer away from the header.
    - Each keycap fades in and grows slightly into place over about a fifth of a second
      (`--motion-reveal`, 180 ms), and the strip fades in with them.
    - The strip at the bottom of the navigation pane turns the same yellow with dark
      text, its keycaps outlined in the deeper yellow, and grows upward over the tree.
      The tree neither moves nor scrolls.
    - Release Shift: the keycaps, the strip, and the yellow go at once, with no fade.

    Repeat in the dark theme, where the yellow is olive and the text light, and
    everything reads as clearly.
    Open a folder and hold Shift: the Up keycap sits over the Up button, and the path
    after it reads in full.
    Open a commit from **Commits** and hold Shift: the copy icon beside the short commit
    ID has no keycap, and the author’s name after it reads in full.
    Repeat each theme at 200% zoom, with the navigation pane dragged to its narrowest,
    and in a window about 480 pixels wide, where a tab cut off by the window’s edge
    takes its keycap with it.
    Then turn on the system’s Reduce motion setting and hold Shift: the keycaps and the
    strip appear at once, with no fade or grow, and still go at once on release.

    Headless Chrome 152 ran this check on a Markdown file of a mirror’s pin in both
    themes, at 200% zoom, with the pane at its narrowest, and 480 pixels wide, and on a
    folder and a commit in both themes.
    No keycap was clipped except the one on the tab the window’s edge cut off, the
    tree’s box and scroll position did not change while the strip showed, and the
    keycaps and the strip were gone once Shift was released.
    That run predates the numbered filters, the removal of the Copy keycap, and the
    `--motion-reveal` fade, so it does not cover them.
    For the Up keycap, and the Copy keycap it then had, it ran on a file at the root and
    a nested file, of a folder and of a mirror’s pin, on a folder, and on a commit, in
    both themes, and on a nested file and a folder right to left.
    Each keycap ended within half a pixel of its control’s inline end, and no glyph
    outside the control lay under one except the end of the dimmed root name at the
    root. Under emulated reduced motion the keycaps had no animation, and under print
    media neither keycap nor strip was displayed.
    From the hold timer to the frame that showed the keycaps took about 4 ms on the
    Markdown file and 16 to 18 ms on the Source view of `static/app.js`, a page of about
    15,000 elements. The contrast of the reveal’s text is computed beside its tokens in
    `static/styles.css` and recomputed by `tests/test_design_vocabulary.py`; this check
    is where a person judges it.

**Pass:** Every check as described, in both themes.
The console shows no error except the browser’s own request for `/favicon.ico`, which
this server answers 404; no request leaves `127.0.0.1`. Stop the server with Ctrl-C: it
prints `Stopping Metabrowser.`

**Fail:** A view that stays on its loading state; a page whose requests wait for a
connection after repeated page loads, or a logged
`metabrowser plugin asset failed to load: … (timed out)`; a button that does nothing
when clicked; a line number beside the wrong line; text repeated or missing after Load
more; a preview that does not run the page’s script in a trusted folder; anything
unreadable in one theme.

**Changed since 0.11.0.** On a folder served without flags, per `CHANGELOG.md`:

- Source views have line numbers, `#L` anchors, and keyboard anchors, and an address
  with an anchor or `?plain=1` opens the Source tab (checks 2 and 3).
- The table-of-contents button stays in place in a narrow pane, where it used to scroll
  away with the document (check 1).
- Copy, Load more, the address crumbs, and print act only on controls the page itself
  created. A reader sees no difference (checks 5, 8, and 9); a plugin that wrote such
  markup by hand does (0.5).
- A filename holding a backslash lists and opens (3.1).
- A page kept for Back releases its event streams and reopens them once when it is
  restored, so repeated page loads in one tab no longer wait for a connection (check
  12).
- On a history long enough to page, a commit made while the Git panel is open leaves its
  rows in place with `History changed since this list loaded.` and **Reload history**.
  This folder’s history fits one page, so check 10 does not show it.
- An argument that starts with `scheme://` is always a source, and an empty argument is
  refused (3.2 and 3.3).

With `--untrusted` or `--no-active-content` a folder’s Markdown now renders inert under
a Content-Security-Policy, which 0.11.0 did not do.
`tests/golden/cli-api-untrusted-markdown.tryscript.md` pins that render, and 6.2 checks
that the preview is withdrawn.

## Phase 4: `file://` Acquire and the Pin

Skip the acquire/pin commands when Phase 2.4 already refused below-floor Git.
Record that skip.
Still run Phase 2. Do not install a different Git to “complete” Phase 4
on a floor-refusing host unless the operator’s job is to QA acquire itself on a patched
Git.

When the installed Git meets the floor:

### 4.1 Acquire without serving

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-serve
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-serve
```

**Pass:** Exit 0. On stdout, lines `acquired:`, `slug:`, `store: sha256:`, and
`revision:`, with no `Serving` and no cache path, pack path, or `repository.git`. The
second invocation prints the **same** identity (reuse).
On stderr, the first invocation prints `cloning ${FILE_URL} into <scratch cache>` and
then `cloned ${FILE_URL} in <seconds> s`, with the size received in parentheses for a
repository of a hundred objects or more; on a terminal a single status line is redrawn
between the two, and in a pipe a whole status line appears only if the clone runs past
ten seconds. The second prints one line,
`using the clone of ${FILE_URL} cached in <scratch cache>, fetched less than a minute ago`,
and no `cloning` line.
Those lines are the only place a command’s output may name the scratch home, in this
step and in every later one that clones or reuses the store; none names the store’s own
directory under `repository-stores` or a staging entry.
The one exception is the mirror’s `location`, which `/api/source/status` answers and a
served page shows (5.2 and 5.3). Staging is empty after publish.

**Fail:** Port bind; different store on the second call without a reason; home paths in
stdout; a `cloning` line on the second call; raw Git progress text such as
`Receiving objects:` or `remote:` on stderr.

### 4.2 Cache `--api` after acquire

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api /api/cache/layout
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api /api/cache/sources
uv --config-file uv.toml run --frozen metab . --api /api/cache/sources
```

**Pass:** Each is HTTP 200. Layout `home` is `present` and `state` is `current`. Sources
list the acquired slug as `published`. The local-root `--api` sees the same slug: cache
routes resolve `METABROWSER_CACHE_DIR`, not the served directory.
No cache filesystem path in the envelope.

**Fail:** `/api/tree` data from the origin appearing on a cache-inspect route; a 500;
the local-root inspect missing the slug.

### 4.3 `--show` on this repository’s real paths

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show README.md
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show AGENTS.md
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show docs/dev-workflow.md
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show src/metabrowser/cli/main.py
```

`--show` accepts a display path or an already-encoded `GitPath` wire.

**Pass:** Exit 0. `show:` matches the argument.
`route:` is `/view/` plus `g1-` tokens (unpadded base64url per segment).
Kind/views match the blob: markdown docs, source for `main.py`. `model:` is a text
envelope. No `Serving`. No `METABROWSER_CACHE_DIR` path in stdout.

**Fail:** HTTP 500; filesystem `/view/README.md` without a `g1-` wire; “not a GitPath”;
missing subject; serve leak.

### 4.4 Pin `--api` with `g1-` wires

Compute the wires from the same codec the routes use:

```shell
uv --config-file uv.toml run --frozen python -c '
from metabrowser.git.tree_source import GitPath
for path in (
    "README.md",
    "AGENTS.md",
    "docs/dev-workflow.md",
    "src/metabrowser/cli/main.py",
):
    print(GitPath.from_display(path).to_wire(), path)
'
```

Then issue the routes (replace `WIRE` with each printed token):

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api "/api/file?path=WIRE"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api "/api/tree?depth=1"
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api /api/index/progress
```

The README blob wire in the in-process golden (a file named `README`, not `README.md`)
is `g1-UkVBRE1F`. That is a fixture spelling, not this repository’s `README.md`.

**Pass:** HTTP 200. File envelopes have `"subject": "git_revision"`, `"path"` equal to
the wire, a replacement-safe `"display"`, and content bytes for these text files.
Tree has `"subject": "git_revision"` and `"kind": "tree"`. Progress has
`"provider": "git"`, `"status": "done"`, `"complete": true`. No `Serving`.

**Fail:** 500; `"subject": "filesystem"` on a pin; a display path accepted as `path=`
without a `g1-` prefix succeeding as if it were a wire (the query `path` is a wire);
missing `--api` subject; raw cache paths in the body.

### 4.5 Pins always run under the untrusted profile

Acquired content is third-party, so no flag or environment variable lifts the profile on
a pin.

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api /api/capabilities
METAB_ACTIVE_CONTENT=1 METAB_ALLOW_EDITS=1 \
  uv --config-file uv.toml run --frozen metab "${FILE_URL}" --api /api/capabilities
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --show README.md --allow-edits; echo "exit:$?"
```

**Pass:** Both capability envelopes report `"active_content": false` and
`"mutations": false`. The `--allow-edits` call exits non-zero with
`--allow-edits is not available on an acquired Git source`.

**Fail:** `"active_content": true` on a pin; `--allow-edits` accepted or silently
ignored.

### 4.6 `--check-api` on the pin

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --check-api; echo "exit:$?"
```

**Pass:** Exit 0. `api check:` names `${FILE_URL}`.
`live filter: 409; unsupported_for_subject`, because a pin has no mtimes, then
`index: done`, `final nav` and `filtered nav` rows, and `result: pass`. Nothing listens.

**Fail:** `result: fail`; a 200 live filter with invented recency; `Serving`.

### 4.7 GitHub URLs without the network

`tests/test_cli_github_url_golden.py` opens every accepted GitHub URL shape end to end
with a local origin standing in for `https://github.com/octo/demo`, and pins the result
in `tests/golden/cli-github-url-open.txt`. Read the transcript rather than rerunning it:
every spelling of the repository prints one slug and store; `/tree/release/v1/docs` pins
the `release/v1` branch; `/blob/…?plain=1#L3-L4` reports `lines` and `plain`; a branch
named `523f` wins over the commit whose ID starts with those digits; a path pasted with
a raw space or a character outside ASCII (`docs/My Notes.md`, `docs/雪.md`) opens the
same file and pin as its percent-encoded spelling; and a missing ref, commit, or path is
`ref_not_found`, `commit_not_found`, or `path_not_found`. Pull-request URLs are 4.10.

```shell
uv --config-file uv.toml run --frozen pytest tests/test_cli_github_url_golden.py \
  tests/test_github_credentials.py tests/test_acquire_stall_and_hangup.py -rs
```

**Pass:** All pass; the credential test shows `gh` answering only for
`https://github.com` and the user’s own helper cleared; the stall test fails a stalled
origin as `timed_out`; the hangup and SIGTERM tests exit 129 and 143 with no Git helper
left running, an ignored hangup stays ignored, and the installed-CLI hangup test skips
below the Git floor.

**Fail:** Any failure; a golden regenerated without an intended change.

### 4.8 GitHub URLs over HTTPS (network, opt-in)

Skip on a floor-refusing Git and record the skip.
Read-only: nothing here writes to GitHub.

```shell
METABROWSER_LIVE_GITHUB=1 uv --config-file uv.toml run --frozen pytest -rs \
  tests/test_github_live_smoke.py
uv --config-file uv.toml run --frozen metab \
  'https://github.com/octocat/Hello-World/blob/master/README#L1' --no-serve
uv --config-file uv.toml run --frozen metab \
  https://github.com/octocat/Hello-World --api /api/git/repo
```

**Pass:** The smoke test passes.
The first command prints `acquired: https://github.com/octocat/hello-world`, then
`selection: blob`, a `pin:` on `branch master`, `path: README`, and `lines: L1`. The
second answers from the cache with the same revision and no clone.
The first clone reports on stderr in every mode, in a pipe as on a terminal: the
destination line, `cloning … into <scratch cache>`; then its progress, as one status
line redrawn in place on a terminal and as a whole line at most every ten seconds
otherwise; then `cloned <url> in <time> (<size>)`. A cache hit prints one line,
`using the clone of <url> cached in <scratch cache>, fetched <age>`, under `--no-serve`
and when serving, and no clone line at all under `--show`, `--api`, and `--check-api`,
so the second command says nothing of a clone.
A signed-in `gh` is used only for github.com, and a public repository needs none.
The smoke test calls the real `gh` only for the read-only size check; its clones run
with a fake `gh` that answers nothing.

Then serve the same repository at a file, from a terminal you keep open:

```shell
uv --config-file uv.toml run --frozen metab \
  'https://github.com/octocat/Hello-World/blob/master/README#L1' --no-open --port 8475
curl -s http://127.0.0.1:8475/api/source/status; echo
curl -s -X POST -H 'Content-Type: application/json' -d '{}' \
  http://127.0.0.1:8475/api/source/refresh; echo
```

**Pass:** The banner prints
`Serving https://github.com/octocat/hello-world at http://127.0.0.1:8475/view/g1-UkVBRE1F#L1`,
then `Revision: <commit> (master)` and `Selection: blob README#L1`. Status names
`"ref_name": "master"`; the refresh answers `202`, and status soon reports
`"last_outcome"` with `"operation": "refresh"` and `"outcome": "succeeded"`. Opening the
printed address shows the README with line 1 highlighted.

**Fail:** A token prompt; a message containing Git’s own error text or a local path; a
second clone on the cache hit; a refresh outcome other than `succeeded` on a working
network.

### 4.9 A terminal hangup cancels a first clone

Start a first clone of a large public repository in a terminal you can close, then close
the terminal while it reports `receiving objects`, which the status line reaches within
seconds of `fetching every object`.

**Pass:** No `git` or `git-remote-https` process for that URL remains
(`ps -A -o pid,args | grep remote-https`), and the scratch home’s `staging` is empty
after the next `metab` command.
`kill <pid>` (SIGTERM) behaves the same and exits 143; under `nohup`, closing the
terminal does not stop the clone.
`tests/test_acquire_stall_and_hangup.py` asserts all three without a terminal.

**Fail:** An orphaned Git process still fetching; a staging entry left behind.

### 4.10 Pull-request data

Without the network, read the two transcripts rather than rerunning them:
`tests/golden/cli-github-pull.tryscript.md` reads four cached pull requests (open from a
fork, merged, closed with its fork deleted, and a draft) with no `gh` at all, and
`tests/golden/cli-github-pull-refresh.txt` fetches, refreshes, and refuses them through
a fake `gh`, listing every `gh` call after each command.

```shell
uv --config-file uv.toml run --frozen pytest tests/test_github_pulls.py \
  tests/test_cli_github_pull_golden.py
npx --no-install tryscript run tests/golden/cli-github-pull.tryscript.md
```

**Pass:** All pass. In the refresh transcript, the first open of `/pull/7` runs
`gh auth status`, six `gh api` reads, and `gh auth status` again; `--no-serve` sends
`If-None-Match` on all six; a cached read runs no `gh`; and each failure exits 0 with
its typed state on the `pull_request` line (`not_found_or_private`, `not_logged_in`,
`gh_too_old`, `rate_limited`, `network_error`, `account_changed`, `head_mismatch`,
`gh_missing`), pinned at the cached head when there is a record and at the default
branch when there is none.
In `cli-github-url-open.txt`, `/pull/7` pins the default branch and
`/pull/7/commits/89e0fad` that commit when `gh` fails, as before pull-request data.
In `cli-github-pull.tryscript.md`, pull requests 12, 13, and 14 answer `absent` with
`schema_mismatch`, `unreadable`, and `not_cached`. `/api/source/status` on `/pull/7`
names `refs/pull/7/head` and `pull_request: 7`; `pull-refresh` answers `202` with
`refreshing: true` and `pending` for 14, the same for a repository URL when a reader
asks, `not_cached` when the page itself does, `409 not_github` for a folder, and `405`
for a GET. In `tests/test_github_pulls.py`, a served `/pull/7` pins its head, a refresh
through `pull-refresh` runs as one coordinator job that a second request joins, a newer
head behind `refs/pull/7/head` is offered as `latest` and taken through
`/api/source/pin`, and a held fetch lock ends in `refreshing_elsewhere`.

With the network, a signed-in current maintained GitHub CLI release, and a Git the floor
admits (read-only; nothing is written to GitHub):

```shell
METABROWSER_LIVE_GITHUB=1 uv --config-file uv.toml run --frozen pytest -rs \
  tests/test_github_pull_live_smoke.py
uv --config-file uv.toml run --frozen metab \
  https://github.com/pallets/markupsafe/pull/507 --api '/api/plugin/github/pull?number=507'
```

**Pass:** The smoke test’s Changes view matches GitHub’s file list for merged fork pull
request 507 and for an open pull request.
The command prints `pin: <head> (pull request 507 head)` and
`pull_request: 507 (merged; fetched … by gh:<login>)` on stderr, then a `current` record
whose `comparison.base_from` is `base_sha`. Run again, it answers from the cache.

**Fail:** A `gh` call on a cached read; a token, scope, or `gh` output in a message; a
record whose comparison differs from GitHub’s; a failure without its typed state; a
traceback.

### 4.11 A pull request beside a checkout

Without the network, the transcripts and the rules’ tests:

```shell
uv --config-file uv.toml run --frozen pytest tests/test_checkout_overlay.py \
  tests/test_cli_checkout_golden.py
npx --no-install tryscript run tests/golden/cli-checkout-overlay.tryscript.md
```

**Pass:** All pass. In `tests/golden/cli-checkout-overlay.txt`, a linked worktree lends
its common directory; the store’s refs are the origin’s and only those, with a planted
branch and tag absent; the checkout’s `.git` is unchanged, byte for byte; `metab <url>`
inside a checkout clones and prints the flag once; each refusal names its reason; a
depth-3 and a depth-1 clone read `base_uncertain` with no deepening and `A4` with
`Files changed: ['p']` after it; a dangling ref is swept and the refresh succeeds; and a
moved checkout is refused with its recorded path, repaired by naming the new one.

With the network, a signed-in `gh`, and a checkout of a repository you can read, in an
isolated cache, since a full mirror already in the cache is kept:

```shell
export METABROWSER_CACHE_DIR=$(mktemp -d)/cache METABROWSER_CONFIG_DIR=$(mktemp -d)/config
CHECKOUT=~/src/repo  # your checkout
URL=https://github.com/owner/repo/pull/123  # an open pull request
COMMON_GIT_DIR=$(git -C "$CHECKOUT" rev-parse --path-format=absolute --git-common-dir)
( cd "$COMMON_GIT_DIR" && find objects -type f | wc -l; cksum config packed-refs ) > before
time uv --config-file uv.toml run --frozen metab "$URL" --checkout "$CHECKOUT" --no-serve
du -sh "$METABROWSER_CACHE_DIR"
uv --config-file uv.toml run --frozen metab "$URL" --api /api/source/status
( cd "$COMMON_GIT_DIR" && find objects -type f | wc -l; cksum config packed-refs ) | diff before -
```

**Pass:** The command prints `borrowing objects from <checkout>`; `borrows` names the
checkout; the page’s file count and additions and deletions match `gh pr view`; and the
final `diff` prints nothing.
Record the elapsed time and cache size as observations, not universal pass thresholds.

Repeat the block with `CHECKOUT` set to the linked worktree’s path and a new isolated
cache and configuration directory.
Pass that path explicitly to `--checkout`, resolve its common Git directory again, and
record a fresh before/after fingerprint there.
Changing only the current directory does not select a different lender.
Expect `borrows` to name the shared main checkout.
Serve it once and look at the heading’s tooltip, which ends
`borrowing objects from <checkout>: a bare Git repository, …`.

For a **shallow clone**, `git clone --depth 1 --no-single-branch` the same repository
into a scratch directory and name that, in a new cache, with an older pull request’s
URL.

**Pass:** `metab` prints `history is shallow, as the checkout’s is`, `shallow` is
`true`, and the scratch clone’s `shallow` file is unchanged.
Changes matches `gh pr view`, or the record says `base_uncertain` and the page shows no
diff; it never shows a different diff.

For a **moved checkout**, rename that scratch clone and run the status command.

**Pass:** Exit 1, `lender_missing`, the recorded path, and `--checkout <new path>`, with
no traceback and nothing served; `--api /api/cache/stores` answers `lender_missing`; and
the printed repair, with the new path, makes the status command work again.

**Fail:** Any write under the checkout’s `.git`, a `.git/shallow.lock` left there, a
planted branch or tag served, a diff that differs from GitHub’s shown as Changes, or a
traceback.

## Phase 5: Serve the Pin (T1 Browser Subset, No Network)

Skip this phase when Phase 2.4 refused below-floor Git, and record the skip.
It covers the rows of the
[alpha manual matrix](../specs/done/plan-2026-09-22-v012-alpha-testing.md) that a
`file://` pin can run without GitHub: M03 (links, reload, and history within one
revision, and in 5.11 the file a change makes, from a diff), M05 (reopen with the origin
gone), and M06 (hostile content with a populated cache), plus refresh and pin switching
(5.6), and the part of M04 one server can show: switching branches within one
repository.
Section 5.11 also covers M08b on the stand-in pull request of 5.7. Stop every
server you start with Ctrl-C.

### 5.1 Start the server

```shell
uv --config-file uv.toml run --frozen metab "${FILE_URL}" --no-open --port 8471
```

**Pass:** `Serving ${FILE_URL} at http://127.0.0.1:8471/view/`, then
`Revision: <full commit> (<branch>)` with the `revision:` from 4.1 and this checkout’s
current branch, then `Plugins: …`. stdout names no cache path.
stderr names the cache directory and stops there:
`using the clone of ${FILE_URL} cached in <scratch cache>, fetched …`, or on a first run
the `cloning … into <scratch cache>` line and `cloned … in <time>; starting the server`.
The process keeps serving.
If the port was taken, use the one the banner names below.

**Fail:** A refusal; a different revision; a `METABROWSER_CACHE_DIR` path on stdout; a
store, staging, or `repository.git` path on stderr.

Starting instead with `--path docs/` or `--path ./README.md` prints a URL ending in the
directory’s `/view/g1-…/` or the file’s `/view/g1-…`; `--path nope.txt` exits 1 with
`--path target is not in the pinned revision`.

### 5.2 The wire, from a second terminal

```shell
BASE=http://127.0.0.1:8471
README_WIRE=g1-UkVBRE1FLm1k   # README.md, from the codec in 4.4
curl -s "$BASE/api/source/status"; echo
curl -s -D - -o /dev/null "$BASE/raw?path=$README_WIRE"
curl -s -i "$BASE/raw/README.md"; echo
curl -s -i "$BASE/api/cache/sources"; echo
curl -s -o /dev/null -w '%{http_code}\n' -H 'Origin: null' "$BASE/api/source/status"
curl -s "$BASE/api/capabilities"; echo
```

**Pass:**

- `/api/source/status` has `"subject": "git_revision"`, `"pin"` equal to the `Revision:`
  commit, `"ref": "refs/remotes/origin/<branch>"`, and `"ref_name": "<branch>"`. It
  names the mirror: `"name": "<name>"`, where `<name>` is the last segment of
  `${FILE_URL}` without a `.git` suffix; `"origin"` equal to `${FILE_URL}`; and
  `"location": "<scratch home>/repository-stores/<64 hex digits>/repository.git"`. An
  origin or a scratch home under your home directory is shown with `~` (`file://~/…`,
  `~/…`).
- `/raw?path=…` answers 200 with
  `content-security-policy: sandbox allow-popups allow-forms allow-downloads` (no
  `allow-scripts`) and `x-content-type-options: nosniff`.
- `/raw/README.md` answers 409 with `"capability": "raw_document_path"` and the same
  sandbox header: the path form is refused on a pin rather than misreported as 404.
- `/api/cache/sources` answers 409 with `"capability": "cache_inspection"`.
- The opaque-origin request answers 403.
- `/api/capabilities` reports `"active_content": false` and `"mutations": false`.

**Fail:** Another source’s slug in any body; a home path anywhere but the status’s
`location` (and its `origin`, when the origin is under the scratch home); a store key or
`repository-stores` in any other field or header; `allow-scripts` on `/raw`; a 200 from
`/api/cache/…` or from the opaque origin.

### 5.3 Browse the pin (M03)

Open `http://127.0.0.1:8471/view/` in a browser, with its developer tools open.

1. The navigation heading shows the repository’s name, `<name>`, then the branch and a
   12-character commit, both muted.
   Widen the navigation column until all three show, then narrow it: the branch gives
   way first, then the name truncates at its end, and the commit stays visible.
   Move the pointer over the header: a copy control appears right after the commit; its
   tooltip is `Copy commit`, and clicking it copies the full 40-character commit.
   Hovering the heading shows `<name>`, the file count, the size, then
   `Mirror of <origin> at <full commit>, stored in <location>: a bare Git repository, with no checked-out files.`,
   with the origin and location as the status of 5.2 spells them; the count and size
   equal `/api/rollup?depth=0` (a symlink counts as a file on a pin).
   The file header prefix is `<name>`, not a commit.
2. Open `README.md` in a window at least 1100px wide.
   The view header’s eyebrow reads `<name> /`, then, toward the right, a muted
   `mirror in <location>`, cut with an ellipsis at its end if it does not fit, and the
   title under it is `README.md`, with the size under that.
   (In 0.12 the one-row file header read `<name> / README.md`, the note before the
   file’s size.) Hovering the note, or `<name>` in the file header, shows the same
   `Mirror of … with no checked-out files.` sentence, wrapped inside the tooltip.
   Narrow the window: the note disappears whole (never a one- or two-letter stub) before
   `<name>` or any part of the eyebrow’s path narrows; the title shortens on its own
   row. In a terminal, `git -C <location> log --all --oneline | head -3` lists commits,
   and `curl -s "$BASE/api/source/status"` reports the same `name`, `origin`, and
   `location`. Repeat with a repository name of at least 24 characters: its width must
   match the heading with the note removed, even at narrow widths.
   A checkout made by 0.1 is named `checkout`, so also test a longer-named origin.
3. The tree lists this repository’s top-level entries with sizes; folders expand.
   The filter bar has no recency filter and no “Show ignored” control, and neither has
   the root folder’s Overview.
4. `README.md` renders as a document, and its image (`images/metabrowser-overview.jpg`)
   loads. A relative link to another document opens it inside the pin, at a `/view/g1-…`
   address.
5. A Markdown file’s Source tab, `package.json` (Tree), an image, and a binary file each
   open in their usual view.
6. An HTML file offers only its Source tab.
7. The Commits tab lists history starting at the pinned commit.
   Selecting a commit shows its detail and a split or unified diff.
   Reloading that `/commit/…` address reopens the same commit.
8. Reload a `/view/g1-…` address, use back and forward, and open a copied link in a
   second tab: the same file and revision open each time.
9. A text file over 2 MB (commit one to a scratch origin if the pinned repository has
   none) opens with “Showing 2.0 MB of …” above and below.
   Each Load more raises that figure in both notices, and the text continues where it
   stopped rather than repeating.
10. Open `pyproject.toml` with `#L10-L20` added to its address.
    Line numbers run beside the code, lines 10–20 are highlighted, and line 10 is
    scrolled into view. Click line number 5: the address ends in `#L5`, the page does not
    scroll, and Back leaves the file rather than returning to `#L10-L20`. Shift-click
    line number 12: the address ends in `#L5-L12` and those lines are highlighted.
    Edit the address to `#L30` and press Enter: line 30 is highlighted and scrolled to.
    Edit it to `#L99999`: no line is highlighted, and a notice says the line is past the
    end of the file and how many lines it has.
    Copy the address into a second tab: the same lines are highlighted there.
11. Press Tab until the line numbers take focus, which draws a focus ring around them.
    Down moves the anchor one line and the address follows it; Shift+Down twice extends
    it to three lines; Page Down, Home, and End move it and bring the line into view.
    With VoiceOver on, each key reads the highlighted lines, such as “Lines 30–32”.
12. Open `README.md` with `#L3-L5` added to its address, then with `?plain=1` and no
    anchor. Both open the Source tab rather than the document, and the first highlights
    lines 3–5. A Markdown file with front matter shows the front matter highlighted as
    YAML with the body’s numbering continuing below it, and an anchor in the body
    highlights the body’s lines.
13. Open `package.json` (Tree), edit the address to end in `#L5`, then select the Source
    tab: line 5 is highlighted and scrolled into view.

**Pass:** Every step as described; no console errors; no request leaves `127.0.0.1`.

**Fail:** A blank heading, a commit ID where the repository’s name should be, a
different commit anywhere, a `mirror in …` note that starts the address or shows as a
stub, a tooltip whose text runs past its box, a Preview tab on HTML, a broken image, a
partial-content notice that keeps its figure after Load more, a line number beside the
wrong line, a Markdown anchor that opens the document, or a request to another host.

### 5.4 Reopen with the origin gone (M05)

Serve a throwaway copy, stop it, move the copy away, and serve the same URL again.

```shell
QA_ORIGIN="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-origin.XXXXXX")/origin.git"
git clone -q --bare "${REPO}" "${QA_ORIGIN}"
uv --config-file uv.toml run --frozen metab "file://${QA_ORIGIN}" --no-open --port 8472
# Ctrl-C, then:
mv "${QA_ORIGIN}" "${QA_ORIGIN}.moved"
uv --config-file uv.toml run --frozen metab "file://${QA_ORIGIN}" --no-open --port 8472
```

**Pass:** The second run prints the same `Revision:` line and serves the same tree,
history, and files; nothing reads the moved origin.
Stopping prints `Stopping Metabrowser.` and exits 130.

**Fail:** A refusal because the origin is missing; a different revision.

### 5.5 Hostile content beside a populated cache (M06)

```shell
HOSTILE="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-hostile.XXXXXX")"
git -C "${HOSTILE}" init -q -b topic
printf '<!doctype html><script>fetch("/api/cache/sources").then(r=>r.text()).then(t=>document.title=t)</script><p>hostile</p>\n' > "${HOSTILE}/page.html"
printf '# Hostile\n\n<script>document.title="pwned"</script>\n\n<img src=x onerror="document.title=1">\n' > "${HOSTILE}/README.md"
git -C "${HOSTILE}" add . && git -C "${HOSTILE}" -c user.name=QA -c user.email=qa@example.invalid commit -qm hostile
uv --config-file uv.toml run --frozen metab "file://${HOSTILE}" --no-open --port 8473
```

The home already holds this repository’s source from Phase 4, so the cache is populated.

**Pass:** `page.html` offers only Source.
`README.md` renders with its script and handler removed; the tab title never changes.
Opening `http://127.0.0.1:8473/raw?path=g1-cGFnZS5odG1s` directly shows the page text,
its script does not run (the console reports it blocked by the sandbox), and the title
stays unchanged.

**Fail:** Any script runs; a Preview tab; the cache listing reaches the page.

### 5.6 Refresh and switch the pin (no network)

Serve a throwaway origin you can push to, then change it while the page is open.

```shell
QA_WORK="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-work.XXXXXX")"
git clone -q "${REPO}" "${QA_WORK}/work"
git clone -q --bare "${QA_WORK}/work" "${QA_WORK}/origin.git"
uv --config-file uv.toml run --frozen metab "file://${QA_WORK}/origin.git" --no-open --port 8474
```

Open `http://127.0.0.1:8474/view/` and keep it open.

1. The foot of the navigation pane reads `Fetched just now`. Hovering it explains the
   fetch; clicking it shows `Refreshing…` and then `Fetched just now` again.

2. From a second terminal, commit and push to the origin:

   ```shell
   git -C "${QA_WORK}/work" commit -q --allow-empty -m "QA newer commit"
   git -C "${QA_WORK}/work" push -q "${QA_WORK}/origin.git" HEAD
   ```

   Click the fetched label.
   Within a few seconds the row offers `<branch> is now at <short commit>` with
   **Switch**; the page itself has not changed.

3. Before switching, open the same address in a second tab.
   Click **Switch** in the first.
   The page reloads, the heading shows the new short commit, and the Commits tab lists
   `QA newer commit` first.
   In the second tab, open another file: the request is refused as `pin_changed` and the
   row offers **Reload** at once, instead of showing the new commit’s file under the old
   heading.

4. From the second terminal, check the routes and their guard:

   ```shell
   BASE=http://127.0.0.1:8474
   curl -s -D - -o /dev/null "$BASE/api/source/status" | grep -i etag
   curl -s -o /dev/null -w '%{http_code}\n' "$BASE/api/source/refresh"
   curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Origin: https://attacker.example' \
     -H 'Content-Type: application/json' -d '{}' "$BASE/api/source/refresh"
   curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: text/plain' \
     -d '{}' "$BASE/api/source/refresh"
   curl -s -X POST -H 'Content-Type: application/json' -d '{"ref": ":/QA"}' \
     "$BASE/api/source/pin"; echo
   curl -s -X POST -H 'Content-Type: application/json' -d '{"oid": "HEAD~1"}' \
     "$BASE/api/source/pin"; echo
   ```

   **Pass:** an `etag` header; `405` for the GET, `403` for the foreign origin, `415`
   for the form content type; both pin requests answer `invalid_selection` and nothing
   changes in the page.

5. Force-push the branch back one commit, then refresh from the page:

   ```shell
   git -C "${QA_WORK}/work" push -q --force "${QA_WORK}/origin.git" HEAD~1:"$(git -C "${QA_WORK}/work" branch --show-current)"
   ```

   The row offers the branch’s commit again, now the older one, because the branch moved
   back; the page you are reading still serves the commit you switched to.
   `curl -s -X POST -H 'Content-Type: application/json' -d '{"ref": "<that branch>"}' "$BASE/api/source/pin"`
   serves the force-pushed tip, and pinning the commit it replaced by ID still works.

6. Move the origin away (`mv "${QA_WORK}/origin.git" "${QA_WORK}/origin.moved"`) and
   click the fetched label.
   The row reads `Refresh failed · fetched …` as a warning; the tree, files, and history
   keep serving.

7. Restart the server after more than a minute with the origin back in place.
   The banner’s `Revision:` is the default branch as last fetched, and the row shows the
   startup refresh without the page waiting for it.

**Pass:** every step as described; the page never changes without **Switch** or a
reload; no console errors; no request leaves `127.0.0.1`.

**Fail:** the page moves to a newer commit on its own; a refresh blocks a page load; a
cross-origin or form POST is accepted; a failed refresh breaks the page; a force-pushed
commit becomes unreadable.

### 5.7 The pull-request page (stand-in, no network)

Build the stand-in of `tests/github_pull_fixture.py` (a `file://` origin standing in for
`https://github.com/octo/demo`, a fake `gh` replaying scrubbed real responses, and a
home holding pull requests 7 to 10), then serve pull request 7 from it:

```shell
QA_PR="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-pr.XXXXXX")"
uv --config-file uv.toml run --frozen python tests/github_pull_fixture.py "${QA_PR}"
uv --config-file uv.toml run --frozen python tests/github_pull_fixture.py "${QA_PR}" \
  --serve 7 8475
```

The banner prints
`Serving https://github.com/octo/demo at http://127.0.0.1:8475/pull/7`. Open that
address.

1. The page shows **Count to two in the app**, with **#7** at the header’s right edge;
   under it `forker wants to merge 2 commits`; then `forker:count-to-two → octo:topic`
   on a line of its own; then an **Open** badge before the opened and updated times,
   **View on GitHub**, and **Browse code**; and then the `enhancement` label.
   The label is white on its indigo, `#2700af`, in the light theme and a light indigo on
   a tint of it in the dark theme, as github.com draws it, and hovering it shows its
   description, “A label’s description is its chip’s tooltip”.
   Narrowing the pane cuts the author’s sentence short and shortens the branch names
   with an ellipsis, each row staying one line.
   The Pulls list in the navigation pane names no branches: #7’s row holds its title and
   age, then `#7 · forker`. The status line reads `Fetched … via GitHub CLI`. The
   records were fetched on 2026-09-17, so the page refreshes the record by itself:
   nothing spins, nothing says `may be out of date`, and no **Refresh** is offered
   meanwhile; the age gently breathes (it stays still with the system’s reduced-motion
   setting on) until it reads `Fetched just now via GitHub CLI`. The freshness row at
   the foot of the navigation pane refreshes on its own and links **Pull request #7**.
2. The description shows as plain text at first, then after a moment as Markdown
   (**two** in bold). The conversation lists, in time order, maintainer’s plain review,
   headed “maintainer reviewed …” with no chip, the comment
   `Thanks. CI is green; one question inline.`, and the review `Looks right.`, whose
   heading ends in an **approved** chip.
3. **Review comments · 2**, in the label capitals, shows `src/app.txt` with an
   **outdated** badge and its diff hunk, then forker’s reply on `src/app.txt:2`. Open
   **Checks** at `/pull/7/checks`. It reads `2 success · 1 pending`, with
   `tests (3.13)`, `docs` (in progress), and the Read the Docs status.
   Each links out in a new tab.
   The tab also says `No conflicts with the base branch`.
4. Return to **Conversation** and click **Changes**. The address becomes
   `/pull/7/files`. The diff shows `docs/new.md` and `src/app.txt`. The base-only change
   to `README.md` stays out of the diff.
   Reload opens Changes.
   Back returns to Conversation.
5. Click `src/app.txt:2`. The file opens at `/view/g1-c3Jj/g1-YXBwLnR4dA#L2` from the
   served head, `one` and `two`, with line 2 highlighted.
   Back returns to the pull-request page.
6. Open **Changes**, where **Refresh** is offered even while the record is current, and
   click it. Nothing spins: the age breathes until it reads
   `Fetched just now via GitHub CLI`, and the diff stays visible and in place.
   Return to **Conversation** and leave the page open and visible for more than a
   minute. Each time the record goes stale again, the age breathes briefly while the page
   refreshes it by itself and then reads `Fetched just now via GitHub CLI`; the page
   never shows a spinner over the conversation, never says `may be out of date`, and
   offers no **Refresh** while it refreshes.
7. Open `/pull/8/files`. The same server shows pull request 8’s cached comparison;
   browsing it does not change the served code pin.
   Confirm the code banner is unchanged.
   Back returns to pull request 7. **Browse code** on another PR explicitly switches to
   that PR’s head before opening its code.
   If a refresh finds a newer head for the served PR, the page retains the displayed
   head and offers **Switch to the head**. The startup fallback and explicit switch
   cases are also exercised by `tests/golden/cli-ui-github-pull-page.tryscript.md`.
8. Stop the server and serve pull request 9 (`--serve 9 8475`): **spam** is **Closed**,
   and the header reads `ghost wants to merge 1 commit` over
   `spam (deleted fork) → octo:topic`, with github.com’s words for a closed pull
   request; there is no conversation, and Changes compares from the recorded `base.sha`.
   Serve pull request 8 (`--serve 8 8475`): **Say more in the guide** is **Merged**, the
   header reads `octo merged 1 commit` over `guide-more → topic`, naming who merged it
   rather than its author, and **Checks** reads `2 success · 1 skipped`, with `docs`
   labeled skipped.
9. A hostile comment. Stop the server, add `HOSTILE_COMMENT` from
   `tests/github_pull_fixture.py` to pull request 7’s comments in
   `"${QA_PR}/fake-gh-scenario.json"` (rebuild that entry with the fixture’s `ok()`, so
   its entity tag changes), and serve 7 again with the browser’s network panel open.
   Once the freshness row’s refresh brings it, scroll to the comment.
   It shows as plain paragraphs, links, and text only: **build badge** is an image from
   the web, shown as on github.com, `x` a link, and `video`, `copy`, `fake dialog`, and
   `styled` plain text; no dialog covers the page; and the network panel shows no
   document-origin image request, no `/kpress-static/` script, and no iframe.
   An image from the web is requested over `https` with no `Referer`; with **Block
   remote images** ticked in the Metabrowser menu, **build badge** is a chip with its
   alt text, and the only image requests are application-owned author avatars from the
   fixed `avatars.githubusercontent.com` host.
10. A record cached before label colors.
    Stop the server, and in pull request 7’s record, `sources/*/pulls/7.json` in the
    home under `"${QA_PR}"`, set `projection_version` to `1` and `pull.labels` to
    `["enhancement", "deleted-on-github"]`, the names alone, as a 0.12.0 build cached
    it. Serve 7 again with the browser’s network panel open.
    The chips are neutral at first, the page sends one
    `POST /api/plugin/github/labels-refresh`, and within a few seconds `enhancement`
    turns indigo with its tooltip, while `deleted-on-github` stays neutral and nothing
    in the header moves.
    Stop the server, write the record’s labels as names alone again (its own refresh has
    rewritten it), and serve 7 once more: `enhancement` is indigo with its tooltip on
    first paint, and the page sends no `labels-refresh` for it.

**Pass:** every step as described; no console errors.
Only application-owned avatars may load from `avatars.githubusercontent.com`; check and
status links you click open in a new tab.
No image or resource authored in the conversation loads remotely.

**Fail:** a spinner or `may be out of date` over the cached page while it refreshes; a
page left open that stops refreshing; a text of the pull request rendered as HTML other
than through the Markdown renderer; an image, stylesheet, or other resource from a
comment loading, or an `id` from one in the page; a link that opens in the same tab or
keeps an opener; a `javascript:` link; a diff that moves to a newer head on its own; a
blank page on a reload or back.

With the network, a signed-in `gh`, and a Git the floor admits (read-only), open a real
public pull request, for example `pallets/markupsafe#507`, and repeat steps 1 to 6:

```shell
uv --config-file uv.toml run --frozen metab https://github.com/pallets/markupsafe/pull/507
```

**Pass:** the page matches the pull request on github.com: title, **Merged** badge,
description, conversation, review comments, checks, and the Changes file list.
Nothing is written to GitHub.

### 5.7a Pull-request performance and cache session

Use the navigation-time `metabrowser.perf` profile and the existing fixture from
`tests/github_pull_fixture.py`. Record the commit, wheel hash, corpus, browser version,
viewport and host load.
Name the Git store, catalog, PR detail, server-process and browser HTTP cache conditions
separately. A seeded complete catalog measures rendering and navigation; it does not
measure metadata ingestion.

1. **Cold metadata.** Acquire the fixture repository without seeding its catalog or PR
   details. Generate a fixed 5,000-row catalog with distinct, ordered `updatedAt` values.
   Keep the Git store warm.
   Open Pulls with Open selected and capture the first observed visible row, the exact
   repository total and count timestamp, and completion with
   `catalog_fetched === repository_total`. Metadata continues beyond the initial 500
   displayed rows. During backfill, use trusted input and open the fixture’s pull request
   7; its detail job must make progress while catalog pages continue.
2. **Warm revisit and restart.** Reopen within the freshness window, then restart only
   the server with the same persisted cache.
   Record whether the browser cache is retained.
   Cached metadata GETs make no provider calls, and a fresh complete catalog does not
   restart backfill. Verify the selected PR and cached conversation, Open/Closed/All, and
   scrolling past the first 500 rows without losing the count or selection.
3. **One incremental revalidation.** Change one old PR’s timestamp and title in the
   fixture, then explicitly Retry or wait until due.
   Observe the UPDATED_AT prefix scan, the changed row, and unchanged unrelated rows.
   Equal timestamps may require more pages; do not promise a one-page scan without the
   ordered fixture. Save the final envelope and provider trace.

Export `metabrowser.perf.snapshot()` after each phase.
Report the first-row DOM/frame observation and catalog completion separately; neither is
a browser paint timestamp.
The fixed `githubPulls:*` and `githubPull:*` labels attribute decoding, rendering and
DOM readiness. Readiness markers use `first_end_ms`; their near-zero durations are not
load latency. Compare GraphQL, REST and authentication call counts and decoded response
bytes separately from local API requests and browser transfer bytes.
Record runtime errors and the profiler’s observer support, visibility, overflow, Long
Tasks and trusted-input coverage.
A single session is a diagnostic, not a speed claim or a performance-budget pass; use
the [performance framework](../../arch-web-performance.md) for comparisons.

The existing [focused tests](#11-the-focused-selection),
[PR-data checks](#410-pull-request-data) and
[checkout checks](#411-a-pull-request-beside-a-checkout) cover account changes, rate
holds, missing GitHub CLI, cancellation and cache ownership.
The browser steps above and the [UI test guidance](../../dev-e2e-testing.md) cover held
keys, expanded trees, resize and remounts.
The generic capture’s filesystem inventory completion does not establish catalog
completion; verify the catalog envelope before exporting the profile.

### 5.7b Optional stacks and PR presentation

Use the same final wheel and record stack-cache conditions separately from catalog and
PR-detail caches. The concise `cli-github-stacks.txt` session records provider command
order, conditional pages without `Link`, cache-only reads and missing-tool backoff.

1. With `gh stack` available, open a known native-stack member from both a repository
   URL and a served checkout.
   Check its stack number, bottom-to-top member order, position and neighbors against
   GitHub. Member navigation preserves the selected tab and clears the preceding PR’s
   file; normal Back and Forward still work.
   Leave the preceding tree expanded: its file highlight clears while its keyboard
   position remains. Returning through history restores the active diff’s file selection.

2. Revisit with a warm snapshot.
   Cached GET/304 reads run no `gh`; no row starts its own stack fetch.
   Remove optional tooling only in the controlled test environment and confirm that core
   PR reading works, matching cached stack groups and places remain, and refreshes back
   off. An account/source mismatch must hide those groups and places.

3. On narrow and wide screens, check bold dark PR numbers, bold normal-text-color
   usernames and consistently colored branch chips in the header and conversation.
   Sidebar usernames match the repository summary’s small metadata size; page actors,
   actions and ages share their larger baseline.
   Commit authors use the same name style.
   Reload sits flush right beside Open, Closed, All and remains in the keyboard tab
   order; the update age stays below the repository summary.
   The list groups a stack’s members under its **Stack #N** row; a member’s place, such
   as **1/6**, comes before its PR number with no stack icon, and no row names branches.
   The page’s stack button sits at the right end of the author’s row, under the PR
   number. Menu rows read **1/6** · title · #123, the position, title, and number bold;
   the menu fits the pane and retains focus through refresh.
   View on GitHub uses the GitHub brand icon before the label.
   Cold Conversation and Changes show aligned gray pulsing blocks; cached refresh keeps
   content and focus. Check reduced motion, late stack arrival, expanded trees and scroll
   after the actual row height changes.

4. Check author and merger avatars against the named username, including missing,
   unsupported and failed images.
   Image boxes stay fixed, requests carry no referrer or credentials, and remote images
   authored in Markdown remain links.
   A catalog enrichment interrupted mid-page resumes without discarding readable rows; a
   warm completed revisit does not restart enrichment or issue per-row API requests.
   Detail enrichment revalidates each existing representation once, then returns to
   conditional requests; a failed attempt retains the old readable record.

5. Compare A, M, D, R and type-change letters in Git, PR file trees and diff bars in
   both themes and selected/hovered states.
   Status names stay available without color.
   Hover and keyboard-focus branch chips; copy the complete ref without opening the row.
   Check fork labels and truncated names, feedback, focus and source-selector controls.
   Past full metadata says “ago”, near-now metadata says “just now”, and future metadata
   says “in”; condensed navigation stays short.

6. Compare split and unified code with source and review hunks.
   At default and enlarged browser root font preferences, diff code uses the shared
   monospace block size.
   Expand, fold, scroll, resize and remount a long diff: reserved heights match actual
   rows, and the selected file, scroll anchor and keyboard position remain stable.

7. Check external GitHub destinations in Markdown, conversation text, setup guidance and
   application controls.
   General destinations show the GitHub mark; issue/PR links show neutral entity icons
   when state is unknown, and the selected PR’s GitHub link shows its known state.
   A localized file link has no external icon.
   Repeated decoration, long wrapping labels and keyboard focus preserve the text and
   link attributes. No metadata request or remote SVG fetch occurs for an icon.
   Check protocol-relative GitHub links and the existing Markdown enhancement-limit
   fallback. Focus a branch-copy control with Tab, then drag the pane splitter narrower:
   focus returns to its visible primary row and no invisible copy control remains.

Retain screenshots, provider traces and errors with the artifact pin.
These are focused functional observations; a historical catalog profile does not measure
this layer.

### 5.8 A hostile README on a mirror

Serve a `file://` origin whose README carries every payload of the hostile corpus,
`tests/fixtures/untrusted-markdown`, with the browser’s network panel open.
The README’s images from the web are the only requests that leave the machine, and only
while **Block remote images** is off, which it is until step 7 ticks it:

```shell
QA_README="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-readme.XXXXXX")"
cp -R tests/fixtures/untrusted-markdown "${QA_README}/work"
git -C "${QA_README}/work" init -q -b main
git -C "${QA_README}/work" add -A
git -C "${QA_README}/work" -c user.name=QA -c user.email=qa@example.invalid commit -q -m qa
git clone -q --bare "${QA_README}/work" "${QA_README}/origin.git"
uv --config-file uv.toml run --frozen metab "file://${QA_README}/origin.git" --no-open --port 8479
```

1. Open `http://127.0.0.1:8479/view/`. The folder Overview’s README shows **Hostile
   readme** as plain paragraphs, links, and text: `video`, `copy`, `fake dialog`, and
   `styled` are plain text, and the repository image `docs/diagram.png` shows.
   Its images from the web over `https` show as images, as on github.com: **build
   badge**, **tracker**, and the badge row, where **Follow @ojoshe on X** goes to
   `https://x.com/ojoshe` and **CI** to its workflow, whatever its image does, and no
   badge leaves an empty link before it or a link to its image inside it.
   **insecure**, over `http`, is a small chip with an image mark, inside a link to its
   image; hovering it shows the image’s address.
   A link around nothing but an image has no GitHub mark after it.
2. The network panel shows requests to the README’s image hosts (`example.com`,
   `img.shields.io`, `github.com`), each an image with no `Referer` header; none over
   `http`; no other origin but `127.0.0.1`; no `/kpress-static/` script (its stylesheets
   and fonts load); and no iframe; no dialog covers the page.
   Add a `flowchart LR` Mermaid block with the node
   `A@{ img: "https://example.com/m.png", label: "x", w: 60, h: 60 }` to the README and
   reload: its image is requested too, and with no `Referer` either, which the
   response’s `Referrer-Policy` (step 3) is what guarantees.
3. The page’s response carries `Content-Security-Policy` with
   `script-src 'self' 'nonce-…'`, `img-src 'self' data: https:`, and, as a header beside
   it, `Referrer-Policy: no-referrer`. In the console,
   `document.body.append(Object.assign(document.createElement("img"), {src: "http://example.com/x.png"}))`
   is refused by `img-src`, and no other policy violation is reported.
4. Open `README.md` itself, then **Guide**: the relative link opens `docs/guide.md` at
   the pin.
5. In the console, the repository’s own files are not code:
   `document.head.append(Object.assign(document.createElement("script"), {src: "/raw?path=g1-ZG9jcw%2Fg1-Z3VpZGUubWQ"}))`
   (any browsed file) is refused by `script-src`, and `/raw` answers such a request 403.
   Wiki links and embeds in a mirrored document show as plain text.
6. Serve the same folder as a trusted local folder (`metab "${QA_README}/work"`): the
   README renders with KPress’s full styling, and the response carries no policy.
7. Back on the mirror, open the Metabrowser menu and tick **Block remote images**. The
   page loads again and the box is ticked.
   Every image of the README from the web is a chip with its alt text, inside the link
   it was in: **Follow @ojoshe on X** still goes to `https://x.com/ojoshe`, and
   **tracker** is a link to its image; `docs/diagram.png` still shows.
   The network panel, cleared before the reload, shows no request to any origin but
   `127.0.0.1`. The response’s `Content-Security-Policy` now has
   `img-src 'self' data: https://avatars.githubusercontent.com`, and in the console the
   probe of step 3 with `https://example.com/x.png` is refused by `img-src`. Untick the
   box: the page loads again and the images are back.

**Pass:** every step as described.

**Fail:** any request to another origin while the box is ticked, a request with a
`Referer`, one over `http`, a KPress script loaded for the mirror’s README, an iframe, a
dialog over the page, a policy violation from the application itself, an empty link or a
link inside another around a badge, or a trusted folder that renders plainly.

### 5.9 Heading anchors and the table of contents on a mirror (no network)

A mirrored document gets github.com’s heading anchors and the page’s own table of
contents, since no KPress script runs under the untrusted profile.
Mirror a guide long enough to earn one, with a repeated heading and a raw heading
carrying an `id` of its own, and a file whose POSIX name holds a backslash:

```shell
QA_TOC="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-toc.XXXXXX")"
mkdir "${QA_TOC}/work"
{
  printf '# Guide\n\n[install](#install) [again](#usage-1) [odd](a%%5Cb.md)\n\n'
  for title in Install Usage Configuration Troubleshooting; do
    printf '## %s\n\n' "$title"
    for _ in $(seq 100); do printf 'Words about %s. ' "$title"; done
    printf '\n\n### Usage\n\nA nested section.\n\n'
  done
  printf '<h2 id="metabrowser">Raw heading</h2>\n'
} > "${QA_TOC}/work/GUIDE.md"
printf '# Odd name\n' > "${QA_TOC}/work/a\\b.md"
git -C "${QA_TOC}/work" init -q -b main
git -C "${QA_TOC}/work" add -A
git -C "${QA_TOC}/work" -c user.name=QA -c user.email=qa@example.invalid commit -q -m qa
git clone -q --bare "${QA_TOC}/work" "${QA_TOC}/origin.git"
uv --config-file uv.toml run --frozen metab "file://${QA_TOC}/origin.git" --no-open --port 8480
```

1. Open `GUIDE.md` at a width that shows the side rail.
   A **Contents** list sits beside the document: **Install**, **Usage**,
   **Configuration**, and **Troubleshooting**, each with a nested **Usage**, and no
   plain list of the same entries sits at the top of the document.
2. Scroll: the entry for the section at the top quarter of the pane is highlighted.
   Click **Troubleshooting**: the document scrolls to it and the address ends
   `#user-content-troubleshooting`.
3. In the console, `document.querySelectorAll("h1[id], h2[id], h3[id]")` lists only
   `user-content-` ids, the repeated heading as `user-content-usage-1`, and
   `document.getElementById("metabrowser")` is `null`.
4. Click **install** and **again** in the first paragraph: each scrolls to its heading.
   Replace the address’s fragment with `#install` and reload: the page scrolls to
   **Install**, as github.com does.
5. Narrow the window until the rail folds away and scroll down to the end: the toggle
   appears at the pane’s trailing edge and stays there at every depth.
   From the end of the document it opens the drawer over the pane, not the file tree,
   and an entry or the backdrop closes it.
   Repeat in the trusted folder of step 6.
6. Serve the working folder as a trusted folder (`metab "${QA_TOC}/work"`): **odd**
   opens `a\b.md` (the tree lists it as `a%5Cb.md`;
   `tests/test_markdown_backslash_links.py` runs this end to end).
   In the mirror, and in the folder served with `--untrusted`, **odd** is text with no
   address: the inert allowlist drops an escaped backslash.

**Pass:** every step as described.

**Fail:** a flat list of entries in the document, an `id` the document wrote, an entry
or link that does not scroll, a toggle that scrolls away with the document, or a KPress
script loaded for the mirror.

### 5.10 Switch branch or tag from the selector (no network)

Use the server from 5.6, or start it again the same way, with the origin in place.
From a second terminal, give the origin a branch without one file and a tag:

```shell
git -C "${QA_WORK}/work" switch -q -c qa-side
git -C "${QA_WORK}/work" rm -q README.md
git -C "${QA_WORK}/work" commit -q -m "QA side without the README"
git -C "${QA_WORK}/work" tag qa-tag HEAD~1
git -C "${QA_WORK}/work" push -q "${QA_WORK}/origin.git" qa-side qa-tag
git -C "${QA_WORK}/work" switch -q -
```

1. Click the fetched label at the foot of the navigation pane and wait for
   `Fetched just now`: the selector reads the mirror, so it shows only what a fetch
   brought.

2. The button under the navigation header reads `Branch: <default branch>`. Open it: the
   default branch is first with a `default` badge and is bold as the served one;
   `qa-side` is listed with its short commit.
   **Tags** lists `qa-tag`, newest tags first.

3. Type `side` in the filter: after a short pause only `qa-side` remains.
   Type `no-such-ref`: the list says no branches match.
   **Escape** closes the list and returns focus to the button; clicking elsewhere closes
   it too.

4. Open `README.md`, open the selector, and choose **Tags** then `qa-tag`: the page
   reloads on `README.md`, the button reads `Tag: qa-tag`, and the heading shows the
   tag’s commit.

5. Choose the branch `qa-side`: `README.md` is not on it, so the page reloads at the
   root. Choose the default branch again from a folder that exists on both: the page
   stays in that folder.

6. From the second terminal, check the listing and its bounds:

   ```shell
   BASE=http://127.0.0.1:8474
   curl -s "$BASE/api/source/refs?kind=tag&q=QA" ; echo
   curl -s "$BASE/api/source/refs?limit=1" ; echo
   curl -s -o /dev/null -w '%{http_code}\n' "$BASE/api/source/refs?kind=commit"
   ```

   **Pass:** the tag filter finds `qa-tag` regardless of case; `limit=1` answers one
   branch with `truncated: true` and the full `total`; the unknown kind answers `400`.

**Pass:** every step as described; the network panel shows `/api/source/refs` only after
the selector opens, and no request leaves `127.0.0.1`.

**Fail:** the list is empty after a fetch that brought refs; the served ref is not
marked; a switch keeps an address the new revision lacks, or drops one it has; the page
changes before a ref is chosen; a request fetches from the origin.

### 5.11 View file and View on branch from a diff (M03b and M08b; no network)

Build the mirror of `tests/diff_view_file_fixture.py`, whose commit IDs are the same on
every machine, and serve it:

```shell
QA_VF="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-viewfile.XXXXXX")"
PYTHONPATH="$PWD" uv --config-file uv.toml run --frozen python -m tests.diff_view_file_fixture "${QA_VF}"
uv --config-file uv.toml run --frozen metab "file://${QA_VF}/origin.git" --no-open --port 8476
```

`trunk` is `first` (`a5232ab93056`) then `second` (`6ac4c8b5eb94`), which the server
pins.
Open `http://127.0.0.1:8476/view/`, select the **Commits** tab, and click `second`.

1. The diff shows seven files, and each file bar offers at most one **View file**, for
   the side the commit makes: `README.md`, `latin1-�.txt` (a name that is not UTF-8),
   `added.txt`, and `src/old_name.py → src/new_name.py`, whose control opens the new
   path. `gone.txt`, which the commit deletes, has none, and neither do `link`, a
   symbolic link, and `vendor/lib`, a submodule: only a regular file’s side opens.
   No bar offers the parent’s side.
   Hovering **View file** on `README.md` says
   `Open README.md at 6ac4c8b5eb94, the commit this page shows`.

2. Click **View file** on `README.md`. The address becomes `/view/g1-UkVBRE1FLm1k`, the
   document reads `First line, changed.`, and the file header starts with the
   repository’s name, `origin`, while the navigation heading reads `origin`, the branch,
   and `6ac4c8b5eb94`. Back returns to the commit’s diff, and Forward to the file.
   Open the same **View file** in a new tab (Cmd-click or Ctrl-click, or copy the link’s
   address into one): the same file at the same commit.

3. Back to the diff, and click `first` in the **Commits** tab.
   A commit with no parent offers **View file** on each regular file, and each is the
   switch, since the page shows `second`: hovering one on `src/old_name.py` says
   `Switch to a5232ab93056 and open src/old_name.py`. Click it.
   The page reloads at `/view/g1-c3Jj/g1-b2xkX25hbWUucHk`, the navigation heading reads
   `origin a5232ab93056` and the button under it names `a5232ab93056`, the file is
   `src/old_name.py`, and the tree lists `gone.txt` and no `added.txt`.

4. Back, twice, to `second`’s diff.
   Each landing reloads once by itself and opens on the parent’s page: the heading reads
   `origin a5232ab93056`, the tree lists the parent’s files, and nothing says
   `Could not load files`. On `second`’s diff every **View file** is now the switch,
   whose tooltip says `Switch to 6ac4c8b5eb94 and open …`. Click **View file** on
   `latin1-�.txt`: the page reloads on `6ac4c8b5eb94`, the file reads
   `a Latin-1 name, edited`, and the button under the heading reads `Branch: trunk`
   again, not `Commit: …`.

5. Open `changes.patch` from the **Files** tab: a patch file’s bars have no View file
   control, because its two sides are not commits.

6. Back with nothing switched keeps the page.
   Open the commit’s diff again, scroll it, click **View file** on `README.md`, and go
   Back: the diff is where it was scrolled to, at once, and the network panel shows one
   `/api/source/status` request and no request for the page.
   From a second terminal, confirm the page is left to the browser’s cache:

   ```shell
   curl -s -D - -o /dev/null http://127.0.0.1:8476/view/ | grep -ci cache-control
   ```

   **Pass:** `0`. `explorations/history-landing/README.md` has the script that measures
   both landings in Chrome.

Then the pull request.
Serve the stand-in of 5.7 (`--serve 7 8475`), which pins pull request 7’s head,
`85fcb2fa9e77`, under its ref, and open `http://127.0.0.1:8475/pull/7/files`.

7. `docs/new.md`, which the pull request adds, and `src/app.txt` each offer one **View
   on branch**, a link, and nothing opens the merge base.
   Hovering it on `src/app.txt` says
   `Open src/app.txt at 85fcb2fa9e77, the commit this page shows`.

8. Click **View on branch** on `src/app.txt`. The file opens in the main view at
   `/view/g1-c3Jj/g1-YXBwLnR4dA` and reads `one` and `two`, with the file tree and tabs
   around it, and the button under the heading reads `Pull request: #7`. Back returns to
   Changes.

9. Open the button under the navigation header, which reads `Pull request: #7`, choose
   the branch `topic`, and open `http://127.0.0.1:8475/pull/7/files` again.
   Each **View on branch** is now the switch: hovering it on `src/app.txt` says
   `Switch to 85fcb2fa9e77, this pull request's head, and open src/app.txt`. Click it.
   The page loads `/view/g1-c3Jj/g1-YXBwLnR4dA` on the head, the file reads `one` and
   `two`, and the button reads `Pull request: #7`, not `Commit: …`.

10. A head that moved after the page was drawn.
    Choose `topic` again and open `/pull/7/files`. Within a minute, before the page
    refreshes its record, move the pull request’s ref in the store to its earlier head
    from a second terminal, as a force push would:

    ```shell
    QA_HOME="${QA_PR}/home"
    STORE="$(echo "${QA_HOME}"/repository-stores/*/repository.git)"
    HEAD7="$(git --git-dir "$STORE" rev-parse refs/pull/7/head)"
    git --git-dir "$STORE" update-ref refs/pull/7/head "$HEAD7^"
    ```

    Click **View on branch** on `src/app.txt`: nothing switches, the bar says
    `This pull request's head has moved; reload to see the newer changes.`, and the
    button under the heading still reads `Branch: topic`. **Browse code** says the same.
    Put the ref back with `git --git-dir "$STORE" update-ref refs/pull/7/head "$HEAD7"`.

**Pass:** every step as described; each switch sends one `POST /api/source/pin`, and the
refused one changes nothing; no console errors; no request leaves `127.0.0.1`.

**Fail:** a bar offers the old side, or a control on a deleted file, a symbolic link, a
submodule, a patch file, or in a served folder’s commit diff; a renamed file opens at
its old path; a link opens the file at another commit than its tooltip names; **View
file** or **View on branch** folds the file instead of opening it; Back after a switch
shows `Could not load files` or a page naming the commit served before the switch, or
reloads more than once; Back with nothing switched loads the page again or loses its
scroll position; the way back to a branch’s tip or a pull request’s head leaves the
selector on `Commit: …`; a refused switch moves the pin or opens a bare commit; any
control opens a page of its own without the tree, tabs, and ref selector.

A folder served from an ordinary Git checkout shows the same commit diffs with no View
file control: it has no file at a commit to open, only the working tree’s. Beside a
checkout whose `HEAD` is the pull request’s head, View on branch opens the working-tree
file instead; `tests/golden/cli-ui-diff-view-file.tryscript.md` covers it.

With the network, repeat steps 7 to 9 on the real pull request of 5.7, or on
`cli/cli#14128`, whose `internal/config/stub.go → internal/config/test.go` opens at its
new path on the head.

## Phase 6: HTML Trust on the Selected Commit

The selected commit must include the merged HTML trust implementation:

```shell
git merge-base --is-ancestor fd65812ba911e7fa0f6b5967d9240556c8c01c54 HEAD
```

Keep running from that commit so these checks exercise the actual combined build.

### 6.1 Automated HTML tests

```shell
uv --config-file uv.toml run --frozen pytest \
  tests/test_html_kind.py \
  tests/test_html_detect.py \
  tests/test_html_preview_js.py \
  tests/test_content_trust.py \
  tests/test_raw_passthrough.py \
  tests/test_raw_path_route.py \
  tests/test_capabilities.py
```

**Pass:** All selected tests pass.
`test_content_trust.py` pins sandbox headers on `/raw` and same-origin proof on `/api`.
`test_html_kind.py` pins preview-vs-source defaults and `--untrusted` /
`active_content=False` dropping preview.

**Fail:** Preview registered without the html plugin; `/raw` without the opaque-origin
sandbox; `/api` accepting a cross-site write.

### 6.2 Manual filesystem HTML (not acquired Git)

The HTML `--show` golden uses a throwaway `showroot`. Recreate that shape; do not serve
a `file://` pin.

```shell
HTML_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/mb-qa-html.XXXXXX")"
printf '<!doctype html>\n<title>Page</title>\n<p>Hello</p>\n' > "${HTML_ROOT}/page.html"
printf '<div class="card">hello</div>\n' > "${HTML_ROOT}/card.html"
uv --config-file uv.toml run --frozen metab "${HTML_ROOT}" --show page.html
uv --config-file uv.toml run --frozen metab "${HTML_ROOT}" --show card.html
uv --config-file uv.toml run --frozen metab "${HTML_ROOT}" --untrusted --show page.html
```

**Pass:** `page.html` is `kind: html`, views `preview (default, key P), source (key S)`.
`card.html` is `kind: html`, views `preview (key P), source (default, key S)`.
`--untrusted` drops preview, leaving `source (default)` with no key, since one view has
no other tab to switch to.
No `Serving` on `--show`.

**Fail:** Both files default to preview; `--untrusted` still offers preview; html files
still classified as catch-all `text`.

`--untrusted` is also `METAB_UNTRUSTED=1`. `--no-active-content` /
`METAB_ACTIVE_CONTENT=0` is the individual script switch.
See the [command-line guide](../../reference-cli.md).

### 6.3 Optional: local filesystem serve for `/raw` headers

Serving **this fixture directory** is v0.10 local browse, not acquired Git.
Skip if the environment has no way to issue HTTP. Do not point the server at a cache
store.

```shell
# On the selected commit. Stop the process when done.
uv --config-file uv.toml run --frozen metab "${HTML_ROOT}" --no-open
# Then GET /raw/page.html and require the opaque-origin sandbox headers
# pinned by tests/test_content_trust.py. Do not use a browser that the
# runbook cannot drive as a substitute for those assertions.
```

**Pass:** `/raw` carries the sandbox CSP from that test module.
`/api` rejects cross-origin writes.
The process is stopped.

**Fail:** `text/html` on the application origin with no sandbox; `/api` invoked from the
preview origin.

Check 7 of 3.4 looks at the preview frame itself in a browser.
On a host without one, record the frame as untested, not as a pass.

## Phase 7: What This Runbook Cannot Test

These are documented product gaps or environment limits.
Do **not** file beads for them unless the run shows **wrong** behavior (for example, ssh
was acquired or served, or a served pin ran a script).

| Item | Why it is out of scope here |
| --- | --- |
| ssh acquire and serve | Closed; refuse is the test |
| The browser’s view of a pending URL selection | It needs an origin that is slow or missing while the page is open. `tests/golden/cli-github-url-waits.txt` pins the states: a page opened while the selection waited goes to it when the fetch finds it, and the freshness row says when it is not on the origin or could not be fetched, with a Retry for the second |
| Inline review anchors and broader checkout attachment/rebind workflows | These remain future scope in the plans. The Pulls list and checkout-backed PR review are implemented and covered above; the pull-request page is 5.7 |
| The Hosted Review Format and provider-resource code | Removed from the stack in #246; kept, unmaintained, on the `reference/v012-hosted-review` branch |
| Archive containers | `mb-380k` |
| HTML preview on a pin | A pin never offers Preview. Check 7 of 3.4 covers the preview frame on a folder, and 6.3 its response headers |
| Below-floor acquire success | Forbidden; a Git below the floor must refuse (2.4) |
| A private repository, and revoked access | They need a private repository of the operator’s own; Part 4 of the walk-through |
| Paint in Safari and Firefox | Only a person can look; Part 4 of the walk-through |
| A live rate limit | Costly to force against GitHub; `tests/golden/cli-github-pull-refresh.txt` pins `rate_limited` |
| Overlay / `watch_backends` host differences | Investigate separately; record any unresolved failure |
| Tagging and releasing 0.12.0 | `mb-4bd2`; this runbook does neither |

## Hunt List (File a Bead Only for a Real Defect)

While executing, treat these as bugs if they happen:

- Wrong refuse string (transport or mode mismatch)
- HTTP 500 or a traceback instead of `CLIError`
- Missing `--api` `subject` on a pin (`git_revision` expected)
- `Serving` or a bound port on `--no-serve` / `--show` / `--api` / `--check-api`
- A served pin whose heading is blank, whose `/api/cache/…` answers 200, whose `/raw`
  lacks the sandbox or carries `allow-scripts`, or whose pages request another host
- A refresh that moves the page without **Switch**, blocks a request, or leaves a ref
  half-updated; a commit a reader pinned that becomes unreadable after a refresh
- Cache directory created on a refuse (ssh, a refused GitHub URL, walk, `--allow-edits`,
  below-floor Git)
- A GitHub token offered to a host other than github.com, or a token or query string
  echoed in an error
- An orphaned Git process after Ctrl-C, a terminal hangup, or `SIGTERM`
- Filesystem `--show` failing on this repository’s real paths
- Pin `--show` / `--api` failing on those same paths when Git meets the floor
- Cache inspect exposing origin objects through `/api/tree` on a cache route
- A cache, store, or staging path anywhere but the three places that may name one: the
  `location` of `/api/source/status`, a served mirror’s headings and their tooltips, and
  the cache directory in stderr’s `cloning …` and `using the clone …` lines
- A served mirror headed by a commit ID in place of the repository’s name
- A first clone that prints nothing for more than about ten seconds while it runs
- An existing folder refused because its name looks like a source, or a `scheme://`
  argument served as a folder
- An unreadable folder walked or served as an empty tree
- A copy, Load more, or print button in a built-in view that does nothing when clicked
- `metab --doctor` reporting OK on a damaged installation

File a defect under the v0.12 epic, `mb-hall`, with the release label:
`tbd create "<title>" --type bug --parent mb-hall -l release:v0.12.0`. Run
`tbd list --parent mb-hall --status open` first, to add to an open bead rather than file
a duplicate.

The beads that built these areas are closed.
Read them for what was decided, and name the relevant one in a new bead instead of
reopening it: `mb-z335` (Git-tree source and pin), `mb-3bna` (source session), `mb-h51g`
(acquisition), `mb-cun0` and `mb-d658` (HTML `/raw` sandbox and its publication),
`mb-doao` (serving a pin), `mb-99ub` (forced untrusted profile), and `mb-g5je` (served
`/raw` references). `mb-k7zy` is the roadmap epic above the release, not a parent for a
defect. Do not start `mb-380k` (archive containers), and do not close product beads from
a QA run.

Record pass/fail in the pull request or the QA bead.
Do not rewrite this procedure into a changelog of one host’s run.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
