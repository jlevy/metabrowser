# Feature: Structured Events Model, Event Subsumption, Infinite-Scrolling Feed, and Overview Highlights

**Date:** 2026-12-29 (last updated 2026-12-29)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft (epic `mb-o1k5`)

## Overview

Metabrowser already composes local Git history and cached GitHub data into one unified
`/api/updates` feed that powers both the root `Activity` (`Y`) tab and the Repository
Overview’s `Recent Activity` panel.
In everyday use on active repositories, four structural defects make both surfaces
harder to scan than they should be:

1. **Manual 50-item stop instead of infinite scrolling.** `activity-view.js` mounts
   `mb.objects.mountList` with `windowed: false` and stops after one
   `UPDATES_DEFAULT_LIMIT` page behind a `"Showing 50 items"` footer and manual
   `Load more` button. Worse, `updates/routes.py` quantizes live `now` to the current UTC
   minute, so scrolling for longer than a minute shifts the feed’s `generation`,
   triggers `409 updates_stale`, and resets the reader back to page 1. On long-lived
   repositories, `CommitsUpdateSource` also hard-caps walks at `UPDATES_COMMITS_CAP`
   instead of continuing across UTC span boundaries.
2. **Unclear and inconsistent verbs.** Feed rows mix verb-prefixed titles
   (`"Created branch stack/foo"`), noun titles (`"Tag v0.20.0"`, `"Push to main"`), and
   bare subject titles (PR, issue, commit, and release titles with no verb on line 1),
   forcing readers to drop to a small secondary badge on line 2 to learn what happened.
   On Overview (`repo-pulse-panel.js` and `pulse-digest-rows.js`), rows omit verbs and
   badges altogether, so opening, merging, closing, approving, and commenting on a pull
   request paint identically.
3. **Flat noise instead of higher-level event subsumption.** Lower-level Git ref and
   commit actions appear beside the higher-level workflow events that caused them.
   Publishing a release emits both a `release` row and a `tag-created` row; opening a PR
   emits `branch-created`, `push`, and `opened`; merging a PR emits `branch-deleted`
   beside `merged` while silently discarding the paired merge commit instead of linking
   it; and landing a five-PR formal stack floods the feed with 15 to 20 raw rows instead
   of one stack-level event.
   Meanwhile, already-fetched inline diff review comments
   (`PullRequestReviewCommentEvent`), PR ready-for-review transitions, cached
   `NativeStack` memberships, and issue-closer identities are dropped before
   composition.
4. **Low-signal Overview highlights.** Because Overview slices the first
   `OVERVIEW_RECENT_ITEMS` raw rows from `/api/updates`, raw branch creations and
   deletions crowd out high-level milestones such as PRs opened, PRs merged, stacks
   landed, releases published, issues opened or closed, and comment activity.

This plan upgrades the Events model (`Event/v1` and `Update/v1` in
`src/metabrowser/updates/`), the GitHub activity sources, the `Activity` / `Events` tab,
and the Repository Overview’s recent-events panel around four principles:

- **One complete, verb-first event taxonomy** where every event carries a clear
  past-tense verb separate from its subject title.
- **Deterministic event subsumption with zero data loss**, where higher-level events
  (stacks landing, releases, PR lifecycle, issues, and comments) appear as primary rows
  and link their subsumed lower-level events (tags, merge commits, branch creations and
  deletions, member PRs) under a pre-collapsed **`Associated events`** disclosure—while
  unmatched standalone tags, commits, and branches remain visible on their own.
- **True virtualized infinite scrolling** across snapshot-anchored keyset pages and
  multi-span Git history continuation, with honest source-horizon dividers where
  provider API history ends.
- **Milestone-focused Overview rows** that share the exact same single-source verb
  grammar and prioritize high-level repository events over ref plumbing.

## Goals

- Replace the `"Showing 50 items"` manual stop on the Activity/Events tab with automatic
  infinite scrolling using an `IntersectionObserver` sentinel on `#preview-pane` and
  `mb.objects.mountList` variable-height windowing (`windowed: true`), keeping DOM node
  count bounded as readers scroll through hundreds or thousands of items.
- Eliminate mid-scroll `409 updates_stale` resets by anchoring `now` for the duration of
  a paginated scroll session and extending `CommitsUpdateSource` with UTC-span
  continuation past `UPDATES_COMMITS_CAP`.
- Define a complete, single-source canonical event taxonomy and past-tense verb grammar
  shared across `/api/updates`, the Activity/Events tab, and Overview, removing verb
  duplication from titles and putting the action verb in an unmistakable primary slot.
- Capture zero-cost missing GitHub signals already present in cached payloads and
  `ProviderBlobStore`: `NativeStack` membership (`include_stacks=True`), inline PR
  review comments (`PullRequestReviewCommentEvent`), `ready_for_review` /
  `converted_to_draft` transitions, and `IssuesEvent` closer actors on `issue-closed`.
- Introduce a pure, deterministic subsumption engine in `src/metabrowser/updates/` that
  folds Release → Tag, PR Merged → Merge Commit, Activity Merge, and Branch Deleted, PR
  Opened → Branch Created and Initial Push, PR Closed → Branch Deleted, Open-PR
  Pushes/Force-Pushes → PR context, and Stack Landed / Stack Opened → Member PRs,
  attaching every folded event under an expandable **`Associated events`** toggle
  (collapsed by default) and preserving standalone lower-level events whenever no parent
  event exists.
- Upgrade the Repository Overview’s `Recent Activity` panel to display clear verbs and
  surface high-level milestones (stacks landed, releases, PRs opened/merged/closed,
  issues, and comments) rather than noisy branch creations and deletions, with graceful
  degradation on local-Git-only repositories.
- Maintain strict CLI and functional UI parity (`metab api /api/updates`,
  `metab api /api/updates/item`, browserless DOM sessions, and golden transcripts) with
  zero eager startup JavaScript growth.

## Non-Goals

- **Adding write operations or mutating GitHub.** Metabrowser remains strictly
  read-only; no event action creates comments, merges PRs, or writes to Git or GitHub.
- **Polling deeper pages of GitHub’s `/events` REST API on every load.** GitHub’s
  repository `/events` endpoint is hard-bounded by GitHub (at most 300 events and
  roughly 90 days) and spends rate-limit points per page.
  Infinite scroll across deep history draws from unbounded local Git commits and tags
  plus the SQLite WAL `pulls`, `issues`, and `releases` catalogs, marking the `/events`
  / `/activity` horizon honestly inline rather than burning rate budget.
- **Replacing the diagnostic Event Log.** `Help > Open Event Log` (`/api/event-log/*`)
  records Metabrowser’s own HTTP, Git, and server telemetry spans; it is distinct from
  repository activity events and stays unchanged.
