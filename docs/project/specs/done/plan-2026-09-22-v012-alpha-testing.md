# Plan: v0.12 Alpha Testing and Stack Acceptance

**Status:** Complete.
0.12.0 was tagged at `main` `87b8ec81` and published on GitHub and PyPI on 2026-11-09,
with the timed previous-release comparison and the remaining owner QA deferred to their
open beads; [Landing status](#landing-status) names them.
The [release-preparation record](../../qa/qa-2026-11-07-v012-release-preparation.md)
holds the candidate qualifications and installation evidence.
T0 through T2 were run on 2026-09-24 in the scope of the
[thin-mirror plan](plan-2026-09-23-v012-thin-mirror.md), and
[QA: v0.12 alpha acceptance](../../qa/qa-2026-09-24-v012-alpha-acceptance.md) records
the results.

## Outcome and Scope

An operator should be able to paste a GitHub repository, branch, file, or pull-request
URL, inspect the intended immutable content, and reopen previously acquired content
offline. A directly addressed PR must work without first populating a discovery index.
Tests must prove the installed application path as well as the individual contracts.

The initial implementation was one linear chain of pull requests above `main`, linked on
GitHub as [stack 218](https://github.com/jlevy/metabrowser/stack/218). The later feature
landings are recorded under [Landing status](#landing-status).
0.12.0 was tagged from `main` at `87b8ec81`, and the QA runbook’s
[Pins](../../qa/qa-2026-09-19-v012-repository-library.md#pins) section selects the
commit for any later run.
`mb-4bd2`, which coordinated the release, and `mb-n2ro`, which coordinated the landing,
are closed.

The [thin-mirror plan](plan-2026-09-23-v012-thin-mirror.md) records the initial v0.12
design. The [Pulls tab](plan-2026-10-01-github-pulls-tab.md) and
[checkout review](plan-2026-11-02-pr-review-mirror-and-checkout.md) plans extend its
scope with discovery, local checkout comparisons, explicit recovery, and optional
native-stack metadata.
The [repository plan](../active/plan-2026-08-11-open-repo-from-git-url.md) and
[GitHub plan](../archive/plan-2026-08-27-github-provider-and-pull-requests.md) are
background for the foundation it kept.
This plan owns the testing milestones, the evidence requirements, and the landing
checklist. Reviews and run results belong on PRs, beads, and QA records, not in this
procedure. Tooling maintenance, including tbd releases or shortcut cleanup, is not a
prerequisite for these product milestones.

## Feature Coverage

The states below describe implementation, not release approval.
**Implemented** means the selected source revision provides the capability; it does not
establish merge or release approval.
**Retired** means the thin-mirror plan replaced the design; **deferred** means the
capability remains outside the implemented scope.
Later owner decisions expanded the original discovery and checkout scope; the rows below
distinguish those features from still-deferred review anchors and SSH.

| Feature / owning phase | State | What works and what remains | First useful test |
| --- | --- | --- | --- |
| Local browsing and Git history/diffs | Released baseline | Filesystem Markdown, structured data, images, binary content, Git history/detail and diff infrastructure remain available | T0 browser regression |
| HTML trust foundation | Built on `main` | Sandboxed raw responses, same-origin API proof and `--untrusted` exist; every new acquired-content entry point must apply them | T0 regression; T1 acquired-content isolation |
| Repository design and hosted-review records / 0–0D | Removed from the stack (2026-09-30) | The identity, source binding, repository/PR/comment/review/thread/check records, schemas, validators, corpora, installed contract discovery, and coverage oracle are kept, unmaintained, on the `reference/v012-hosted-review` branch, tagged `reference/v012-hosted-review-2026-09-30`; pull-request data is the GitHub plugin’s JSON records | None on this stack |
| Private cache format / 1A | Implemented | Owner-only POSIX home, `f01` records, locks, safe publication, the staging sweep, and cache-inspection routes exist; nothing deletes a published store; Windows storage fails closed pending ACL support | T0 cache and recovery tests |
| Mirror acquisition / 1B-a, thin-mirror steps 2 and 5 | Implemented | Fresh `file://` or `https://` acquisition without an admitted lender makes a full clone; an admitted checkout can lend objects to an overlay. Both modes serve pinned revisions without a worktree. Healthy published stores are reused offline; a refresh runs under the store’s fetch side lock | T0 real CLI; M02 and M05 |
| Source sessions and content readers / 1B-b | Implemented | Attached filesystem and immutable Git subjects share capability-aware routes and bounded plugin content readers | T0 CLI/API and local browser regression |
| Immutable Git revisions and serving / 1B-c, steps 3 and 4 | Implemented | Byte-safe paths, full-OID trees, batch readers, and a lock-free pin open serve `--show`, `--api`, `--check-api`, and the browser under the forced untrusted profile; a background refresh offers a newer revision, and the pin switches to a branch, tag, or commit; `--walk` refuses a Git source by design | T0 pin and content tests; M03 to M06 |
| GitHub URL reduction and selection / step 5 | Implemented | Repository, tree, blob, commit, raw, and pull-request URLs reduce to a source, ref, path, and lines; a slash-containing ref splits against the mirror’s refs; any other shape is refused with a typed error | M02 |
| GitHub authentication / steps 5 and 6 | Implemented | `gh` is Git’s credential helper for github.com and the API client, so Metabrowser reads no token | M10 |
| Pull-request data and page / steps 6 and 7 | Implemented | One validated JSON record per pull request from `gh api`, `refs/pull/<n>/head`, merge-base Files changed, conversation, reviews, review comments, and checks, reopened offline | M07 to M11 |
| View file from a diff | Implemented | Managed immutable sources offer View file at either side of a change. Folder PR comparisons retain their filesystem root and do not expose managed-source View file or Browse code controls | M03 and M08 |
| Untrusted Markdown, line anchors, and heading anchors | Implemented | Inert Markdown and a Content-Security-Policy for untrusted sources, `#L` anchors and `?plain=1`, and `user-content-` heading ids | M06 and the record’s round-2 rows |
| Background object convergence / 2B | Retired design | Generic partial-clone convergence is not implemented. Borrowed stores can lose objects; explicit Files Refresh repairs observed failures when the origin can supply them, without writing to the checkout | Checkout repair and corruption regressions |
| Selected-ref jobs, credential leases, provider binding, snapshots, and rebind / 2B and 3A | Retired | `git fetch`, the `gh` credential helper, and one record per pull request replace them | None |
| PR discovery, navigation, and checkout-backed comparisons | Implemented successor | Open/Closed/All catalog windows, direct numbered PR pages, changed-file navigation, and automatic comparison preparation when opening Changes on a recognized checkout | M12 and the current PR QA session |
| Native GitHub stack membership | Optional implemented enrichment | One bounded repository snapshot supplies known ordered membership; absent tooling or API access does not block ordinary PR reading | Optional-stack QA session |
| Review anchors / 4C; SSH; provider rebind | Deferred | The original provider-neutral workflow is not implemented | M10b and M13 remain deferred |

The plans also retain these separate or later features:

| Feature | Scope and test boundary |
| --- | --- |
| Working-tree status and working-tree diffs | Separate attached-filesystem work; existing history/diffs do not complete the status panel, and status does not gate a worktree-free source |
| Full repository catalog and management | Later than the initial slice: coordinated refresh/repair/purge, size accounting and discarded-object compaction; basic inspection is already built |
| Repository chooser and session switching | Later catalog UI, recent/favorite/offline states and per-repository selection restoration; source-session primitives are already built |
| Very-large repositories | Later measured acquisition, shallow/progressive deepening and honest truncation/blame behavior |
| Issues and timelines | Later Phase 5 records, acquisition and views |
| Stacked PR browsing | Later Phase 6 derived relationships, adjacent comparisons and navigation; distinct from using a PR stack to deliver this work |
| Hosted releases and assets | Later sibling contracts, direct acquisition/views and discovery; asset bytes remain on demand |
| GitLab | Later adapter after the GitHub-first contracts and views |
| Automatic eviction | Deferred until measurements justify a policy |

SSH is deferred (`mb-bi2c`) and does not gate v0.12. Remote GitHub writes and cached
worktree materialization are non-goals.
Representing an LFS pointer or gitlink does not promise automatic LFS downloads or
submodule checkouts.

## Mechanical Mergeability and Product Readiness

Green CI on `main` does not complete the acceptance work in this plan, and neither did
the merge. Keep outstanding product findings in their beads, and keep the release
decision independent of those GitHub flags.

## Delivery

Foundation stabilization is [#226](https://github.com/jlevy/metabrowser/pull/226), whose
reviewed green head is recorded in `mb-j439`. The work above it follows the thin-mirror
plan, whose [Delivery](plan-2026-09-23-v012-thin-mirror.md#delivery) section maps each
step and follow-up to its pull request, all of them merged.

The milestones and manual matrix below apply wherever the thin-mirror plan keeps the
capability; rows for a deferred capability say so.

## Testing Milestones

| Milestone | Entry condition | User-visible acceptance | Current availability |
| --- | --- | --- | --- |
| T0: local Git foundation | Selected commit, supported Git, isolated cache directory | Acquire a `file://` origin, reopen its default full OID, inspect files/tree through `--show` and `--api`, and preserve local browsing | Passed: foundation acceptance in #226 and M01 in the acceptance run. Rerun it with the quick start below and the [foundation QA runbook](../../qa/qa-2026-09-19-v012-repository-library.md) |
| T1: repository URL alpha | URL open and serving, ref and path selection, and trust integration (thin-mirror steps 3 to 5) | Open repository/tree/blob/commit/raw URLs; view content, history, and diffs; preserve slash-containing refs and path/line intent; reopen cached content offline | Passed in the acceptance run and its reruns; M03’s base and head files pass in the rerun on View file |
| T2: direct PR alpha | T1 plus `gh` pull-request records and the pull-request page (steps 6 and 7) | Paste a PR URL; read its description, review/check state, changed files, and pinned comparison; reload and reopen offline | Passed in the acceptance run and its reruns, M08’s base and head files included, except M10’s private and revoked cases, which are blocked for lack of a private fixture |
| T3: discovery and navigation | Pulls catalog and numbered PR routes | Exact provider totals, resumable metadata backfill, bounded displayed windows, direct selection outside the window, and no implicit checkout acquisition | Implemented; validate M12 on the selected artifact. Inline review anchoring remains separate |

T2 was the original thin-mirror landing milestone.
Current acceptance also covers the implemented T3 discovery/navigation and checkout
paths; SSH and review anchoring remain separate deferred capabilities.
Release authorization remains with the user.
A T0 build must be described as a foundation test build, not as GitHub URL or PR
support.

## Suggested Testing Walkthrough

1. **Select the build.** Follow the exact-commit checkout procedure below, install the
   locked dependencies, and record the build and tool versions.
   Use an isolated cache directory for acquisition tests.
2. **Check the existing browser first.** Run
   `uv --config-file uv.toml run --frozen metab ./tests/manual-fixtures --no-open`, open
   the printed URL, and perform M01. Stop that server with Ctrl-C when finished.
   Separately browse the checkout as a filesystem root to inspect its existing Git
   history and diffs. This exercises the local browser, not URL acquisition.
3. **Exercise the new Git foundation.** Run the T0 quick start: cold acquire, warm
   reuse, nested file/tree inspection, then rename the origin and reopen cached content.
   Compare the full OID and file content at each step.
4. **Probe the foundation failures.** Continue through the foundation QA runbook for
   below-floor Git, read-only home, corruption/recovery and refusal behavior.
   The pin modes must report the same one-line errors as `--no-serve` (`mb-sumg`, fixed
   in #226); a traceback or a path in the message is a failure.
5. **Test real repository URLs.** Run M02–M06 through the installed CLI and a browser:
   URL intent, relative links, concurrent branches, offline restart and acquired-content
   trust. Ordinary public repository browsing does not need the GitHub API.
6. **Test one PR completely.** Run M07–M11 from a cold home, then warm/restart/offline.
   Inspect both sides of changed files, test private access when a private fixture
   exists, and interrupt a refresh.
   This completes T2, the release milestone.

Run M12 for the implemented discovery/navigation path and use the
[current PR QA session](../../qa/qa-2026-09-19-v012-repository-library.md#410-pull-request-data)
for managed and checkout-backed comparisons.
M10b and M13 still describe deferred provider-rebind and inline-anchoring work.

At each stage, run its automated scenarios before manual browsing, then capture the
actual browser results.
Repeat the relevant regressions when a later layer changes a shared path.

## Choose and Record the Integration Build

Pin `origin/main`, or for a proposed fix its reviewed head, as
[Pins](../../qa/qa-2026-09-19-v012-repository-library.md#pins) in the QA runbook shows.
Do not reset an existing development branch or test a stale local tracking ref.

```shell
git fetch origin main
ALPHA_HEAD="$(git rev-parse origin/main)"
ALPHA_WORKSPACE="$(mktemp -d "${TMPDIR:-/tmp}/metab-alpha.XXXXXX")"
git worktree add --detach "$ALPHA_WORKSPACE/checkout" "$ALPHA_HEAD"
cd "$ALPHA_WORKSPACE/checkout"
git rev-parse HEAD
make install
uv --config-file uv.toml run --frozen metab --version
git --version
node --version
gh run list --repo jlevy/metabrowser --branch main --commit "$ALPHA_HEAD" \
  --json workflowName,status,conclusion,url
```

Record the exact head, base, current `main`, OS, Git, Python, Node, browser, installed
version, and fixture identity with each run.
A development version derived from the last tag is not a v0.12 release; use its commit
identity to identify the build.
Refresh this evidence after a head or base changes.

## T0 Quick Start: Real Git and the Real CLI

Run this from the selected checkout on a Git version admitted by
`ACQUISITION_PATCHED_TRACKS` in `src/metabrowser/git/process.py`. A refusal on an older
Git is valid negative evidence, but does not pass acquisition.
These commands do not patch the version check or use a CLI test double.

```shell
QA_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/metab-alpha-fixture.XXXXXX")"
QA_ROOT="$(cd "$QA_ROOT" && pwd -P)"
git init --quiet --initial-branch=main "$QA_ROOT/origin"
git -C "$QA_ROOT/origin" config user.name 'Alpha Fixture'
git -C "$QA_ROOT/origin" config user.email 'alpha@example.invalid'
mkdir "$QA_ROOT/origin/docs"
printf '# Alpha fixture\n\n[Guide](docs/guide.md)\n' > "$QA_ROOT/origin/README.md"
printf '# Guide\n\nPinned content.\n' > "$QA_ROOT/origin/docs/guide.md"
printf '{"answer":42}\n' > "$QA_ROOT/origin/data.json"
git -C "$QA_ROOT/origin" add .
git -C "$QA_ROOT/origin" commit --quiet -m 'Add alpha fixture'
QA_OID="$(git -C "$QA_ROOT/origin" rev-parse HEAD)"
QA_URL="file://$QA_ROOT/origin"
export METABROWSER_CACHE_DIR="$QA_ROOT/home"
test ! -e "$METABROWSER_CACHE_DIR"

uv --config-file uv.toml run --frozen metab "$QA_URL" --no-serve
uv --config-file uv.toml run --frozen metab "$QA_URL" --no-serve
uv --config-file uv.toml run --frozen metab "$QA_URL" --show README.md
uv --config-file uv.toml run --frozen metab "$QA_URL" --show docs/guide.md
uv --config-file uv.toml run --frozen metab "$QA_URL" --show data.json
uv --config-file uv.toml run --frozen metab "$QA_URL" --api '/api/tree?depth=2'
uv --config-file uv.toml run --frozen metab "$QA_URL" --api /api/index/progress
uv --config-file uv.toml run --frozen metab "$QA_URL" --api /api/cache/sources
```

**Pass:** Both acquire calls identify the same store and `QA_OID`; the shows expose the
correct kinds and GitPath selections; the tree contains the nested guide and JSON file;
progress identifies a complete Git revision.
No data-mode command prints a serving banner, binds a port, or exposes a private cache
path.

Prove the cache hit does not need its origin, and that a bare path still follows local
filesystem semantics:

```shell
mv "$QA_ROOT/origin" "$QA_ROOT/origin-offline"
uv --config-file uv.toml run --frozen metab "$QA_URL" --no-serve
uv --config-file uv.toml run --frozen metab "$QA_URL" --show docs/guide.md
uv --config-file uv.toml run --frozen metab "$QA_ROOT/origin-offline" --show README.md
```

**Pass:** The first two commands reuse the original store/revision without the origin;
the third opens an ordinary filesystem selection.
The store is a full clone, so every read works with the origin gone; this proves
local-origin reuse, not GitHub transport.

For refusal, read-only-home, recovery, and HTML regression procedures, continue with the
[foundation QA runbook](../../qa/qa-2026-09-19-v012-repository-library.md).
An `ssh` source and `--walk` on a Git source must still refuse; a `file://` or
`https://` source serves and answers `--show`, `--api`, and `--check-api`. Change those
expectations only in the implementation PR that adds the capability and its acceptance
evidence.

## Automated Evidence

Run `make verify` on the selected commit.
It owns formatting, types, parity, Python and browserless tests, CLI goldens, dependency
audits, package inspection, and installed-wheel smoke tests.
A focused pass speeds diagnosis but does not replace that gate.

The current focused foundation lane is executable now:

```shell
uv --config-file uv.toml run --frozen pytest \
  tests/test_cli_acquire.py \
  tests/test_cli_cache_acquire_golden.py \
  tests/test_cli_cache_recovery_golden.py \
  tests/test_cli_git_pin_golden.py \
  tests/test_cli_no_serve_surface.py \
  tests/test_cache_acquire.py \
  tests/test_git_tree_source.py \
  tests/test_git_revision_content_routes.py \
  tests/test_git_revision_open.py \
  tests/test_git_full_clone_acceptance.py \
  tests/test_source_session.py \
  tests/test_content_trust.py
```

Several acquisition tests patch `require_acquisition_git` so the suite runs on older CI
Git. Keep those deterministic tests, but do not count them as proof of an unmodified
installed CLI on the minimum admitted Git.
That proof is the `admitted-git` CI job, which runs `make test-admitted-git` with
nothing patched on each Git release the job’s matrix builds.

### Add coverage with each implementation PR

These are acceptance obligations, not names of test commands that already exist.
Use existing pytest, tryscript, production JavaScript sessions, and installed-wheel
harnesses; do not introduce a second test framework merely for the alpha.

| Owning step | Efficient automated scenario | Assertion that makes it meaningful |
| --- | --- | --- |
| Foundation stabilization | Multi-entry CLI pin golden: nested directories, distinct kinds, nonempty filtered trees, history and comparison | Actual membership, ordering, counts, selections, typed unsupported states, and content (`mb-3z4d`) |
| Foundation stabilization | Same injected acquisition failure through `--no-serve`, cache API, pin API, and `--show` | Consistent sanitized user error and exit status; no traceback or staging-path disclosure |
| Foundation stabilization | Two processes reading distinct OIDs while an acquisition publishes or recovers | Immutable reads survive; no shared checkout/index; cancellation releases resources; lock contention cannot stall a serving event loop (`mb-677z`) |
| Steps 3 and 5: URL open | Installed CLI subprocess → URL reducer → acquisition → server → request | Correct selected object/path, mandatory untrusted profile, real lifecycle teardown, typed cold-cache errors |
| Steps 4 and 5: selected refs | Slash-containing branch, encoded path, branch advancement and two simultaneous subjects | Exact full OID per subject, no ambient `HEAD` substitution, no checkout mutation, no silent branch fallback |
| Step 5: credential helper | `git credential fill` against conflicting ambient configuration | Only `https://github.com` reaches `gh`; the user’s global helpers are cleared, and no other host gets a helper |
| Step 6: `gh` runner | Deterministic fake `gh` process → runner → pull-request record → CLI model | Bounded bytes/pages/time; missing `gh` or login, 403/404, rate limit, cancellation, and invalid payloads remain distinct |
| Step 6: pull-request record | PR from a fork or a deleted fork; force-push between observation and fetch | Record OIDs and content agree or return an explicit unavailable/stale state |
| Step 7: pull-request page | Production browserless lifecycle and CLI route goldens, then wheel subprocess E2E | Address parse/format, reload selection, back/forward model, disposal, document/diff identity, offline state and truncation agree |

A deferred capability gets its coverage rows when it is planned.

Keep complete normalized transcripts and add assertions for important relationships; do
not wildcard full OIDs, counts, or fixture values that can be pinned.
New routes and functional aspects need evidence in the
[parity map](../../architecture/arch-views-models-routes.md) in their owning PR.
Fixtures should be small and synthetic.

## Manual End-to-End Matrix

Run a row only after its entry condition exists.
Mark an unavailable feature **blocked**, not passed or silently skipped.
Use one public fixture repository with a known branch, commit, file, and PR; record
immutable OIDs and the observation time so a changing live repository cannot invalidate
the result unnoticed.
Use an operator-owned private fixture for private-access testing; keep its identifiers
and contents out of committed docs and logs.

| ID / milestone | Operator action | Required result |
| --- | --- | --- |
| M01 / T0 | Start the local manual corpus; open Markdown, source, JSON/JSONL, image, binary and HTML; use narrow/wide panes and both themes | Existing views, local Git history/diffs, links, focus and selection remain usable; no unexpected console/network errors |
| M02 / T1 | Paste repository, `/tree/`, `/blob/`, commit and raw URLs, including a branch containing `/` and a path containing spaces/Unicode | Correct repository, full OID, path and supported line intent; ambiguous or rejected addresses have a recoverable explanation |
| M03 / T1 | Follow relative Markdown links and open base/head files from a diff; reload, copy link, back/forward and open a second tab | Selection and revision survive each action; content never silently switches to default `HEAD` |
| M04 / T1 | Open two different branches concurrently; inspect the origin checkout and its `.git` before/after | Stable independent views; no branch/index/worktree writes to the user checkout |
| M05 / T1 | Warm content, stop the process, disable network access for the test process, restart and reopen | Same cached OIDs/content with honest offline state; unavailable uncached blobs are distinct from missing files |
| M06 / T1 | Browse acquired hostile HTML/Markdown with a populated cache; try preview-origin API access | Forced untrusted profile; no unintended executable preview/plugin loading, no cache metadata access from the preview origin |
| M07 / T2 | Paste a direct PR URL into a cold fixture home, with no PR index | PR title/body/status/check/review summaries and selected diff render; direct addressing succeeds independently of discovery |
| M08 / T2 | Open an unchanged and changed Markdown file at both PR base and head; inspect binary/rename/deletion entries | Files and comparisons use recorded OIDs; unsupported/unavailable content is explicit |
| M09 / T2 | Warm one PR, restart offline, then open the PR and its diff | Cached metadata and content agree; freshness, partiality and missing refs are visible; no unnecessary credential lookup on cache hits |
| M10 / T2 | Exercise a private fixture, an unauthorized fixture, missing `gh`/login, revoked access and a rate-limited fixture | Clear typed recovery, no interactive login on a request path, no token/private payload in diagnostics, no principal mixing |
| M10b / T2 | Bind a disposable attached checkout, change its remote to a different fixture repository, then use the explicit rebind operation | **Deferred; not run for v0.12.** Automatic rebind refuses; explicit recovery identifies the new repository and disposes of the old binding without presenting old snapshots as new content |
| M11 / T2 | Cancel or restart during refresh; revisit the previously complete PR | Prior snapshot remains usable; cancelled work does not publish mixed or regressed state |
| M12 / T3 | Filter Open/Closed/All, expand the display window, resume a partial catalog, and directly open a PR outside the window | Exact provider totals and cached counts stay distinct; cached reads do not fetch, background pages yield to selected work, and direct selection does not falsify the list. On a checkout, Conversation can load without acquiring a store. Opening Changes prepares a missing comparison automatically |
| M13 / T3 | Inspect resolved, unresolved, outdated and unmappable review threads | **Deferred; not run for v0.12.** State remains explicit; no invented line placement or disappearing thread |

Use real browser evidence for layout, browser history, iframe origin isolation, CSP,
keyboard focus, and platform behavior.
Keep deterministic selection and lifecycle logic covered by production-module
browserless sessions as well.
A screenshot alone does not prove source identity, networking, or cache correctness.

The live GitHub smoke is read-only: open a small bounded set of existing resources.
Creating fixture repositories/PRs, posting reviews/comments, or changing permissions is
fixture preparation, separate from running the read-only smoke.
Record those prerequisites explicitly when a live case needs them; deterministic CI
fixtures cover failure cases that are costly to force against GitHub.

## Recording Results and Landing

For each run, attach the following to the pull request under test or the QA bead:

- Exact commit and current `main`, installed wheel/version, platform/tool versions,
  fixture revision/PR and observation time.
- Scenario ID, command or browser action, expected and actual result, and **pass / fail
  / blocked / not run**. Record skips with their reason.
- Full normalized CLI result, relevant browser screenshot/console evidence, and the CI
  run links. Keep credentials, private fixture data and personal paths out of public
  evidence.
- For a failure, the owning phase/PR, a bead, reproduction and acceptance test.
  Reuse existing findings instead of filing duplicates.

A candidate clears its milestone only after the required rows pass on the installed
artifact with unmodified production entry points.
For a preliminary release, also build and install its wheel in a clean environment and
repeat the cold/warm/offline path and the relevant browser rows.
`make build` supplies the baseline installed-wheel checks; the feature-specific
installed scenarios above must extend that evidence.

Before tagging 0.12.0, resolve or explicitly disposition every finding, reconcile
beads/specs, and confirm green CI on the exact commit to be tagged.
The [release checklist](../../../dev-publishing.md#release-checklist) is the procedure.
Tag only after the agreed milestone has passed and the user authorizes the release; this
testing plan performs neither.

### Landing status

**Release, 2026-11-09.** The user approved 0.12.0 from
[`main` at `87b8ec81`](https://github.com/jlevy/metabrowser/commit/87b8ec812774bb12a4d9f5f29901719b8b66d323)
and its complete notes.
The tag and the
[GitHub release](https://github.com/jlevy/metabrowser/releases/tag/v0.12.0) are at that
commit, and the
[publish workflow](https://github.com/jlevy/metabrowser/actions/runs/42653937221) passed
the tagged full verify, PyPI trusted publication and smoke checks.
`mb-4bd2` records the published file hashes and the post-publication checks.
It closed with five of its blockers deferred by the owner and still open:

- the landing gate’s data and browser differentials against v0.11.0 (`mb-2g6f`, with
  `mb-cz5s` under it);
- the attribution of the folder comparison of more than 50 files to the release commit,
  and its owner acceptance (`mb-8pyc`); the comparison itself passed on `a5390794`,
  whose tree is the tag’s;
- the timed previous-release comparison, step 3 of the release checklist (`mb-cf6y`);
- the full QA runbook on an installed wheel (`mb-m20f`);
- the checks only a person can make (`mb-etqi`).

The [release-preparation record](../../qa/qa-2026-11-07-v012-release-preparation.md)
holds the reviewed sources, candidate qualifications and installation evidence.
The dated entries below preserve their original source and acceptance scope.

**Integration checkpoint, 2026-11-07.** The product stack and its reviewed presentation
and preparation follow-ups merged in
[stack 331](https://github.com/jlevy/metabrowser/stack/331), through
[#330](https://github.com/jlevy/metabrowser/pull/330), at
[`main` `d33550455`](https://github.com/jlevy/metabrowser/commit/d33550455d1a44bb275d5e71492f9bdbc682f0c5).
The landed tree exactly matches reviewed and gated tip `519c33239`, retained as an
ancestor.

**Product-stack landing, 2026-11-07.** All 28 product layers in
[stack 302](https://github.com/jlevy/metabrowser/stack/302), through
[#327](https://github.com/jlevy/metabrowser/pull/327), are merged on
[`main` at `68534af93`](https://github.com/jlevy/metabrowser/commit/68534af933f0fcb38a5d81d62691bb42732d58ab).
The landed tree exactly matches the reviewed and gated tip `6cf001cdf`, which remains an
ancestor. The
[integration review](https://github.com/jlevy/metabrowser/pull/327#pullrequestreview-5816169303)
records the final findings and their dispositions.
[Main CI](https://github.com/jlevy/metabrowser/actions/runs/42439267509) passed all nine
jobs. The
[release-preparation record](../../qa/qa-2026-11-07-v012-release-preparation.md) tracks
post-landing verification, installation, current comparisons and outstanding release
acceptance. Earlier observations below retain their original source pins.
The user authorized feature merges and release preparation; tagging and publication
still require explicit approval.

**Feature landing, 2026-11-04.** The feature layers through
[#283](https://github.com/jlevy/metabrowser/pull/283) and
[#295](https://github.com/jlevy/metabrowser/pull/295) landed on
[`main` at da87bb13](https://github.com/jlevy/metabrowser/commit/da87bb13c4434324af576b554711278139621b6b).

**Integration checkpoint, 2026-11-04.** The later changed-file account-publication fix
in [#297](https://github.com/jlevy/metabrowser/pull/297), reviewed at
[`cc93c132`](https://github.com/jlevy/metabrowser/commit/cc93c1320e097768836089f77068f9e665333ac4),
is merged into
[`main` at afaf38b8](https://github.com/jlevy/metabrowser/commit/afaf38b85a83443e25002765203c216bd11f8dfa).
The
[postlanding integration review](https://github.com/jlevy/metabrowser/pull/297#pullrequestreview-5770654024)
records the source reconciliation and acceptance provenance for this current commit.
The account-publication finding is resolved.
The review reconciles the tested source and installed-artifact evidence to this main by
exact tree identity; those earlier executions are not relabeled as reruns.
[Main CI](https://github.com/jlevy/metabrowser/actions/runs/41852239825): all nine jobs
passed on this actual main commit.
0.12.0 is not yet tagged or released.

Prelanding full-suite, installed-wheel, browser and performance runs retain their exact
commits and artifacts in the linked reviews and QA records.
A history-only merge or source-tree equality check does not rerun those tests.
This landing record does not complete the remaining release rehearsal, performance or
future-feature work below, or authorize a release.

#### Historical landing record (2026-11-01)

The record below is dated 2026-11-01, on `main` at `c934a0b4`; it is historical
evidence, not acceptance of later feature stacks.
These commands give the current state:

- `tbd show mb-4bd2` gives the order of the remaining work and the beads that block the
  release; `mb-n2ro`, which coordinated the landing, is closed;
- `tbd list --label release:v0.12.0` lists the open v0.12 beads;
- `gh release list --repo jlevy/metabrowser` and `git tag --list 'v0.12*'` say what is
  tagged and released;
- `git log --first-parent origin/main` lists what has landed;
- `gh run list --repo jlevy/metabrowser --branch main --commit <commit>` shows a
  commit’s CI.

**Where it stands.** `main` holds all of v0.12, and 0.12.0 is not tagged: the latest
release is v0.11.0. The chain from #125 to
[#260](https://github.com/jlevy/metabrowser/pull/260), GitHub stack
[#218](https://github.com/jlevy/metabrowser/stack/218), merged on 2026-10-02
(`aa970853`). [#268](https://github.com/jlevy/metabrowser/pull/268) landed above it on
2026-10-04 (`0b016e4b`), with the breaking split of the cache and configuration roots
and the page-connection fix.
[#269](https://github.com/jlevy/metabrowser/pull/269) took Tryscript 0.3.1 on
2026-10-26, so the locked npm audit passes.
Two pull requests stayed out of `main`:
[#247](https://github.com/jlevy/metabrowser/pull/247), the do-not-merge reference
branch, and [#262](https://github.com/jlevy/metabrowser/pull/262), superseded by #268
and closed unmerged on 2026-10-26 (`mb-299e`).

**Current contract decision.** The owner clarified on 2026-11-03 that the server and
frontend ship together: old-client compatibility is not a requirement for their internal
API. The compatibility-only omitted-number aliases and dotenv expansion resolver were
forward-reverted. Current PR requests name their number explicitly.
The older v0.11.0 differential below remains diagnostic history; it does not require
restoring those deliberately removed behaviors.
Product correctness, security, installed-artifact acceptance, and the documented plugin
SDK gate still apply.

**Historical gates and their state on the recorded commit.**

- **The landing gate** (`mb-2g6f`, in progress): regular-folder behavior is unchanged
  from v0.11.0 except for documented changes.
  Its three checks, the evidence audit and the data and browser differentials, were run
  again on 2026-10-26 on `main` at `c2d493e9`, above #268. Every flagged row was
  classified by hand, and none is an unexplained product difference; the bead’s notes
  hold the counts. No product file changed from there to `c934a0b4`:
  `git diff --stat c2d493e9 c934a0b4 -- src pyproject.toml uv.lock package-lock.json`
  prints nothing. A product change above `c934a0b4` needs the checks run again.
  [Stack 278](https://github.com/jlevy/metabrowser/stack/278)
  ([#273](https://github.com/jlevy/metabrowser/pull/273) to
  [#277](https://github.com/jlevy/metabrowser/pull/277)) changed product files above
  `c934a0b4`; [#275](https://github.com/jlevy/metabrowser/pull/275)’s shell fixes and
  [#277](https://github.com/jlevy/metabrowser/pull/277)’s inert-image and diff-module
  changes show on a regular folder, so the three checks are owed again on the head that
  is tagged. The gate’s accept rule also asks for the written list of intended changes to
  existing behavior, which is
  [Changes to existing behavior](../../reviews/review-2026-10-01-v012-changes-to-existing-behavior.md),
  for the user to sign off.

- **The release rehearsal** (`mb-cf6y`, in progress; exp-038, #265): step 3 of the
  release checklist, the previous-release performance loop, is still owed.
  exp-038 did not clear the candidate, because the wall-clock gates failed for both
  builds on a loaded machine, and #268 landed above what it measured.
  The run needs a quiet machine and the commit to be tagged, as does a new pass of steps
  1, 2, 4, and 5.

- **The two test tiers CI does not run:** on 2026-11-01, on `c934a0b4`,
  `make test-live-github` passed 7 of 7 and `make test-macos` passed 19 of 19. The
  [QA record](../../qa/qa-2026-09-24-v012-alpha-acceptance.md#addendum-2026-11-01) holds
  the tool versions.

- **Manual QA:** owed.
  The full runbook on an installed wheel from the release commit, and the checks below
  that only a person can make.

- **Documentation.** The earlier refresh `mb-bdwl` is closed, as are the later
  post-landing reconciliation and release preparation, `mb-5k2w` and `mb-gew9`.

**Closed.**

- `mb-n2ro`: the landing.
- `mb-299e`: the decision that #262 is superseded rather than merged.
- `mb-tdmd`: the wait for a connection after about five full page loads in one tab of a
  served folder. The fix landed in #268, and the landing gate’s browser differential
  measured it in stock Chrome, where the candidate had no wait and v0.11.0 did;
  `mb-2g6f`’s notes hold the figures.
  Back in Safari and Firefox is unmeasured and is checked under `mb-etqi`, with the
  checks below.
- `mb-67s1`: start-up against v0.11.0, measured with compiled bytecode in both builds.
  Instructions retired are within 1.04x for `--show`, `--api`, `--version`, and a
  server’s first answer.
  `--doctor` does 1.78x the work by design, because it now validates the cache record
  contracts. `make golden-update` is a no-op on a clean tree.
  The
  [QA record](../../qa/qa-2026-09-24-v012-alpha-acceptance.md#second-addendum-2026-10-01)
  holds the figures.
- `mb-y28u`: the fixes in #264.
- `mb-gnr9`: the acceptance runs, T0 through T2, in the QA record.

**Included in 0.12.0.** The [Pulls tab](plan-2026-10-01-github-pulls-tab.md),
checkout-backed review, live updates, Quick Search, shared reading layout, persistent
metadata preparation and optional native-stack navigation are implemented on `main`.

**Review.** The
[review ledger](../../reviews/review-2026-10-01-v012-stack-review-ledger.md) has a row
for every pull request in the stack, for #268, and for
[stack 278](https://github.com/jlevy/metabrowser/stack/278), and preserves its original
review limits. Current feature reviews and their dispositions are linked from the
release-preparation record above.
Its #267 row holds that pull request’s independent review, which reported on 2026-11-01.

**The user’s decisions and checks.**

- Accept `--doctor` taking about 250 ms longer.
- Sign off the list of intended changes to existing behavior.
- Whether to add a macOS CI job, since no CI job runs the macOS tier; the options are in
  [#251](https://github.com/jlevy/metabrowser/pull/251)’s description.
- Whether the admitted-Git test files keep running in every job of the test matrix as
  well as in the `admitted-git` jobs; also in #251’s description.
- Whether to add a line-coverage tool; the cost is set out in
  [#255](https://github.com/jlevy/metabrowser/pull/255)’s description.
- The checks only a person can make (`mb-etqi`), which are Part 4 of the runbook’s
  [walk-through](../../qa/qa-2026-09-19-v012-repository-library.md#walk-through-this-yourself):
  Safari and Firefox as well as Chrome, including repeated page loads in one tab; a
  private repository the user’s account can read and one it cannot, which is row M10
  (the unreadable case may use a nonexistent name); and a third-party plugin against
  Plugin SDK 0.7, where one exists.
- Approval to tag and release 0.12.0 (`mb-4bd2`), given on 2026-11-09.

**Release method.** Steps 6 to 10 of the
[release checklist](../../../dev-publishing.md#release-checklist), from `main`, on the
user’s explicit approval; they ran on 2026-11-09, as `mb-4bd2` records.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
