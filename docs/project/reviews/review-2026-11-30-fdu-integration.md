# Review: fdu Integration, Feature Coverage and Swap Safety, 2026-11-30

**Date:** 2026-11-30

**Status:** A dated record of two independent reviews of the fdu integration, run the
same day: one of what fdu provides today against everything Metabrowser’s inventory
needs, with the migration risks, and one of whether the inventory backend is safely
swappable at the top of the groundwork stack.
Their findings were applied by follow-up pull requests 4a to 4e on that stack, which did
not merge: the
[fdu integration retrospective](review-2026-11-30-fdu-integration-retrospective.md)
gives each one’s verdict, and
[fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md)
carries the work forward and states the staged rollout.
Line references describe Metabrowser `main` at `11e0d62e3`, the stack tip at `b56afdc0c`
(#520 before its update from `main`), and fdu `9d6dba3` (2026-11-25).

## Scope and Method

Both reviewers read both repositories, the
[revisited research](../research/research-2026-11-17-fdu-backend-revisited.md), the
plan, and the [2026-11-17 review record](review-2026-11-17-fdu-backend-design.md),
checked the documents’ claims against code, and ran what they could.
Each finding carries the kind of evidence behind it:

- **[C]:** read in code at the revisions above
- **[X]:** executed, against the published `fdu==0.6.0` wheel on Linux in the coverage
  review, and against the stack tip with the Python provider behind
  `tests/perturbed_provider.py` in the swap-safety review
- **[R]:** reported by the 2026-11-17 research and not rerun
- **[I]:** inferred from code or other evidence, not executed

The coverage review ran seven probe scripts against the published wheel.
Each opened a small temporary tree, or a real checkout for timing, and asked fdu for
something Metabrowser needs: classification with the shipped registry, ignore scope,
bounds and continuations, change polls, the `Report` projection inside an opened read,
version movement on refresh, and `open()` latency with and without observation.
The probes of unreadable directories ran as root with the capabilities that override
file permissions dropped, so root’s bypass did not hide the failure.
The reviewer also compared fdu’s source between the research’s revision and `main`, and
read fdu’s issues, commits, and releases.

The swap-safety review ran five experiments through the application’s in-process client,
the transport `metab --api` uses, each writing only under a temporary directory: a
change stream that fails shortly after every open; what the routes answer after the
reopen cap, and to a read still in flight when the supervisor replaces the handle; an
unpinned entry read that raises `VersionUnavailableError` while the bus projects a live
change; a read that raises a `BaseException` that is not an `Exception`, and a
checkpoint during the reopen backoff; and a reopen that hangs inside `backend.open()`.

Neither review ran on macOS or reran the 2026-11-17 spike.

## Bottom Line

1. **No fdu gap has closed.** fdu `main` at `9d6dba3` is source-identical to `4450be7`,
   the revision the research ran against, in `crates/*/src` and `crates/fdu-py/python`:
   the 12 files that differ are documentation and tooling.
   0.6.0, released 2026-11-12, is the latest release on PyPI, and fdu’s changelog has
   nothing under Unreleased [X].
2. **Upstream is idle.** [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215),
   Metabrowser’s proposal, is open with no comments and no linked pull request.
   Commits to fdu’s opened root numbered 23 in August, 122 in September, 8 in October,
   and 12 in November, the November ones incidental [X].
3. **fdu does not provide every feature today.** Three of the nine query kinds are
   native (entry, directory, and catalog, with diagnostics composable in the adapter);
   fdu refuses the registry Metabrowser ships at open; it cannot complete a multi-page
   read while its version moves; and Metabrowser’s rollup has changed since the research
   in ways no F item covers [C] [X].
4. **The seam is real, but a swap is not yet safe.** Even a default-off fdu is blocked
   by recovery that can reopen without bound, a permanent failed state that no route
   reports, and a reopen that can hang shutdown; by a retryable outcome that the CLI
   honors and the browser and live stream do not; by a selection that is one environment
   variable and answers an unknown value with a traceback; by conformance that never
   runs a provider’s own observer or pins discovery-time semantics; and by multi-page
   assemblies that assume retained versions (D13) [C] [X].
5. **The boundary and direction hold.** The critical path is upstream fdu work, which
   has no activity, and the unmerged groundwork stack.

## Feature Coverage

What fdu 0.6.0 answers for each thing Metabrowser’s inventory needs.

| Need | fdu 0.6.0 | Items |
| --- | --- | --- |
| Open, progressive discovery, lifecycle, and state | Yes (`opened.py`) [C] | F15; F3 for its edges |
| Entry lookup | Partial: at most 16 projections per read, no fact for `empty`, and `unknown` under an unreadable directory [C] | F5, F6 |
| Directory listing and paging | Partial: the order matches; 4,096 rows per page; a soft work budget; a continuation fails on any version move [C] | D6, D11, F26, D13 |
| Filtered tree (extension, filename, family, recency, size) | No [C] | F13, F8 |
| Grouped tree | No [C] | F13 |
| Directory scalar totals | Yes (`index.rs`) [C] | F6 for totals during discovery and under holes |
| Rollup node tree (Overview, Treemap) | No: scalars only [C] | F10, F12, D22, and `main`’s changes ([Untracked Needs](#untracked-needs)) |
| Navigation tallies | Not natively; partly through `Report`, one full pass each, with raw extensions and nine fixed age bands [X] | F10, F11 |
| Recent files | Not natively; partly through `Report`, one full pass with native paths and no ignored demotion [X]; the maintained recency index has no reader [C] | F9, F8; its ignored-directories answer needs batched ancestor lookups (F5) |
| Catalog | Partial: `Flat` with `EntrySelection` and `Aggregate` [C]; the host asks for `budget.max_files`-row pages, so an adapter chains 4,096-row pages at one version | F8, F14, F26, D11 |
| Classification | Semantics yes, 153 of 153 corpus cases [R]; opening with the shipped registry no, `line 95: unknown family field "chroma_ratio"` [X]; schemas 3 and 4 only, with `hue` required [C] | F1, D9, `mb-uem0`, F19 |
| `.gitignore` | Partial: rules above the opened root are not read, so Git ignores `sub/y.log` and fdu does not [X]; a live `.gitignore` edit is observed and reclassifies [X], which Python does not do | D2, F21, D3 and R7 (`mb-s0v3`), R8 (`mb-8u6t`) |
| Hidden files | Yes for scope (`admission.rs`) [C]; Linux watch registration ignores scope, registering 403 directories against 156 in scope [X] | F15 |
| Symlinks and special objects | Yes: leaves, never followed, outside totals [C] | F6 for `empty` |
| Unreadable directories | Partial. Unobserved: `ready`, partial coverage with `inaccessible`, one `permission` issue, and lookups below it `unknown` [X], which the host shows as scanning forever (`events_route.py`) [C]. Observed: open fails ([Untracked Needs](#untracked-needs)) | D1, R6 (`mb-kde1`), F6, F3 |
| Discovery budget | Stops only when a file would exceed the budget, so three files under `max_files=3` end `ready` and complete [X]; the stack pins the opposite in `test_provider_budget_counts_regular_files_and_stops_when_they_reach_it` [C] | `mb-8lc3`, D17 |
| Paging and bounds | Refused past 16 projections, 4,096 rows, 1,000,000 work, 64 priority paths, and 1,024 refresh paths; no bound is exported to Python [C] | D11, F24, R5 (`mb-rs6c`) |
| Version pins | Exact pins with tip-only retention (`read.rs`) [C]; a refresh of a changed file is three commits, and of an unchanged one two [X] | F26, D13, F22, D8, R31 |
| Live observation | `notify` in recursive mode (`watch.rs`) [C]; a create arrives in 51 ms [X]; no polling backend, no filesystem-type check, and an observer failure is `failed` (`opened.rs`) [C] | F3, F20, F28, D4, D5, D21, `mb-pn95`, `mb-dwo6` |
| Change stream | A clocked journal whose poll returns every retained commit (`journal.rs`), with a 256-path cap [C]; removing a 300-entry directory is one all-dirty commit [X] | F7, D20, D8, `mb-l2eh` |
| Refresh and prioritize | Yes; prioritize takes no depth (`opened.rs`) [C] | F27, F4 |
| Close and cancel | Yes; one blocked poll cannot be cancelled (`journal.rs`) [C] | F25 |
| Git inputs | In-tree `.gitignore` only; neither provider reads `.git/info/exclude` or global excludes; Git pins bypass the provider (`coordinator.py`) [C] | D2 |
| Diagnostics | Partial: at most 64 issues; no boundary metrics, watch vocabulary, or engine logs [C] | R4 (`mb-mjfu`) |
| Native failure isolation | A panic is a `BaseException` and poisons the root (`opened.py`) [C]; no fault seam | D14, F18 |
| macOS | Unknown, never validated; off Linux with glibc, opened discovery uses the portable `read_dir` reader (`scan.rs`) [C]; a file held open for writing reads as of its last close (`fdu-vhrb`) [I] | `mb-6xfh`, F16 |
| Persistence and restart | No: the opened route refuses any cache (`execution.rs`) [C], as Python has none today | `mb-omhf` |
| Packaging | Five `cp312-abi3` wheels and an sdist, with no dependencies; no musl, free-threaded, or Windows arm64 wheel [X] | R14 |

### Status of F1 to F28

None of the fdu changes the research proposed has closed.

| Group | Items | Status at fdu `9d6dba3` |
| --- | --- | --- |
| Open-time | F1, F3, F5, F6, F19, F24, F26 | Open. F1 is the only hard open-time blocker. F3 gains an acceptance case, an observed open on a tree with an unreadable directory. F26 is nearer than it looks: a `Flat` continuation already stores a path position (`read.rs`), and only the version check refuses to resume it [C] |
| First answers | F10, F12, F14, F15 | Open. F12 asks for the rollup shape from before `main`’s Treemap changes and needs amending in jlevy/fdu#215 |
| Complete the algebra | F7, F8, F9, F11, F13 | Open |
| Cost, observation, and test support | F4, F16, F17, F18, F21, F22, F25, F27 | Open; F22 is a fallback, never proposed as work |
| Adoption gates | F2, F20, F28 | Open. D10 still holds: `push_text` in `read.rs` escapes only `%` [C] |
| Withdrawn | F23 | Filed with fdu as a packaging matter |

fdu’s own remaining beads in this area are `fdu-a0cf`, `fdu-pokc`, and `fdu-2xfp`, and
fdu-py is marked Alpha [C].

## Untracked Needs

Needs that no D, F, or R item covered on 2026-11-30.

1. **Metabrowser’s rollup changed on `main`** (`9ef234624` and `12216586d`, 2026-11-23).
   It is now a budgeted node tree expanded heaviest first under one shared node budget
   (`inventory_rollup.py`, bounded by `ROLLUP_MAX_NODES` and `ROLLUP_MAX_DEPTH` in
   `settings.py`), with entry counts per level for all and for visible entries, file
   rows as children, and two `RollupQuery` fields: `ignored` (`include` or `exclude`), a
   semantic a provider must answer, and `encoding` (`json` or `compact`), a wire shape
   the provider builds (`inventory_rollup._compact_file`). F12 and D22 describe the
   earlier shape, and no conformance case covers either field [C].
2. **Ignore rules in a root that is not inside a Git repository.** Python applies none
   (`build_gitignore_check_for` in `walker.py`, `build_gitignore_check` in `tree.py`)
   [C]; fdu applies every `.gitignore` at or below its opened root, and ignored two of
   the probe’s three files [X]. That changes unignored totals, Recent, the catalog’s
   default, and `ignored=exclude` for a folder that holds several repositories.
3. **Observed open fails on Linux when any directory under the root is unreadable**,
   hidden and pruned directories outside the scope included, with a `FilesystemError`
   for `EACCES` [X]. The 2026-11-17 spike ran as root, so it never saw this.
   Python degrades to a failed watch instead [I].
4. **Discovering a directory of more than 256 entries is an all-dirty commit**, by the
   256-path cap and the executed removal case [I]; the host answers all-dirty with an
   SSE resync for every connection and a projection-cache clear (`events_route.py`,
   `runtime.py`) [C].
5. **Warm restart.** The opened route starts cold only, and only fdu’s `fdu-wpa0` covers
   persistence [C].
6. **macOS conformance has no CI tier;** `mb-6xfh` is one manual run [C].
7. **Git pins call `build_rollup` directly** (`git/content_routes.py`), so R3’s host
   shaping must be shared with them [C].
8. **No default selection policy where fdu publishes no wheel:** musl, free-threaded
   CPython, and older macOS [I].
9. **`WATCHFILES_FORCE_POLLING`** (`watch_backends.py`) has no fdu equivalent short of
   F20 [C].

## Migration Risks

- **Semantics:** ignored-set differences (D2 and need 2); the budget edge (`mb-8lc3`);
  `directories_indexed`; aggregates withheld until coverage completes, so one unreadable
  directory means no totals ever; backslash order (F2); partial or inaccessible coverage
  read as scanning forever; an observer failure as `failed`; an open that fails with
  `EACCES` or `ENOSPC`; `poll` mode refused; a panic as a `BaseException`. Two or three
  commits per refresh invalidate version pins, rollup bodies keyed by ETag, and the
  activity tracker’s candidate set (`active_tracker.py`) [C] [X].
- **Churn:** any assembly longer than one 4,096-row page, such as the SSE snapshot at
  depth 20 or the catalog, fails after its bounded attempts while the version moves, and
  tailing a live log moves it continuously [C] [I].
- **Performance:** about 12 to 18 µs per row at the seam [R]; a 500,000-file catalog
  takes seconds [I]; engine memory equal to Python’s on `project-10`, 159 against 161 MB
  [R]; one producer thread [C].
- **Platform:** macOS is the primary platform and unmeasured, with a slower reader and
  fdu’s exp-126 at 6.5 times its one-shot wall time [R]; under Docker or FUSE, fdu would
  go stale silently (F28) [I].
- **Packaging:** fdu is first-party and outside the cool-off
  (`SUPPLY-CHAIN-SECURITY.md`), but needs a table row with its wheel digests and an
  `exclude-newer-package` entry; `make install` syncs dependency groups, not extras; CI
  runs a free-threaded 3.14t job that an `abi3` wheel cannot serve, and the marker that
  would exclude it is unconfirmed; about 80 Rust crates are outside Metabrowser’s audits
  [C].
- **Ownership:** one maintainer owns both projects; fdu shipped seven releases from
  2026-09-25 to 2026-11-12 and none since [X].
- **Rollback:** the opened route writes nothing and Python stays in the build, so
  rollback is a change of selection; but a browsed folder’s `.env` cannot carry the
  provider variable (`dotenv.py`, by design), the macOS app drops it
  (`ChildEnvironment.swift`), and a flag the app passes is an app-contract change
  (`metab-contract.toml`, its golden, and `MetabRequirement.minimumRelease`) [C].

## Swap Safety

### Contract Neutrality

The seam holds where it was built to: only the factory imports a concrete provider
(`tests/test_inventory_provider_ownership.py`), `main` added no new walk or read site,
and ETags carry the engine session [C].

The host still depends on Python behavior in these places [C]:

1. `api_capabilities` compares watch strings (`watch_mode` against native or polling,
   `watch_state` against running), which the contract forbids (`mb-mjfu`).
2. Browser wire models cross the seam, and `main` added `RollupQuery.ignored` and
   `RollupQuery.encoding`. `compact` is a provider obligation with no conformance case,
   and neither D22 nor `mb-gwlw` recorded it.
3. Pending aggregates are unstated: the host and browser read a `total_files` of `None`
   as pending, and no case reads an entry during discovery.
4. Presence is ambiguous: Python answers `unknown` for any miss while coverage is
   incomplete, and the bus turns an unknown dirty path into a resync for every
   connection.
5. Assemblies assume retained versions: the tree, grouped-tree, catalog, and
   SSE-snapshot assemblies pin a version and restart a bounded number of times with no
   backoff (`tree_page_assembly.py`, `events_route.py`; D13, `mb-rs6c`).
6. Tuning is Python-shaped: the catalog and activity reads ask for `budget.max_files`
   rows in one page, `/api/tree` polls every few milliseconds while cold, and one
   grouped tree runs at a time (`runtime.py`).
7. Only `VersionUnavailableError` and `ProviderFailureError` have handlers;
   `InventoryConsistencyError`, `InventoryPublicationError`, `InventoryClosedError`, and
   an untranslated panic answer 500.
8. Bypasses remain: `metab --walk` text and stream modes call the Python walker
   (`mb-iyu7`), and `_folder_not_indexed` uses the default hidden allowlist.

Past 256 paths fdu goes all-dirty, which the host answers with a resync for every
connection [I].

### Selection Today

Only `METABROWSER_INVENTORY_PROVIDER` selects a provider (`runtime.py`,
`events_route.py`, `walk.py`), and the benchmarks take `--provider` [C]. An unknown
value raises `ValueError` from the factory, printed as a raw traceback with exit status
1 [X]. There is no extra and no fallback: recovery reopens the same backend [C]. The
active provider appears in `/api/index/progress`, `/api/index/meta`,
`/api/capabilities`, and `/_debug/inventory`, but not in `metab --doctor`, the startup
line, or the browser [C]. The choice is global per process, and its default is spelled
in three places, once in `factory.py` and twice in `runtime.py` [C]. The macOS app’s
`ChildEnvironment` drops the variable but passes `METABROWSER_CONFIG_DIR`, so a
`config.yml` setting would reach a Finder launch [C].

### Safety Nets

The conformance registry is provider-selectable and parametrized: 28 cases, each run
plain, renamed, and with split batches [C]. It pins settled, unwatched semantics well.
It does not pin [C]:

- live observation: every case runs with `watch_mode="off"`, and the end-to-end suite
  drives `coordinator.refresh` through the Python provider’s emit path
  (`tests/test_e2e_filesystem_to_sse.py`);
- discovery-time semantics, such as pending aggregates and the scope of `unknown`;
- `main`’s `ignored` and `encoding`;
- the navigation row shape (`mb-nqgs`), the Git ignore oracle (D2), case and
  normalization (D18), or unreadable directories (D1);
- entry modification times, which the semantic digest omits from its seven-entry corpus.

`devtools/inventory_digest.py` digests seven routes per provider in fresh processes and
refuses a run where the served provider differs from the requested one, but it reads
static corpora and gates nothing [C]. There is no shadow mode, which the plan excludes.
`tests/perturbed_provider.py` cannot perturb single-version retention, the 256-path
dirty limit, or per-session sequences [C]. Layer 3a showed no lost update.

### Defects at the Stack Tip

| # | Finding | Evidence | Follow-up |
| --- | --- | --- | --- |
| S1 | Recovery has no budget across recoveries: `_request_recovery` starts a supervisor whenever the last one has finished, and `RECOVERY_ATTEMPT_DELAYS_S` caps only consecutive open failures within one run. A handle whose `changes()` fails 20 ms after each open was reopened 170 times, with 169 host resets, in 5 s, and never left failed | [X] | 4a (`mb-kd8g`) |
| S2 | The failed state is permanent, invisible, and advertised as retryable: past the reopen cap every inventory route, `/api/index/progress`, `/api/index/meta`, and `/api/capabilities` among them, answers 503 `inventory_provider_failed` with `Retry-After` indefinitely, because only the lifespan and `--walk` open a root; no route reports the `provider_failure` issue; and no golden pins `inventory_provider_failed` | [X] | 4a (`mb-kd8g`), 4b (`mb-q08k`) |
| S3 | A hanging reopen blocks everything, shutdown included: the reopen awaits `backend.open()` and its first read with no bound while it holds the coordinator lock | [X] | 4a (`mb-kd8g`) |
| S4 | A read still in flight past the drain bound when the supervisor replaces the handle answers 500 with an unhandled `InventoryConsistencyError` | [X] | 4b (`mb-q08k`) |
| S5 | A panic on the read path is not recovered: `_provider_call` catches only `ProviderFailureError`, so a `BaseException` propagates and starts no recovery | [X] | 4a (`mb-kd8g`) |
| S6 | The live path treats the retryable outcome as a crash: a `VersionUnavailableError` from the unpinned entry read in `_project_change` logs “events bus relay crashed”, and the relay’s backoff doubles toward its 30 s ceiling | [X] | 4b (`mb-q08k`) |
| S7 | The browser ignores the 503: `loadTree` shows “Could not load files. Refresh the page to try again.” for any answer that is not OK, and nothing reads `Retry-After` or the codes (`app.js`) | [C] | 4c (`mb-y95s`) |
| S8 | A comment in `coordinator.py` says a checkpoint does not wait during recovery; it waits on `_transitioning` | [X] | 4a (`mb-kd8g`) |
| S9 | Abandoned closes accumulate and are never joined at `close()` | [I] | 4a (`mb-kd8g`) |
| S10 | Merge hazards: layer 2b’s strict xfail against `main`’s directory-time fix (`bd2750d49`), and `CHANGELOG.md` entries against `changelog.d/` | [C] | Resolved in the stack’s update from `main` |
| S11 | `test_each_shipped_provider_has_the_one_golden_that_pins_its_name` requires a pin golden for every factory entry, which contradicts D12 and cannot pass without the extra | [C] | 4d (`mb-d58g`) |

## Proposed Design: Default-Off to Default-On

The swap-safety review proposed this selection and rollout surface.
It is a proposal; follow-up 4d, implemented in the stack and not yet merged, builds its
Python-only part.

- **One resolver.** `inventory_engine/selection.py` defines `ProviderChoice` (`python`,
  `fdu`, or `auto`), one `DEFAULT_PROVIDER_CHOICE` constant, and
  `resolve_provider_selection()`, which returns a `ProviderSelection` with the requested
  choice, its source, the resolved provider, and any fallback reason.
  Precedence is `--inventory-provider`, then `METABROWSER_INVENTORY_PROVIDER`, then
  `inventory_provider` in `config.yml`, then the default, the order `--open-in` resolves
  in (`cli/main.py`, `cache/records.py`). The flag sets the environment for the
  in-process server, and a browsed repository’s `.env` cannot set it (`dotenv.py`).
- **The factory.** `InventoryProvider.FDU` with a lazy import, a
  `provider_availability()` check, and a typed `InventoryProviderUnavailableError` that
  the CLI reports with the install command.
- **A fallback that is never silent.** An explicit `fdu` fails at startup when the extra
  is absent. `auto` picks fdu when it is available and Python otherwise, with a reason.
  Mid-session, `auto` moves to Python once the recovery budget is spent, and stays
  there. A composite `FallbackBackend(primary, fallback)` implements
  `InventoryBackend.open()`, and `ProviderDiagnostics.provider` names the provider
  actually serving. This amends the plan’s “does not add an `auto` fallback” and R10’s
  “no silent fallback”, and waits for digest parity.
- **Reporting.** Host-owned `provider_requested` and `provider_fallback` beside
  `provider` in `/api/index/meta` and `/api/capabilities`; an inventory check in
  `metab --doctor`, like the YAML accelerator’s (`cli/doctor.py`); and one startup log
  line.
- **Parity and goldens.** A data-tier parity row; `cli-api-provider-python.tryscript.md`
  extended with the flag, the environment, `config.yml`, and their precedence; goldens
  for an unknown name, an explicit `fdu` without the extra, and `auto` resolving to
  Python with its reason; a `cli-doctor` golden; and fdu pin goldens only in a CI job
  with the extra installed.
- **The extra.** `fdu==<exact>` with an environment marker, a `SUPPLY-CHAIN-SECURITY.md`
  row, and installed-wheel smoke tests with and without it (R14). Unconfirmed: a marker
  that excludes free-threaded 3.14t.
- **The flip.** `DEFAULT_PROVIDER_CHOICE` becomes `auto` in a minor release, and CI
  keeps a Python lane.

## Proposed Sequence

**On the groundwork stack.** The reviews asked each layer for: #498, its conflicts and
the plan’s changelog wording; #501, a typed error for an unknown provider and a rework
of the pin-golden test; #503, a changelog fragment; #507, `ignored` and `encoding`
recorded under D22; #508, the xfail deleted, `mtime_ns` asserted after a live change,
its documents fixed, and cases for the new rollup parameters; #519, S1, S2, S3, S5, S8,
its changelog claim, and a fragment; #520, S4, S6, a golden for
`inventory_provider_failed`, and a fragment; and S7 in its own pull request before fdu.
The stack’s update from `main` and follow-ups 4a to 4e carry them.

**Python-only prerequisites:**

1. The browser retries the retryable 503, as a browserless state machine with a golden
   session (4c, implemented in the stack and not yet merged).
2. The selection surface: flag, environment, `config.yml`, typed errors, doctor, startup
   line, parity row, and goldens, with `python` the only value (4d, implemented in the
   stack and not yet merged).
3. Conformance completeness: live observation through each provider’s own observer,
   discovery-time rules, the navigation row shape, and the Git ignore oracle (R8),
   including subdirectory and no-repository cases (`mb-8u6t`).
4. Paging under version movement (`mb-rs6c`, D13), with perturbations for single-version
   retention and the dirty-path limit.
5. The typed watch vocabulary (R4, `mb-mjfu`).
6. Contract-owned aggregates (R3, `mb-gwlw`, `mb-nqgs`), with `ignored` and `encoding`
   moved to the host and the shaping shared with Git pins.
7. `--walk` through the runtime (R23, `mb-iyu7`).
8. Bounds on open, close, and reads under the coordinator (D15).
9. Honest unreadable directories in the Python provider (R6, `mb-kde1`).
10. The decisions the coverage review asks to record: ignore scope without an enclosing
    repository; the Treemap rollup’s aggregate shape, amending D22; and, for `mb-8lc3`,
    stopping only when a file was refused, changing the Python provider and its pinned
    test together.
11. The spike rerun on merged `main` as a non-root user, against the 28-case registry
    and both wrappers, replacing “17 of 22”.

**Default-off fdu:**

12. The thin adapter (`mb-urh5`) with a Linux CI job that runs conformance, the product
    suites, and the digest differential.
    It needs prerequisites 2 and 4, the fixed stack, and fdu’s open-time group
    (`mb-xd56`). While fdu’s observed open fails on an unreadable directory, the adapter
    may reopen unobserved and report D5’s degraded state, never a silent switch of
    provider.
13. The fallback measurement harness (`mb-b1v3`), then each native projection as fdu
    releases it.
14. macOS validation (`mb-6xfh`), then a macOS CI tier for provider conformance.
15. The macOS app’s provider preference (`mb-e9uw`), through `config.yml` or a flag,
    with the app-contract and `MetabRequirement.minimumRelease` update.

**Default-on:**

16. `auto` with `FallbackBackend`.
17. The paired measurement with its budgets (`mb-wb7e`), or a decision that decouples
    the walker loop and `mb-omhf` from fdu.
18. A field differential through the debug digest.
19. The default flip in a minor release, with the packaging policy (an extra or a
    dependency, and `auto`’s fallback where fdu has no wheel) settled first.

**Upstream fdu,** in order, each marked (a) when it blocks default-off fdu and (b) when
it blocks default-on:

1. **(a, b)** A decision on jlevy/fdu#215: answers to the joint decisions, or a
   statement that opened-root work is paused.
2. **(a, b)** F1’s classification profile, with schemas 3 to 5 and presentation fields
   optional.
3. **(a, b)** An issue for observed open failing with `EACCES` on an unreadable
   directory, as an F3 acceptance case; for default-off, it blocks any tree a non-root
   user cannot read in full.
4. F12 and D22 amended in jlevy/fdu#215 for the budgeted, heaviest-first node tree.
5. **(b)** F26’s resumable positions, `Flat` first, followed by Metabrowser’s D13
   ledger; default-off needs it too to be usable under churn.
6. An issue for discovery commits of more than 256 entries going all-dirty.
7. F24, F5, F6, and F3.
8. Native projections and cost: F10, F12 as amended, F9, F11, F13, F14, F15, F7, F8, and
   F16, a bulk reader for macOS.
9. The adoption gates: F2, and F20 or F28 (`mb-pvc4`), with F21 decided alongside D2.

## Research and Plan Status

What still holds [C]: the boundary; three of nine kinds native; both open-time blockers,
the registry and path identity; the lifecycle fit; the measurement method; packaging
readiness; and the rule that adoption needs every kind native and the gates passed.
fdu-py’s `opened.py` matches the research’s description (`OpenedIndex` with `open`,
`read`, `state`, `changes(after, *, timeout)`, `refresh`, `prioritize`, and `close`,
beside `OpenedOptions`, `EntryScope`, `SemanticIdentity`, and `TimeBasis`);
`SCHEMA_VERSIONS` in `file_rollup_manifest.rs` holds 3 and 4 against Metabrowser’s
schema 5; and F1, F2, and D10 stand.

What went stale, and where the pull request carrying this record applies it:

| Finding | Applied in |
| --- | --- |
| “17 of 22 conformance cases pass”: the registry is now 28 cases in three wrappings, and fdu fails the budget-edge case by construction | The research’s status says its findings describe `db08e3b8`; the rerun is prerequisite 11 |
| F12 and D22 predate the Treemap rollup | D22 in the research and the architecture document |
| D2 omits a root outside any repository | An open question beside the decisions table |
| R21 was done on `main` another way: the activity tracker rereads its catalog only when the engine version moves, which fdu’s finer versions would make more frequent, each a full `Flat` scan | R21 in the research and layer 7 of the plan |
| The plan’s `CHANGELOG.md` rule | The plan and research name a changelog fragment |
| The spike harness reaches into `_PythonInventoryStore` privates, was not rerun on `main`, and ran as root | The spike README’s Reproduce section |
| R15 could use the user’s `config.yml` (`config_file.py`) | The proposed design above; follow-up 4d |
| “Thin adapter after fdu’s open-time group releases” has no upstream motion, so upstream work is the schedule | [fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md) |

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