- **Changing `CATALOG_SCHEMA` or breaking `PLUGIN_SDK_VERSION`.** All required GitHub
  inputs already live in the existing WAL tables (`pulls`, `issues`, `repo_ops`) and
  `ProviderBlobStore` (`stacks`, `repo_metadata`). Any new optional fields added to
  `EventItem` in `repo_activity:<reader>` serialize compatibly within the existing
  `repo_ops` payload or re-fetch cleanly on next conditional refresh.
- **Preserving speculative backward-compatibility shims on `/api/updates`.** Per
  [Compatibility and Legacy Code](../../../dev-workflow.md#compatibility-and-legacy-code),
  the server, shell, and built-in plugins ship as one artifact; wire changes update
  producer, browser modules, and goldens in lockstep.

## Background

### Audit of Current Implementation

Every defect below was verified directly in `src/metabrowser/updates/`,
`src/metabrowser/builtin_plugins/github/activity.py`,
`src/metabrowser/builtin_plugins/folder/activity-model.js`,
`src/metabrowser/builtin_plugins/folder/activity-view.js`,
`src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js`,
`src/metabrowser/builtin_plugins/folder/pulse-digest-rows.js`, and
`src/metabrowser/static/plugin-sdk-views.js`.

| Area | Current Behavior | Concrete Gap |
| --- | --- | --- |
| **Feed scrolling and pagination** | `activity-view.js` passes `windowed: false` to `mb.objects.mountList` and renders `Showing <N> items` and manual `Load more`. `routes.py` computes `clock_key = min:<minute>` for live queries; `CommitsUpdateSource` stops at `UPDATES_COMMITS_CAP`. | Stops at 50 items unless clicked; scrolling past a 60-second UTC minute boundary changes `since_s` and `generation`, causing `409 updates_stale` to reset the reader to page 1; history older than `UPDATES_COMMITS_CAP` is unreachable in `window=all` / `window=1y`. |
| **Verb and title grammar** | `GithubActivityUpdateSource` and `RefsUpdateSource` bake verbs or nouns into `title` (`"Created branch foo"`, `"Tag v1.0"`, `"Push to main"`), whereas PR, issue, release, and commit rows put bare subject titles in `title` and rely on `describeActivityKind` badges on line 2. Overview (`paintRecentActivityList`) renders no verb or badge at all. | Readers cannot tell at a glance what happened to a PR or issue on Overview, and on the Activity tab line 1 mixes verbs, nouns, and bare titles while duplicating verbs on line 2. |
| **Release vs. Tag** | `GithubActivityUpdateSource` emits `release` from `repo_metadata` and `tag-created` from `CreateEvent`; `RefsUpdateSource` also emits `tag-created`. `clump.py` deduplicates duplicate `tag-created` rows against each other, but never links `tag-created` to `release`. | Every published GitHub Release shows up twice: once as a release and once as a raw tag. |
| **PR vs. Branch and Merge Commit** | `clump.py` pairs PR `merged` with its merge commit and `/activity` merge row, then **deletes** (`suppressed.add`) the commit row. `branch-created`, `branch-deleted`, and `push` on `head_ref` stay as independent top-level rows. | Opening and merging one PR emits 3 to 5 separate rows (branch created, pushes, PR opened, PR merged, branch deleted), and the linked merge commit is discarded instead of inspectable as an associated event. |
| **PR Stacks** | `_SharedUpdatesSnapshot` reads `read_activity_snapshot(..., include_stacks=False)`. `_build_commit_groups` uses `NativeStack` for the Pulse chart, but `/api/updates` never sees stack membership. | Landing a 5-PR stack emits 5 separate merges plus 5 branch deletions and prior branch creations, drowning both the feed and Overview. |
| **Dropped GitHub signals** | `_parse_single_event` ignores `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review` / `converted_to_draft`. `IssuesUpdateSource` supersedes `github-activity`’s `issue-closed` while emitting `actor=None`. | Inline PR code-review comments and PR ready-for-review transitions never appear, and closed issues lose their closer’s identity even when `IssuesEvent` recorded it. |
| **Overview panel** | `mapUpdatesRowsToRecentActivity` takes the first `OVERVIEW_RECENT_ITEMS` rows of `/api/updates?window=30d&scope=default` verbatim and paints `[icon] [sha?] [title] [ref?] [actor] [age]`. | No verbs, no badges, and branch creations/deletions push PRs, stacks, releases, and comments off the 4-row preview. |

## Design

### First-Principles Event Taxonomy and Verb Grammar

Every repository activity item describes an **action** performed by an **actor** on a
**subject** at a **timestamp**, optionally carrying **associated lower-level events**
that occurred as part of that action.

To keep every surface consistent by construction, the Events model enforces three rules:

1. **Titles name the subject, never the verb.** `row.title` is always the subject’s
   clean name or headline: the PR title, issue title, release name, stack title, commit
   headline, branch name, or tag name.
   Strings such as `"Created branch foo"` or `"Tag v0.20.0"` are retired from `title`.
2. **Verbs live in one shared table.** Every canonical event `kind` (refined by
   structured `detail` attributes such as `draft`, `action: "reopened"`,
   `is_prerelease`, or `state_reason`) maps through a single pure descriptor function
   (`describeEventVerb` in Python and its mirrored contract in `activity-model.js`,
   parity-pinned in tests) to:
   - a **past-tense inline verb phrase** (e.g., `landed stack`, `published release`,
     `merged`, `opened draft`, `approved`, `commented on`, `completed issue`,
     `committed`, `tagged`, `created branch`);
   - a **compact semantic verb badge** (`Stack landed`, `Released`, `Merged`, `Opened`,
     `Draft`, `Ready`, `Closed`, `Approved`, `Changes requested`, `Commented`,
     `Issue opened`, `Completed`, `Not planned`, `Committed`, `Pushed`, `Tagged`,
     `Branch created`, `Branch deleted`, `Force-pushed`);
   - a **semantic tone token** mapped strictly to host OKLCH status and badge design
     tokens (`docs/design-system.md`); and
   - an **elevation tier** (`1` milestone/workflow, `2` standalone Git change, `3`
     low-level ref lifecycle).
3. **Structured target and context stay in typed fields.** Base branch (`base_ref`),
   head branch (`head_ref`), commit SHA (`short_id` / `merge_commit`), entity number
   (`#1290`), stack number (`Stack #1293`), and count (`5 PRs`, `3 comments`) render
   using the shared design-system chips (`.git-ref`, `.git-commit-sha`, status badges)
   rather than ad-hoc string concatenation.

#### Complete Event Taxonomy

| Tier | Filter Group | Canonical `kind` | Subject Type | Inline Verb Phrase | Compact Verb Badge | Tone | Source(s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | Pull Requests | `stack-merged` *(new)* | `pull-stack` | landed stack | `Stack landed` | `merged` | `pull-requests` and `NativeStack` |
| **1** | Pull Requests | `stack-opened` *(new)* | `pull-stack` | opened stack | `Stack opened` | `info` | `pull-requests` and `NativeStack` |
| **1** | Releases | `release` | `release` | published release / published pre-release | `Released` / `Pre-release` | `success` | `github-activity` (`repo_metadata`, `ReleaseEvent`) |
| **1** | Pull Requests | `merged` | `pull-request` | merged | `Merged` | `merged` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `opened` | `pull-request` | opened / opened draft / reopened | `Opened` / `Draft` / `Reopened` | `info` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `ready-for-review` *(new)* | `pull-request` | marked ready for review | `Ready` | `info` | `github-activity` (`PullRequestEvent`) |
| **1** | Pull Requests | `closed` | `pull-request` | closed | `Closed` | `danger` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `approved` | `pull-request` | approved | `Approved` | `success` | `github-activity` (`PullRequestReviewEvent`) |
| **1** | Pull Requests | `changes-requested` | `pull-request` | requested changes on | `Changes requested` | `warning` | `github-activity` (`PullRequestReviewEvent`) |
| **1** | Comments and Reviews *(or Pull Requests)* | `comment` | `pull-request` | commented on / N comments on | `Commented` | `neutral` | `github-activity` (`IssueCommentEvent`, `PullRequestReviewEvent`, `PullRequestReviewCommentEvent`) |
| **1** | Issues | `issue-opened` | `issue` | opened issue / reopened issue | `Issue opened` / `Reopened` | `info` | `issues` (fallback: `github-activity`) |
| **1** | Issues | `issue-closed` | `issue` | completed issue / closed issue (not planned) / closed issue | `Completed` / `Not planned` / `Issue closed` | `merged` / `neutral` | `issues` enriched with `github-activity` closer actor |
| **1** | Issues | `issue-comment` | `issue` | commented on issue / N comments on | `Commented` | `neutral` | `github-activity` (`IssueCommentEvent`) |
| **2** | Commits | `commit` | `commit` | committed / merged commit | `Committed` | `neutral` | `commits` (`git log`) |
| **2** | Commits | `push` | `ref` (or `pull-request`) | pushed to / pushed N times to | `Pushed` | `info` | `github-activity` (`/activity`) |
| **2** | Branches and Tags | `tag-created` | `ref` | tagged | `Tagged` | `info` | `refs` (`git for-each-ref`), `github-activity` (`CreateEvent`) |
| **3** | Branches and Tags | `branch-created` | `ref` | created branch | `Branch created` | `info` | `github-activity` (`/activity`, `CreateEvent`) |
| **3** | Branches and Tags | `branch-deleted` | `ref` | deleted branch | `Branch deleted` | `warning` | `github-activity` (`/activity`, `DeleteEvent`) |
| **3** | Branches and Tags | `force-push` | `ref` (or `pull-request`) | force-pushed | `Force-pushed` | `warning` | `github-activity` (`/activity`) |
| **3** | Branches and Tags | `ref-moved` | `ref` | updated branch | `Branch updated` | `neutral` | `refs` (local-Git fallback when `github-activity` absent) |
| **3** | Files *(extensible)* | `file-modified` | `file` | modified | `Modified` | `neutral` | Plugin / working-tree source |

Notes on capturing missing signals at zero extra GitHub API cost:

- **Inline PR diff review comments (`PullRequestReviewCommentEvent`).** Extend
  `_parse_single_event` in `src/metabrowser/builtin_plugins/github/activity.py` to
  normalize `PullRequestReviewCommentEvent` (`action == "created"`) into `EventItem`
  (carrying `number`, `title`, `comment_id`, optional `path`, and `url`) and emit it as
  a clumping `comment` change under `Reference(type="pull-request", id=str(number))`
  using `UPDATES_COMMENT_GAP_S`, so a review wave of 8 inline comments and a review
  summary clumps into one readable PR comment update instead of vanishing.
- **PR ready-for-review transitions.** Extend `_parse_single_event` for
  `PullRequestEvent` `action == "ready_for_review"`, emitting `ready-for-review`.
- **Issue closer enrichment.** Before `IssuesUpdateSource` supersedes
  `("github-activity", "issue-closed")`, pass a lookup of `IssuesEvent`
  (`action == "closed"`) actors by `(issue_number, closed_at_within_window)` from the
  shared `ActivitySnapshot` so `IssuesUpdateSource` populates `actor` with the actual
  closer whenever `/events` observed the close, falling back to `actor=None` only for
  older historical closes outside `/events`.
- **Formal stack awareness.** Set `include_stacks=True` in `_SharedUpdatesSnapshot`
  (matching `read_activity_snapshot` and `_read_catalog_cache_token` in
  `github/activity.py`) so `PullRequestsUpdateSource` reads already-cached `NativeStack`
  objects (`pull_stacks.py`) offline in the same snapshot with zero extra GitHub
  requests.

### Event Elevation and Subsumption Model

Higher-level workflow events subsume their corresponding lower-level events through a
pure, deterministic, clock-parameterized pass in
`src/metabrowser/updates/subsumption.py` invoked by `compose_rows` (`clump.py`) right
before clumping and final sorting.

```mermaid
flowchart TD
    subgraph T1["Tier 1: High-Level Workflow Events (Primary Feed and Overview)"]
        SM["stack-merged: Stack #12 landed"]
        SO["stack-opened: Stack #12 opened"]
        REL["release: v0.20.0 published"]
        PRM["merged: pull request #42 merged"]
        PRO["opened: pull request #42 opened"]
        PRC["closed: pull request #42 closed"]
        REV["approved / changes-requested / comment / issue-*"]
    end

    subgraph T2["Tier 2: Standalone Git Events (Primary When Unmatched)"]
        CMT["commit: merge or direct commit"]
        PSH["push: branch push burst"]
        TAG["tag-created: refs/tags/v0.20.0"]
    end

    subgraph T3["Tier 3: Low-Level Ref Events (Associated by Default)"]
        BRC["branch-created: refs/heads/stack/..."]
        BRD["branch-deleted: refs/heads/stack/..."]
        FP["force-push: refs/heads/stack/..."]
    end

    SM -->|"subsumes member PRs"| PRM
    SO -->|"subsumes member PRs"| PRO
    REL -->|"R1: exact tag_name match"| TAG
    PRM -->|"R2: 4-tier merge pairing"| CMT
    PRM -->|"R2: head_ref post-merge"| BRD
    PRO -->|"R3: head_ref pre-open"| BRC
    PRO -->|"R3: initial push near open"| PSH
    PRC -->|"R4: head_ref post-close"| BRD
    PRO -.->|"R5: active PR context"| FP
```

#### Deterministic Subsumption Rules

All six rules execute in strict precedence order, claim each lower-level event at most
once (preventing duplicate attachment), and preserve every subsumed event inside its
parent’s `associated` list rather than discarding it:

- **Rule R1: Release subsumes Tag (`release` → `tag-created`).** First deduplicate
  cross-source `tag-created` events by `subject.id` (`refs/tags/<T>`), preferring an
  actor-bearing non-`refs` row as today.
  Then match each non-draft `release` (`detail.tag_name == T`) against the surviving
  `tag-created` row with `subject.id == f"refs/tags/{T}"`. Attach that `tag-created` row
  (preserving its tagged commit SHA in `detail`) to the `release` event’s `associated`
  list and promote the `release` row alone to the primary feed.
  If a tag has no matching non-draft release, `tag-created` stays visible as a primary
  Tier-2 feed row.
- **Rule R2: PR Merged subsumes Merge Commit, Activity Merge, and Head Branch Deletion
  (`merged` → `commit`, `/activity pr_merge`, `branch-deleted`).** Keep the existing
  4-tier cryptographic and deterministic pairing in `clump.py` (Tier 1 explicit
  `merge_commit_oid`, Tier 2a 2-parent `parent_ids[1] == pull_head_oid`, Tier 2b
  default-branch ` (#<N>)` within `SQUASH_PAIR_WINDOW_S`, Tier 3 unambiguous `/activity`
  merge row). Instead of dropping the paired `commit` row with `suppressed.add`, attach
  it as a typed associated event on the `merged` PR row (the redundant `/activity`
  `pr_merge` duplicate is folded into the same merge metadata so one merge commit is not
  listed twice). Next, claim any `branch-deleted` row whose `branch == pr.head_ref` when
  either `branch_deleted.before == pr.head_oid` (exact OID match, within 24 hours) or
  `0 <= deleted.at - merged.at <= BRANCH_DELETE_PAIR_WINDOW_S` (proposed default: `600`
  s, measured against GitHub’s automatic head-branch deletion and
  `gh stack sync --prune` latencies) and no newer PR opened on `head_ref` in between.
  Attach that `branch-deleted` row to the PR’s `associated` list.
- **Rule R3: PR Opened subsumes Head Branch Creation and Initial Push (`opened` →
  `branch-created`, initial `push`).** Match a `branch-created` row
  (`branch == pr.head_ref`) to the earliest PR `opened` on `head_ref` where
  `-BRANCH_CREATE_SKEW_S <= opened.at - created.at <= BRANCH_CREATE_PAIR_WINDOW_S`
  (proposed defaults: `120` s clock skew after open, `24 * 3600` s before open),
  preferring matching actor and refusing branches created earlier than an intervening
  closed/merged PR on the same branch name.
  Also subsume an initial `push` to `head_ref` within `±SQUASH_PAIR_WINDOW_S` of
  `opened.at` when no earlier `opened` event exists on that branch.
  Branches created without an associated PR inside the window remain visible as
  standalone `branch-created` rows.
- **Rule R4: PR Closed (Unmerged) subsumes Head Branch Deletion (`closed` →
  `branch-deleted`).** Same deterministic 1-to-1 `head_ref` and OID/window rule as R2,
  attaching the deleted branch event under the closed PR.
- **Rule R5: Open-PR Pushes and Force-Pushes Gain PR Context.** When a `push` or
  `force-push` targets `refs/heads/<branch>` while a cached PR has `head_ref == branch`
  and `pr.created_at <= event.at <= (pr.merged_at or pr.closed_at or now)`, annotate the
  event with `detail.pull_number = pr.number` and `detail.pull_title` so it reads as an
  update to `#<N>` (and links to `/pull/<N>` or `/commit/<after>`) rather than an
  anonymous branch mutation.
  Force-pushes occurring immediately alongside a PR merge or open inside the same
  `SQUASH_PAIR_WINDOW_S` may be attached as associated events of that PR transition;
  standalone iterative pushes on an open PR remain visible as contextualized PR updates.
- **Rule R6: Stack Landed and Stack Opened subsume Member PRs (`stack-merged`,
  `stack-opened` → member PRs and transitive associated events).** Using cached
  `NativeStack` objects (`stack.number`, `stack.base_ref`, `stack.open`, `stack.pulls`
  in bottom-to-top order):
  - **Stack landed (`stack-merged`):** When at least two member PRs of `stack` have
    `merged` events inside the query bounds whose merge timestamps cluster within
    `STACK_LAND_WINDOW_S` (proposed default: `1800` s, covering atomic `gh stack merge`
    and sequential bottom-up merges), or when every member of a closed multi-PR stack
    (`not stack.open` and `len(stack.pulls) >= 2`) merged within the same UTC day —
    synthesize one Tier-1 `stack-merged` `EventRow`
    (`subject = Reference(type="pull-stack", id=str(stack.number))`,
    `href = f"/stack/{stack.number}"`, `updated_at = max(merged_at)`,
    `title = f"Stack #{stack.number}"` enriched with top-layer or common summary,
    `detail = {stack_number, base_ref, pr_count, pr_numbers, complete_stack}`). Attach
    the member PR `merged` events (in stack bottom-to-top order, each keeping its merge
    commit SHA and nested/flattened ref events) inside `associated`.
  - **Stack opened (`stack-opened`):** When at least two member PRs of `stack` have
    `opened` events clustered within `STACK_OPEN_WINDOW_S` (proposed default: `600` s —
    a `gh stack submit` burst), synthesize one Tier-1 `stack-opened` `EventRow` whose
    `associated` list holds the member PR `opened` events and their created branches.
  - **Single-PR or staggered stack activity:** When only one member PR of a stack lands
    or opens alone, do **not** synthesize a stack event; keep the individual PR row and
    annotate `detail.stack_number` and `detail.stack_position` so the row displays a
    compact `Stack #1293 (2/5)` chip.

#### Filter and Ungrouping Semantics

Subsumption must never hide events from a reader who explicitly asks to inspect them:

- **Default grouped view (`grouped=1`, the default for `All` and `Overview`):** Primary
  rows are the unsubsumed highest-level events.
  Each parent row carries `associated_count` and its inline `associated` rows (up to
  `UPDATES_INLINE_ASSOCIATED_MAX`, proposed default `12`, with `associated_truncated`
  indicating full resolution via `/api/updates/item`).
- **Explicit lower-level filter (`kinds=...`) or flat view (`grouped=0`):**
  - When a reader selects a specific filter group that targets lower-level kinds (such
    as `Branches and Tags` or `Commits`), or toggles **“Show raw events”**
    (`grouped=0`), the API returns those matching events directly as top-level rows,
    each annotated with `detail.parent_event = {type, id, kind, title, href}` so the row
    displays a subtle provenance link (`via #42`, `via Release v0.20.0`,
    `via Stack #12`).
  - `counts_by_kind` continues to report accurate per-kind counts computed before kind
    filtering: in `grouped=1` mode it reports top-level feed counts plus
    `associated_counts_by_kind` (or chip counts aligned with what clicking that chip
    displays) so clicking a chip whose badge says `12` always displays 12 matching rows,
    never an empty list.

### Infinite Scrolling, Snapshot Anchoring, and Multi-Span History

Removing the `"Showing 50 items"` wall requires coordinated fixes at three layers so
scrolling stays smooth, never resets on minute ticks, and reaches past 1,000 commits:

1. **Snapshot-anchored pagination (`anchored_now`).**
   - `GET /api/updates` returns `anchored_now: int` (the exact quantized UTC epoch
     `now_s` used to evaluate `window_bounds` and `UpdateRow.open` for page 1).
   - When `plugin-sdk-views.js`’s `"updates"` projection fetches page 2+ (`after=...`),
     it passes `now=<anchored_now>` from page 1’s snapshot alongside `after`.
   - Because `now` is held fixed across pages of the same scroll session, crossing a UTC
     minute boundary no longer shifts `since_s` or `generation`, eliminating spurious
     `409 updates_stale` resets mid-scroll.
   - If actual repository refs or cached GitHub state change while scrolling
     (`ref_state` or source tokens move), `409 updates_stale` still fires honestly, and
     the UI shows a non-disruptive `"New activity available · Refresh"` bar (or reloads
     cleanly when the reader is near the top) rather than silently yanking scroll
     position from row 250 back to row 1.
2. **Multi-span Git history continuation past `UPDATES_COMMITS_CAP`.**
   - `clump.py` already aligns every clumped `UpdateRow` strictly inside fixed
     `UPDATES_SPAN_S` UTC boundaries specifically so multi-span continuation resumes
     cleanly with zero server sessions.
   - Extend `UpdatesCursor` (`clump.py`) with an optional `span_before_s: int | None`
     continuation token (versioned `v2:...`, replacing `v1:...` in lockstep).
   - When a page reaches the end of the current `UPDATES_COMMITS_CAP` slice and
     `CommitsUpdateSource` reported `truncated=True` with `oldest_kept_ts`, instead of
     terminating `next_after = None`, emit a span-boundary continuation cursor anchored
     at the UTC span edge containing `oldest_kept_ts` (excluding already-emitted IDs at
     the boundary via the exact keyset tuple `(updated_at, type, id_hash)`).
   - The next `GET /api/updates?after=<cursor>` call narrows `CommitsUpdateSource`’s
     `--until` to that boundary and reads the next bounded `UPDATES_COMMITS_CAP` slice,
     combining it with cached PRs, Issues, and Releases in that historical time range.
   - Each request remains strictly bounded (at most `UPDATES_COMMITS_CAP` commits and
     one read-only SQLite snapshot), while the reader can scroll back through the entire
     repository history without hitting an artificial ceiling.
3. **Virtualized infinite scroll in `activity-view.js` (`mb.objects.mountList`).**
   - Switch `activity-view.js`’s `mb.objects.mountList` call from `windowed: false` to
     `windowed: true` with `scrollRoot: #preview-pane` so `createVariableWindow` in
     `object-list.js` keeps mounted DOM rows proportional to the viewport even after
     loading 20+ pages (1,000+ events), preserving focus, expanded `"Associated events"`
     disclosures, scroll anchor, and decoded avatar `<img>` nodes.
   - Mount a lightweight sentinel element at the bottom of the feed observed by an
     `IntersectionObserver` rooted at `#preview-pane` with
     `rootMargin: 0px 0px 400px 0px` (mirroring `pulls-panel.js`’s proven `atEnd`
     observer). Whenever the sentinel approaches the viewport and
     `feed.hasMore && !loadingMore && !loadMoreError`, automatically invoke
     `loadNextFeedPage()`.
   - Replace the static `"Showing 50 items"` and `Load more` wall with three clean
     footer states:
     - **Loading next page:** subtle inline progress indicator
       (`Loading older events…`).
     - **Error loading next page:** inline notice with an explicit `Retry` button
       (auto-scroll pauses until retried so a failing server never loops).
     - **End of window / history:** quiet completion line naming the bound (e.g.,
       `End of 30d window · Switch to 90d or All` with a one-click window-expansion
       action when a bounded window ends, or `End of repository history` on `All`).
   - **Inline source-horizon markers:** When scrolling past `github-activity`’s
     `covers_since` timestamp on a GitHub repository (where `/events` and `/activity`
     stop while Git commits, PRs, Issues, and Releases continue), insert one quiet
     non-interactive section divider
     (`GitHub comment and branch events end here; showing commits, pull requests, issues, and releases`)
     so readers immediately understand why older history contains PRs, issues, releases,
     and commits without comment bursts.

### Row Anatomy and `"Associated events"` Disclosure UX

#### Events / Activity Tab Row (`wide-row`)

```text
[Icon]  [Verb Badge: Merged]  #42 Enclose wrapped button text and fix guided review padding   into [main]        2h ago
        [Avatar Ada Lovelace @ada] · [abc1234] · [▸ Associated events (2)]
```

And when **`▸ Associated events (2)`** is clicked (or `→` is pressed on the focused
row):

```text
[Icon]  [Verb Badge: Merged]  #42 Enclose wrapped button text and fix guided review padding   into [main]        2h ago
        [Avatar Ada Lovelace @ada] · [abc1234] · [▾ Associated events (2)]
        ├─ [commit icon]  Committed       [abc1234]  Merge pull request #42 from ...           @ada     2h ago
        └─ [branch icon]  Branch deleted  [stack/polish-3-buttons-and-guide]                   @ada     2h ago
```

Example of a **Landed Stack** row expanded:

```text
[Stack] [Verb Badge: Stack landed]  Stack #12 · 5 PRs into [main]                                                3h ago
        [Avatar Ada Lovelace @ada] · [▾ Associated events (15)]
        ├─ [pull icon]    Merged  #40  Fix header 2-line title overlap            [a08df25]   @ada     3h ago
        ├─ [pull icon]    Merged  #41  Match GitHub label styling to badges       [0ed9dcb]   @ada     3h ago
        ├─ [pull icon]    Merged  #42  Enclose wrapped button text and guide      [29e3a2f]   @ada     3h ago
        ├─ [pull icon]    Merged  #43  Reserve diff gutter padding                [36fe2bf]   @ada     3h ago
        ├─ [pull icon]    Merged  #44  Add layout regression gate                 [2ff2e97]   @ada     3h ago
        └─ ▸ 5 merge commits, 5 deleted branches
```

Example of a **Release** row (with its subsumed tag):

```text
[Tag]   [Verb Badge: Released]  v0.20.0                                                                          1d ago
        [Avatar Ada Lovelace @ada] · [tag: v0.20.0] · [▸ Associated events (1)]
```

And a **Standalone Tag** with no matching Release:

```text
[Tag]   [Verb Badge: Tagged]  [tag: v0.20.0-rc1]  [9f4c12a]                                                      2d ago
        [Avatar Ada Lovelace @ada]
```

Key UI details:

- The **`Associated events (N)`** toggle button sits cleanly inside the metadata line
  (styled as a compact borderless disclosure control matching Metabrowser’s optical
  vertical-alignment tokens in `docs/design-system.md`), hidden by default when
  `associated_count === 0`.
- Clicking the toggle expands or collapses the nested list **without** triggering the
  row’s primary `<a href>` navigation (`stopPropagation` and `preventDefault`, matching
  `object-list.js`’s `isListKeyTarget` button exclusion).
- Keyboard navigation (`↑`/`↓`, `→` expand, `←` collapse, `Enter` open) works uniformly
  across both `EventRow` (with `associated_count > 0`) and `UpdateRow` (with
  `members.length > 0`) via `mb.objects.mountList`’s `canExpand` and `renderChildren`.
- When `row.associated` is already present inline and `associated_truncated === false`,
  expansion paints synchronously with **zero network round-trip**; when
  `associated_truncated === true` (or for `UpdateRow` member summaries), expansion
  fetches `GET /api/updates/item` lazily as today.

#### Repository Overview (`Recent Activity` / `Recent Events`)

Upgrade `repo-pulse-panel.js` (`mapUpdatesRowsToRecentActivity`) and
`pulse-digest-rows.js` (`paintRecentActivityList`) so the Overview panel becomes a true
high-signal milestone digest:

- **Shared projection, zero extra requests.** Overview reads the same
  `/api/updates?window=30d&scope=default` snapshot (`grouped=1` by default) that warms
  the Activity/Events tab.
- **Deterministic highlight selection (`selectOverviewEvents`).**
  1. Filter the grouped rows to **Tier-1 workflow events** (`stack-merged`,
     `stack-opened`, `release`, `merged`, `opened`, `ready-for-review`, `closed`,
     `approved`, `changes-requested`, `comment`, `issue-opened`, `issue-closed`,
     `issue-comment`) plus **Tier-2 milestones** (`tag-created` with no release, and
     direct default-branch `commit` rows not subsumed by any PR/stack).
  2. Suppress **Tier-3 standalone ref plumbing** (`branch-created`, `branch-deleted`,
     `force-push`, `ref-moved`) from Overview whenever at least one Tier-1 or Tier-2
     event exists in the window; fall back to Tier-3 rows only if the window contains
     nothing else.
  3. Preserve chronological order (newest first) among the selected rows so Overview
     reads cleanly as recent repository history without confusing out-of-order jumps.
- **Verb-first compact row anatomy.** Each Overview row renders:
  `[Icon] [Compact Verb Badge] [Ref/ID (#1293, #1290, v0.20.0, abc1234)] [Title] [Count cue?] [Actor avatar+name] [Relative age]`
  using the exact same `describeActivityKind` / `describeEventVerb` table as the
  Activity/Events tab (zero duplicated verb strings or color classes!).

### Components

| Layer | Files | Responsibility |
| --- | --- | --- |
| **Wire models and verb table** | `src/metabrowser/updates/models.py`, `src/metabrowser/updates/verbs.py` *(new)*, `src/metabrowser/updates/registry.py` | Extend `CANONICAL_UPDATE_KINDS` (`stack-merged`, `stack-opened`, `ready-for-review`); add `EventTier`, `AssociatedEvent` / `EventRow.associated`, `associated_count`, `associated_truncated`, `tier`, `verb`, `UpdatesResponse.anchored_now`, `associated_counts_by_kind`; add pairing fields on `UpdateChange` (`head_ref`, `tag_name`, `stack_number`, `stack_pulls`, `stack_open`, `stack_base_ref`). |
| **Subsumption and multi-span paging** | `src/metabrowser/updates/subsumption.py` *(new)*, `src/metabrowser/updates/clump.py`, `src/metabrowser/updates/composer.py`, `src/metabrowser/updates/sources.py`, `src/metabrowser/updates/routes.py` | Pure deterministic R1–R6 subsumption engine; `grouped=1\|0` query parameter; `v2` span-continuation cursor for multi-span `CommitsUpdateSource` paging past `UPDATES_COMMITS_CAP`; `anchored_now` response field; `/api/updates/item` resolution for expanded `associated` events on `EventRow`. |
| **GitHub update sources** | `src/metabrowser/builtin_plugins/github/activity.py` | Normalize `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review`; enrich `IssuesUpdateSource` `issue-closed` closer actor from `IssuesEvent`; enable `include_stacks=True` in `_SharedUpdatesSnapshot`; remove baked-in verbs from emitted `title` strings; emit `CreateEvent`/`DeleteEvent` branch rows when `/activity` does not already cover them. |
| **Shared projection and list host** | `src/metabrowser/static/plugin-sdk-views.js`, `src/metabrowser/static/object-list.js` | Pin `anchored_now` across `"updates"` projection page appends; expose inline disclosure toggle hook / clean `windowed: true` expansion measurement in `object-list.js` so expanding `"Associated events"` inside a virtualized list updates variable row heights smoothly without scroll jumps. |
| **Activity/Events tab UI** | `src/metabrowser/builtin_plugins/folder/activity-model.js`, `activity-view.js`, `activity.css`, `pulse-digest-rows.js` | Verb-first wide-row layout; pre-collapsed **`Associated events (N)`** toggle and nested child list (with stack PR sub-grouping); `windowed: true` and `IntersectionObserver` infinite scroll with source-horizon divider and window-expansion end footer; `"Show raw events"` (`grouped=0`) toggle and provenance links (`via #N`). |
| **Overview panel** | `src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js`, `pulse-digest-rows.js`, `pulse.css` | `selectOverviewEvents` Tier-1/Tier-2 milestone selector and verb-first Overview digest rows reusing the single-source verb descriptor and badge tokens. |
| **Architecture and design docs** | `docs/design-system.md`, `docs/project/architecture/arch-object-model.md`, `arch-interface-files.md`, `arch-plugin-github.md`, `arch-parity-registry.md` | Document `Event/v1` `associated` fields, verb-first row grammar, virtualized infinite scroll, and updated parity rows. |

### API Changes

#### `GET /api/updates`

- **New query parameter:** `grouped=1|0` (default `1`).
  - `grouped=1`: runs R1–R6 subsumption; higher-level events carry their subsumed
    lower-level events in `associated` (`associated_count`, `associated_truncated`).
    When `kinds` explicitly selects only lower-level kinds (Tier 2 or Tier 3),
    subsumption automatically lifts for those matching kinds and attaches
    `detail.parent_event` provenance links.
  - `grouped=0`: returns the flat unsubsumed stream (keeping only exact cross-source
    deduplication, such as duplicate `tag-created` rows) with `detail.parent_event`
    provenance links attached to every event that would be subsumed under `grouped=1`.
- **New `UpdatesResponse` fields:**
  - `anchored_now: int`: UTC epoch seconds used to bound the query; clients pass
    `now=<anchored_now>` on subsequent `after=<cursor>` requests to keep pagination
    generation-stable across minute ticks.
  - `grouped: bool`: echoes whether subsumption was applied.
  - `raw_counts_by_kind: dict[str, int]`: pre-kind counts across the ungrouped stream so
    lower-level filter chips (`Commits`, `Branches and Tags`) display the exact number
    of items the reader will see upon clicking them.
- **Extended `EventRow` fields:**
  - `tier: Literal[1, 2, 3]`: elevation tier.
  - `verb: str`: canonical past-tense verb phrase (e.g., `"merged"`, `"landed stack"`,
    `"published release"`).
  - `associated_count: int = 0`: total number of subsumed lower-level events (omitted or
    `0` when none).
  - `associated: tuple[EventRow, ...] = ()`: inline subsumed events up to
    `UPDATES_INLINE_ASSOCIATED_MAX` (omitted when empty to keep wire envelopes compact).
  - `associated_truncated: bool = False`: `true` when additional associated events must
    be fetched via `GET /api/updates/item`.
- **Cursor evolution (`v2`):**
  - `v2:<16-hex-generation>:<base64url([updated_at, type, id_hash, span_before_s])>`
    supports seamless multi-span Git commit continuation when `CommitsUpdateSource`
    reaches `UPDATES_COMMITS_CAP`.

#### `GET /api/updates/item`

- Resolves **both** `type=update` (returning `member_summaries`) and `type=event`
  (returning the full un-truncated `associated_events: tuple[EventRow, ...]` list when
  `associated_truncated` was `true` on the feed row).

## Implementation Plan

Work is organized into three focused, independently reviewable phases (each suitable as
one PR stack of 2 to 4 layers).

### Phase 1: Structured Events Model, Signal Enrichment, and Subsumption Engine

- [ ] Define the canonical event taxonomy, `EventTier`, and single-source verb table in
  `src/metabrowser/updates/verbs.py` and extend `EventRow` / `UpdatesResponse` /
  `UpdateItemResponse` in `src/metabrowser/updates/models.py` and `registry.py`.
- [ ] Enrich `src/metabrowser/builtin_plugins/github/activity.py`: parse
  `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review`, attach
  `IssuesEvent` closer actors onto `IssuesUpdateSource` `issue-closed`, enable
  `include_stacks=True` in `_SharedUpdatesSnapshot`, and clean subject titles across
  `sources.py` and `activity.py` so titles never bake in verbs.
- [ ] Implement pure deterministic subsumption
  (`src/metabrowser/updates/subsumption.py`) covering rules R1–R6 (Release → Tag, PR
  Merged → Commit and Branch Deleted, PR Opened → Branch Created and Initial Push, PR
  Closed → Branch Deleted, Open-PR push context, Stack Landed / Stack Opened → Member
  PRs), plus `grouped=1|0` and `detail.parent_event` provenance.
- [ ] Add `anchored_now` and `v2` multi-span Git continuation cursors in `clump.py`,
  `composer.py`, `sources.py`, and `routes.py`, plus full `associated_events` resolution
  in `GET /api/updates/item`.
- [ ] Update and expand unit tests (`test_updates_clump.py`, `test_updates_routes.py`,
  `test_github_activity.py`, new `test_updates_subsumption.py`) and CLI API goldens
  (`cli-api-updates.tryscript.md`, `cli-github-activity.tryscript.md`).

### Phase 2: Infinite-Scrolling Activity/Events Tab and `"Associated events"` Disclosures

- [ ] Update `"updates"` projection in `src/metabrowser/static/plugin-sdk-views.js` to
  pin `anchored_now` across `after` pagination calls and surface non-disruptive stale
  notifications instead of resetting scroll depth mid-feed.
- [ ] Verify and harden `mb.objects.mountList` (`src/metabrowser/static/object-list.js`)
  for `windowed: true` with dynamically expanding/collapsing inline child disclosures so
  variable-height re-measurement keeps scroll position and focus stable.
- [ ] Update `activity-model.js`, `activity-view.js`, `activity.css`, and
  `pulse-digest-rows.js`:
  - Verb-first wide-row layout using the shared verb/badge descriptor (zero verb
    duplication in titles).
  - Pre-collapsed **`Associated events (N)`** toggle on every `EventRow` with
    `associated_count > 0` (synchronous inline render when complete, lazy
    `/api/updates/item` fetch when truncated; sub-grouped PR and commit/ref layout for
    landed stacks; live contributor identity normalization).
  - `windowed: true` and `IntersectionObserver` infinite scroll on `#preview-pane`,
    inline loading/retry/end-of-window footer (with quick window expansion from `30d` to
    `90d` / `All`), and inline source-horizon dividers where GitHub `/events` ends.
  - Honest filter chip counts (`raw_counts_by_kind`), `"Show raw events"` toggle
    (`grouped=0`), and `"via #N"` / `"via Release vX"` provenance links when viewing
    ungrouped lower-level events.
- [ ] Update browserless DOM session (`tests/dom/activity-session.js`), golden
  (`tests/golden/cli-ui-activity.tryscript.md`), and headless Chrome tests
  (`tests/test_activity_chrome.py`) including multi-page infinite scroll, virtualized
  disclosure stability, and light/dark theme checks.

### Phase 3: High-Signal Overview Highlights, Architecture Docs, and Parity Alignment

- [ ] Implement `selectOverviewEvents` in `repo-pulse-panel.js` to prioritize Tier-1
  workflow milestones (stacks landed, releases, PRs opened/merged/closed, issues,
  comments) and standalone Tier-2 Git events while filtering out Tier-3 ref noise when
  higher-level events exist, with graceful local-Git fallback.
- [ ] Upgrade `paintRecentActivityList` (`pulse-digest-rows.js`) and `pulse.css` to
  render crisp verb badges, entity refs (`Stack #N`, `#N`, `vX.Y.Z`, short SHA), and
  preserved actor avatars on Overview rows, verified against `docs/design-system.md`
  optical centerline and single-line overflow rules.
- [ ] Update `docs/design-system.md`, `arch-object-model.md`, `arch-interface-files.md`,
  `arch-plugin-github.md`, and `arch-parity-registry.md` in the same change, plus
  `tests/dom/repo-pulse-session.js`, `tests/golden/cli-ui-repo-pulse.tryscript.md`, and
  `tests/test_repo_pulse_chrome.py`.

## Testing Strategy

- **Pure Python invariant tests (`tests/test_updates_subsumption.py`,
  `test_updates_clump.py`, `test_updates_routes.py`, `test_github_activity.py`):**
  - Property and edge-case tests for every subsumption rule (R1–R6): release with tag,
    tag without release, PR open/merge/close with branch creation and deletion, reused
    branch names across two sequential PRs (never cross-claimed), 5-PR stack landing vs.
    1-PR partial stack merge, inline PR diff comment clumping, issue-closer enrichment,
    and `grouped=0` provenance round-trips.
  - Multi-span pagination invariance: walking all pages at `limit=10` and `limit=50`
    across a repository exceeding `UPDATES_COMMITS_CAP` yields the exact same ordered
    row sequence with zero duplicates, zero skips, and stable `generation` across
    simulated clock ticks when `anchored_now` is pinned.
  - Single-source verb parity test checking that every token in `CANONICAL_UPDATE_KINDS`
    has a complete descriptor in both Python (`updates/verbs.py`) and JavaScript
    (`activity-model.js`).
- **CLI API goldens (`tests/golden/cli-api-updates.tryscript.md`,
  `tests/golden/cli-github-activity.tryscript.md`):**
  - Pin `grouped=1` (with `associated` events), `grouped=0` (with `parent_event`
    provenance), `anchored_now`, multi-span cursor continuation, and `/api/updates/item`
    for `type=event`.
- **Browserless interaction sessions (`tests/dom/activity-session.js`,
  `tests/dom/repo-pulse-session.js`, goldens `cli-ui-activity.tryscript.md` and
  `cli-ui-repo-pulse.tryscript.md`):**
  - Exercise verb-first row descriptions, pre-collapsed `"Associated events"` toggle
    expand/collapse (inline and lazy `/api/updates/item`), keyboard `→`/`←` disclosure,
    infinite-scroll sentinel trigger, `anchored_now` minute-boundary immunity,
    source-horizon divider placement, lower-level filter ungrouping with provenance, and
    Overview Tier-1 milestone selection (GitHub vs.
    local-Git fallback).
- **Headless Chrome verification (`tests/test_activity_chrome.py`,
  `tests/test_repo_pulse_chrome.py`):**
  - Verify real `#preview-pane` scrolling triggers `IntersectionObserver` page loads
    past 50 items with bounded virtualized DOM node counts, zero scroll jump when
    expanding `"Associated events"`, zero horizontal overflow on wide and narrow panes,
    preserved avatar `<img>` identity, and AA contrast in light and dark themes.
- **Full repository gate:** `make verify` (formatting, Ruff, BasedPyright, Biome, strict
  `tsconfig.json`, `check_parity`, `public_hygiene`, full test suite, audits, and
  installed-wheel smoke tests).

## Rollout Plan

- Land Phases 1, 2, and 3 as focused, independently reviewed PR stacks (each green on
  `ci-ok` and verified locally in both default browser and native macOS `WKWebView`
  before merge).
- Add one user-visible changelog fragment under `changelog.d/` summarizing the upgraded
  Events/Activity model, infinite scrolling, associated-event disclosures, and Overview
  highlights.
- No cache migration or manual user setup is required: existing SQLite WAL catalogs and
  `ProviderBlobStore` caches work immediately on upgrade, and new `EventItem` fields
  (`PullRequestReviewCommentEvent`, `ready_for_review`) populate automatically on the
  next conditional GitHub activity refresh.

## Open Questions

1. **Tab naming and shortcut: keep `Activity` (`Y`) or rename to `Events` (`E`)?**
   - *Context:* The root folder tab is currently `Activity` (`Y`, fragment `#activity`,
     GitHub counterpart `/activity`), while Metabrowser’s diagnostic request/span viewer
     is named **Event Log** (`Help > Open Event Log`). On `folder` views, key `E` is
     unused (`E` is currently bound only on `agents` and `event_log` file kinds).
   - *Recommendation:* Keep the tab label **`Activity` (`Y`)** (or rename to **`Events`
     (`E`)** if you prefer “Events” over “Activity” as the primary user-facing noun; if
     renamed, also update `#activity` → `#events`, `page-labels.js`, and Overview’s
     `All events` link in one clean commit, while keeping **Event Log** distinct for
     diagnostics).
2. **Overview `Recent Activity` row count (`OVERVIEW_RECENT_ITEMS`).**
   - *Context:* Currently `OVERVIEW_RECENT_ITEMS` shares `OVERVIEW_PREVIEW_LIMIT = 4`
     with Top Contributors, Active Branches, and Recent Releases so README remains
     visible on first paint.
   - *Recommendation:* Keep `4` rows by default (with Tier-1 subsumption making all 4
     slots high-value milestones instead of branch noise), or bump specifically to `5`
     or `6` if you want Overview to show slightly more recent history above File
     Overview and README.
3. **Default behavior when clicking `Branches and Tags` or `Commits` filter chips.**
   - *Context:* Under `All`, branch creations/deletions, tags with releases, and PR
     merge commits are subsumed inside their parent PR/Stack/Release row’s
     **`Associated events`**.
   - *Recommendation:* Automatically lift subsumption when a reader explicitly selects
     `Branches and Tags` or `Commits` (showing each matching ref/commit row directly
     with a subtle `"via PR #N"` / `"via Release vX"` provenance link), and also provide
     a subtle `"Raw"` / `"Show associated inline"` toggle if a reader wants a flat
     chronological stream under `All`.
4. **Separate `Comments and Reviews` filter chip vs.
   keeping PR comments under `Pull Requests` and Issue comments under `Issues`?**
   - *Context:* Current chips are `All`, `Commits`, `Pull Requests`,
     `Branches and Tags`, `Releases`, and `Issues`. Adding `Stacks` and richer PR/issue
     comment clumping raises whether `Comments` should be its own chip.
   - *Recommendation:* Keep `Stacks` folded into `Pull Requests` (or show a `Stacks`
     sub-count / chip only when cached stacks exist) and add a `Comments` (or
     `Reviews and Comments`) chip so readers can scan high-level discussion activity
     directly.
5. **Default window on the Activity/Events tab (`30d` vs.
   `All` with infinite scroll).**
   - *Context:* Currently the Activity tab defaults to `30d`
     (`ACTIVITY_DEFAULT_WINDOW`). With true virtualized infinite scrolling and
     multi-span continuation, a reader on a quiet repository could scroll straight past
     30 days without hitting a dead end.
   - *Recommendation:* Keep `30d` as the fast default window (matching `Pulse`) and
     provide a one-click `"Continue into older history (All)"` action at the end of a
     bounded window—or default directly to `All` since infinite scroll only fetches 50
     rows at a time!

## References

- [Repository pulse, contributors, activity feed, issues, and comprehensive overviews](../done/plan-2026-12-14-repository-pulse-and-overview.md)
- [GitHub issues browsing and pull request parity](../done/plan-2026-12-24-github-issues-and-pr-parity.md)
- [Badge, chip, and icon system rigor](../done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md)
- [Object data model, store, and views](../../architecture/arch-object-model.md)
- [Files interface implementation](../../architecture/arch-interface-files.md)
- [GitHub plugin architecture](../../architecture/arch-plugin-github.md)
- [Parity registry](../../architecture/arch-parity-registry.md)
- [Design system](../../../design-system.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
