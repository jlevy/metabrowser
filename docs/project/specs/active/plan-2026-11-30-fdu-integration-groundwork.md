# Feature: fdu Integration Groundwork

**Date:** 2026-11-30 (last updated 2026-11-30)

**Author:** Drafted with LLM assistance for the project owner’s review

**Status:** Draft. It replaces the 17 draft pull requests of stack #682 (#498 to #986)
and the unpublished layers 4i to 4n. Where things stand:

- **Phase 1:** no pull request is open yet.
- **Phase 2:** jlevy/fdu#218 is open and reviewed.
  Agents are implementing A1, A2, the work-ceiling accounting, A8, A7, the memory items,
  and the read guard; none of these is finished.
- **Phase 3:** U1 to U3 are in progress.
  jlevy/fdu#219 and #220 are open as drafts.
- **Phase 4:** deferred.

[fdu Integration Retrospective](../../reviews/review-2026-11-30-fdu-integration-retrospective.md)
records why the stack is rebuilt, the verdict on each earlier pull request, and the
evidence. This plan continues Phase 2 of
[Inventory Provider Refactor and fdu Adoption](plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md).

## Overview

Metabrowser will adopt fdu’s opened-root engine as a second inventory provider.
It answers each query kind natively or with a typed unsupported result, and it keeps no
copy of fdu’s index.
The first attempt built an adapter that composed five kinds from a whole-index image.
That design failed under churn and drew about 7.5k lines of coping code around it, as
the retrospective records.

This plan rebuilds the effort from `main` in four phases, each one stack of pull
requests:

1. **Metabrowser groundwork.** Nine small changes, each safe to merge with fdu disabled.
   Eight fix a defect on `main` or simplify the provider contract; the ninth vendors
   fdu’s source.
2. **fdu core improvements.** Changes that leave fdu’s output the same or strictly
   better: per-row read cost, the work-ceiling accounting, binding cost, memory, and
   reports that stop holding the index lock for a whole walk.
3. **fdu semantics and observation.** One selection vocabulary, selection by
   classification, symlinks in the tree view, watching around an unreadable directory,
   leaf counts, bounded journal polls, and resumable continuations.
4. **Native-first integration (deferred).** The adapter, built against the fdu release
   that carries Phases 2 and 3.

## Goals

- Land groundwork on `main` that is clean, clearly correct, and safe with only the
  Python provider. Each layer must stand on its own and need no later layer.
- Fix the defects on `main` that the effort found:
  - a moved version that escapes a route answers 500;
  - one unreadable directory stops all live updates;
  - a kind swap stops the Python watcher;
  - `/api/capabilities` reports `polling` when nothing observes;
  - the Python provider’s ignore verdict for a `dir/**` rule differs from git’s.
- Settle the contract decisions the adapter depends on:
  - D7 decided: filtered and grouped trees are complete-or-limit and never page;
  - D12 as #507 recorded it;
  - D14 as decided, with no re-probe policy.
- Make fdu strictly better for every caller: per-row and binding cost, the work
  ceiling’s accounting, memory, the read guard, selection semantics, and observation.
- Leave a native-first integration with nothing to delete: no composition, no mirror,
  and no retry loop in the adapter.

## Non-Goals

- **Composition.** No kind is ever answered from an image of fdu’s index, as a fallback
  or as a scaffold.

- **Making fdu the default.** That waits for the gates in
  [Phase 4](#phase-4-native-first-integration-deferred).

- **A recovery policy beyond D14.** That means no episodes, healthy window, re-probe
  schedule, or scaled open bound.
  A schedule is added only after a field failure has been measured.

- **Selecting the provider from `config.yml` before the macOS app needs it.** That
  arrives with `mb-e9uw`.

- **The Python watcher’s planned watch around unreadable directories** (4h’s planning
  walk). Phase 1 announces the refusal instead; see Open Questions.

- **fdu proposals that need the maintainer’s design:**
  - U4 and U10, classifier-key tallies and the dominant key;
  - the budgeted rollup tree (G3);
  - `fdu-eru0`, registering watches from the listed directories.

  They are listed under [Phase 3](#phase-3-fdu-semantics-and-observation) as proposals
  and are not scheduled.

## Background

The 2026-11-17 research concluded that fdu 0.6.0 answers only three of the nine query
kinds natively. On 2026-11-30, 4g amended D12 to compose the other five in `src/` from a
`Flat` image read at one version.
Three findings followed:

- **The premise was false.** The audit and its review found that `ReportProjection`
  already answers Recent, filtered trees whose filter drops every symlink, age-grouped
  trees, six navigation fields, and every rollup node fact.
  The paused layers 4l and 4n then proved Recent and filtered trees native on 0.6.0.
- **Composition fails under churn.** Under a writer that commits, native reads answered
  every time and composed reads answered none.
- **The cost of the attempt.** The stack had grown to 38,144 inserted lines at 4h. Its
  records, composition, unmeasured policy, and review fixes were stacked as new layers.

The retrospective has the evidence for each claim, the gaps that remain, and the verdict
on every earlier pull request.

The gaps that remain are in fdu, and they are general:

- reports walk the index under its read lock;
- the work ceiling refuses large roots, because each view is charged a full pass;
- rows are built before the selection is tested;
- the binding validates every row again;
- names and paths are stored several times;
- the tree view omits symlinks;
- the extension tallies are raw where Metabrowser’s are logical.

Fixing them upstream first follows fdu’s own order: “Settle the engine’s contract before
aligning the other side against it.”

## Design

### Approach

- **Upstream first, translation last.** Phases 2 and 3 change fdu.
  Phase 4 writes an adapter that only translates, against a released fdu that already
  carries those changes, so the adapter needs none of 4g’s shims.
  Those shims are the schema-4 registry rewrite, hiding reconciled gaps, and (on Linux,
  for scopes that follow no link) reopening unobserved after `EACCES`.
- **Native or typed unsupported.** A kind fdu cannot answer exactly returns a typed
  unsupported result. That result is listed in `tests/provider_differences.py` as a
  strict expected difference naming its upstream item, and the list may only shrink
  (D12).
- **Single-shot kinds at one version.** `entry`, `filtered_tree`, `grouped_tree`,
  `rollup`, `navigation`, `recent`, and `diagnostics` are each one `read()`. They are
  complete-or-limit (`QueryLimitProjection`) and never page (D7), so they cannot raise
  `VersionUnavailableError`. `directory` and `catalog` page:
  - they are pinned until U9;
  - after U9 they resume by position and reconcile through the journal (D13).
- **The groundwork is provider-neutral.** Each Phase 1 layer is justified by the Python
  provider alone: a defect it fixes on `main`, or contract surface it removes or
  single-sources. Nothing in Phase 1 names fdu.
- **Strict improvements upstream.** Phase 2 changes leave output identical, with two
  exceptions that are strictly better: 2.1 reads a registry it refused before and names
  a refused watch truly, and 2.3 answers more reports and reports truer work.
  Phase 3 changes semantics only additively, or opt-in where default output would change
  (U3), and designs U9 before building it.

### Components

**Metabrowser:**

- **The contract** (`inventory_engine/contract.py`). It owns:
  - the filter’s rules: `InventoryFilter.rejects_symlinks` and the time-window edges;
  - the suffix rule;
  - the typed watch vocabulary.

  It loses the filtered and grouped continuations and the unread fields.

- **The Python provider** (`providers/python_inventory.py`). It reads the contract’s
  rules, stops paging filtered trees, and survives ordinary races in `_refresh_path`.

- **The host:**
  - `server.py`: one handler for `InventoryContractError`;
  - `inventory_moved.py`: the outcome codes;
  - `events_route.py`: SSE resync on a moved version, and an honest `events.stream`;
  - `tree_page_assembly.py`: no grouped assembly.

- **Ignore rules** (`ignore_filter.py`). `HierarchicalGitIgnore` decides a directory as
  git does.

- **Test infrastructure:**
  - `inventory_engine/seams.py`;
  - `tests/perturbed_provider.py`;
  - the conformance registry in `tests/test_inventory_provider_contract.py`.

**fdu:**

- `crates/fdu-core/src/opened/read.rs`: selection-first rows, report charging, and the
  read guard.
- `classify.rs`: classification without allocation.
- `index.rs`: slot layout, shared strings, serving indexes, and leaf counts.
- `query_selection.rs` and `engine_contract.rs`: one `EntrySelection` for every
  projection, selection by classification, and resumable continuations.
- `watch.rs` and the watch session: watching around an unreadable directory, and
  retiring reconciled gaps.
- `crates/fdu-py`: the columnar accessor, and the Python surface of every core change.

### API Changes

**Metabrowser, by Phase 1 layer.** These are internal contracts that change everywhere
in one commit (`AGENTS.md`, Compatibility and Legacy Code):

- **1.3:** `FilteredTreeQuery` and `GroupedTreeQuery` lose their continuation fields.
  `InventoryFilter` loses `type_families`. Two projections lose `valid_until_ns`.
  `InventoryFilter` gains `rejects_symlinks`, `recency_cutoff_ns`, `band_cutoff_ns`, and
  `floor_ns`. The contract gains `extension_matches_by_suffix` and `bounded_count`.
- **1.5:** inventory routes answer 503 with `{error, code, retry_after_s}` and
  `Retry-After` for `inventory_version_moved`, and 503 with no hint for
  `inventory_unavailable`. On `main` they answer 500.
- **1.6:** `ProviderDiagnostics.watch_mode` becomes a `WatchMode` and `watch_state` a
  `WatchState`. On the wire, a root with no watcher reports `none`, where it reported
  `polling`. `/api/capabilities` reports `events.stream: off` with a reason when the
  observer is off or has failed.
- **1.8:** a directory is ignored only when a rule matches the directory itself.

None of these is in the macOS app’s contract (`arch-app-contract.md`).

**fdu:**

- **Strictly additive:**
  - schema 5 (2.1);
  - a columnar accessor (2.4);
  - `EntrySelection` on reports, with `portable_path` and classification on report rows
    (3.1);
  - classification predicates (3.2);
  - leaf counts in `RollUpSummary` (3.6);
  - `max_commits` and an impact-only detail level on change polls (3.7);
  - opt-in `on_moved: resume` on continuations (3.8).
- **Output changes:**
  - `Work` charges and refusal thresholds (2.3);
  - symlink leaves in the tree view (3.3), opt-in or versioned;
  - watching around an unreadable directory (3.4);
  - reconciled gaps that retire (3.5).

### Installation Cost of the fdu Backend

Only installs that add the `fdu` extra pay for the fdu engine.
A plain install resolves the same packages as today, and the Python provider never
imports fdu: `inventory_engine/factory.py` imports the adapter only inside its fdu
branch, after checking that the package is installed (4.5). The figures below were
measured on 4g’s adapter and extra, which 4.5 and 4.6 reproduce in these respects.

The extra adds one package with no Python dependencies: fdu’s `cp312-abi3` wheel, one
native module and its Python surface.
That is about an eighth more download, a tenth more installed size and a quarter more
native code; fdu becomes the second-largest native package after pypdfium2, about the
size of pydantic-core.
Per-platform download sizes are the `size` fields of `uv.lock`’s `fdu` entry, installed
sizes are each wheel’s RECORD, and the measured before-and-after figures, install times,
startup cost (none when fdu is not selected) and the memory a selected fdu adds are in
the
[install-cost report](../../reviews/evidence/fdu-integration-2026-11-30/install-cost.md)
of the 2026-11-30 measurement.

Coverage matters more than size.
fdu publishes wheels for glibc Linux (x86-64 and arm64), macOS (x86-64 and arm64) and
Windows x86-64, and none for musl Linux, Windows ARM64 or free-threaded CPython.
On those targets the extra falls back to compiling fdu’s Rust sdist, which with fdu
0.6.0 fails on current stable Rust because the crates deny warnings and call a method
the new release deprecates.
In this repository `no-build-package = ["fdu"]` in `uv.toml`, which 4.5 adds, stops the
fallback; installs elsewhere should name a GIL interpreter, as the documented command
does, and refuse the build.
PEP 508 cannot exclude musl or free-threaded targets, so fdu stays an extra until it
publishes wheels for every target Metabrowser installs on, and a later `auto` default
falls back to Python where fdu is absent rather than requiring it.

The macOS app’s bundle does not change: it runs an external `metab`. The app passes
neither the flag nor the variable, so choosing fdu there waits for the `config.yml`
setting that arrives with `mb-e9uw`. Each fdu bump moves the extra’s pin, `FDU_VERSION`,
`FDU_SOURCE_COMMIT`, `uv.lock` and `vendor/fdu` together in one commit, held equal by
tests, and includes a review of the SBOM’s crate changes, which Metabrowser’s audits do
not see.

## Implementation Plan

Every pull request carries the changelog fragments of the beads it closes, and passes
`make verify` (Metabrowser) or `make check` (fdu) before handoff.
The sizes given are estimates from the source layers, not builds.

### Phase 1: Metabrowser Groundwork

**The stack.** One formal stack off `main`, bottom to top, under the Phase 1 epic
`mb-vis4`. Each layer names its bead.
1.2 to 1.4 build on one another.
1.5 to 1.8 need nothing above 1.2, except that 1.7 reports through 1.6. 1.9 needs no
other layer.

**Why nine layers.** The other phases keep to the usual limit of eight pull requests per
stack. Phase 1 has nine because the owner asked for fdu’s source to be vendored as a
submodule now, and that change shares no concern with the other eight.
Folding it into one of them would make a review unit with two concerns, and moving it to
Phase 4 would delay a source reference that Phases 2 and 3 use while they are developed.

- [ ] **1.1 Records, decisions, and this plan** (`mb-hybt`; docs only; about +2,500)
  - **Scope:**
    - The research brief `research-2026-11-17-fdu-backend-revisited.md`, with a dated
      addendum. The addendum says the three-of-nine conclusion was refuted on 2026-11-30,
      and it records the native layers’ corrections.
    - The spike, reduced to `explorations/fdu-provider-spike/README.md` with a dated
      addendum. Its code, harness, research inputs, and evidence are cited by the tag
      `record/fdu-provider-spike-2026-11-17` at `85af074b3`, and its basedpyright
      exclusion is removed.
    - The review records, with local paths stripped:
      - 2026-11-17;
      - the 2026-11-30 integration review;
      - the report-projection audit and its review;
      - the retrospective, with its evidence under
        `docs/project/reviews/evidence/fdu-integration-2026-11-30/`.
    - This plan, and a status line in the 2026-08-23 plan that points to it.
    - Decisions D1 to D22 in `arch-inventory-provider.md`, with these three settled:
      - D7: Decided. A filtered or grouped tree is one complete-or-limit read at one
        version: it answers whole or with `QueryLimitProjection`, and never pages.
      - D12: as #507 recorded it, except that “no goldens” becomes “a pin golden only
        where the provider is installed”.
      - D14: as decided. Past the cap, the root stays failed until it is replaced or the
        server restarts.
    - D22 stays open, and it names the node budget.
    - Index entries in `docs/project/README.md`.
  - **Ports from:**
    - #498 at `85af074b3`;
    - #507 `70adc24e0`;
    - the record in 4e `8c7b8126f`;
    - the records and the D7 row in 4k `bb09804fc`;
    - [`stack-simplify/PLAN.md`](../../reviews/evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
      Section 6.
  - **Fixes from review:**
    - #507 A2: the decisions check compares each status with the research’s.
    - #507 A3: restore the D8 and D15 clauses.
    - #507 A4: pin “Work Charges” with a Python provider test.
    - #498 A2: correct the spike’s headline numbers.
  - **Risk:** low. Docs, one decisions check, and the `pyproject.toml` exclusion.
  - **Verification:**
    - `make lint-check`, which runs Flowmark, public hygiene, and the docs-discipline
      links and index;
    - the decisions check;
    - #507’s mutation probe: relabelling a row’s status fails the check.

- [ ] **1.2 Tests select and wrap the provider through the contract** (`mb-yg50`; about
  +1,250 / −240)
  - **Scope:**
    - `resolve_inventory_provider()` in `factory.py`.
    - The harness, the conformance registry, and the goldens follow
      `METABROWSER_INVENTORY_PROVIDER`.
    - `cli-api-provider-python.tryscript.md` pins the name.
      The test requires a pin golden for each installed provider.
    - An unknown name is one `Error:` line and exit 1, with no traceback.
    - `seams.py` and the composition root’s `backend=`.
    - The perturbing test provider and its faults.
    - Converted tests that stop patching Python internals.
  - **Ports from:**
    - #501, branch head `746b39170`;
    - #502, branch head `e30530022` (with `3037806eb`);
    - the unknown-name error of #982 (`dfb62d198`, `e59f19cf4`), from the variable only.
  - **Fixes from review:**
    - #501 A2: “Adding a Provider” requires a CI selection and the pin golden.
    - #502 A2: restore the rollup mutation-during-aggregation test, and the test of the
      pinned-collision branch.
  - **Risk:** low. Production builds the runtime with no seams.
  - **Verification:**
    - `tests/test_inventory_walk_work.py` unchanged;
    - goldens unchanged apart from the new pin golden and the unknown-name golden;
    - #501’s spelling matrix for provider names.

- [ ] **1.3 The contract owns the filter rules, and trees are complete-or-limit**
  (`mb-kh6p`; about +200 / −450)
  - **Scope:**
    - Move the rules into the contract with no change in behaviour:
      - `InventoryFilter.rejects_symlinks` replaces the inline rule at
        `python_inventory.py:2669`;
      - `recency_cutoff_ns`, `band_cutoff_ns`, and `floor_ns`;
      - `extension_matches_by_suffix` and `bounded_count`;
      - `fs_paths.is_logical_extension_component`.

    - D7, deleting:
      - `_FilteredTreePageMemo`;
      - filtered and grouped paging, and grouped page assembly;
      - `grouped_tree_admission`;
      - the contract’s continuation fields for those kinds;
      - the perturbed provider’s page cutting for those kinds.

      `max_rows` stops being a page bound for these kinds.

    - A kept folder row describes the selection only.
      Its `mtime_ns` is the newest kept file’s, and its `unignored_*` fields are `None`.

    - Delete `InventoryFilter.type_families` and `valid_until_ns`.
  - **Ports from:**
    - 4l `13d12fbdf`: the contract, `fs_paths.py`, and Python provider hunks;
    - 4n `28b3b7a44`: the contract and Python provider hunks, without
      `first_filtered_page`;
    - [`stack-simplify/PLAN.md`](../../reviews/evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
      Step 5 (N3);
    - audit, Semantics That Should Change.
  - **Risk:** medium. It deletes code on the tree path, and grouped trees stop queuing
    behind one admission lock.
    Users see no change, except that a filtered tree can no longer answer
    `inventory_version_moved`. Before deleting the paging, use `grep` to confirm that no
    route or command returns a filtered-tree continuation to a client.
  - **Verification:**
    - `/api/tree`, grouped-tree, and `--walk` goldens are byte-identical;
    - a filtered tree with more rows than the old page answers whole at one version;
    - a structural test that the Python provider reads `rejects_symlinks` and holds no
      copy of the rule;
    - conformance passes.

- [ ] **1.4 Conformance asserts semantics and bounds** (`mb-9r1i`; about +900 / −190)
  - **Scope:**
    - Python-exact values move to `tests/test_python_inventory_provider.py`. The
      registry asserts semantics, in its plain, renamed, and split-batch wrappings.
    - A catalog page is complete or final.
    - A tree page answered under `max_work` returns at most `max_work + 1` rows.
    - The budget edge accepts both outcomes.
      Python’s `>=` is pinned in the Python tests, and `mb-8lc3` stays open.
    - A catalog size filter reads apparent size.
  - **Ports from:**
    - #508 (`3d64edd0d`, `faecdb134`, `1b4f60022`), less the filtered and grouped paging
      cases that 1.3 removes;
    - the test hunk of 4g `2be78a023`.
  - **Fixes from review:** #508 A2 to A4.
  - **Risk:** low. Tests and docstrings only.
  - **Verification:** #508’s probes:
    - a wrapper that shortens catalog pages fails;
    - a provider that ignores `max_work` on tree pages fails;
    - the Python provider passes in every wrapping.

- [ ] **1.5 A moved version answers a typed 503, and the live stream resyncs**
  (`mb-rriz`; about +450)
  - **Scope:**
    - `inventory_moved.py`, holding the outcome code, the reader sentence, and the hint.
    - One app-level handler for `InventoryContractError`. `VersionUnavailableError` maps
      to `inventory_version_moved`, with `Retry-After`. `InventoryClosedError` maps to
      `inventory_unavailable`, with no hint.
      `QueryWorkLimitError` keeps its own handler.
    - The folder envelope of `/api/file` passes inventory errors to that handler.
    - A change the bus cannot read again resyncs its connections with the code, and the
      relay keeps running.
      On `main` it logs “events bus relay crashed” and backs off
      (`events_route.py:463-465`).
    - The golden `cli-api-inventory-moved.txt`, parity rows, and the `/api/events`
      exemption reason.
  - **Ports from:**
    - #520 `af6e25555` (R31);
    - #976 `8e908a8cb` and `ba9361205`, without the provider-failed code, the failed
      root, `reprobe_in_s`, and identity-drift recovery.
  - **Risk:** low to medium.
    A path Python can reach changes from 500 to 503: assembly that exhausts
    `_MAX_ASSEMBLY_ATTEMPTS` while discovery moves the version.
    The browser is unchanged and still treats any non-OK answer as a failure.
  - **Verification:**
    - a test that every `InventoryContractError` subclass reaches a handler;
    - one test case per outcome;
    - the golden;
    - with 1.2’s fault seams: before, a relay `VersionUnavailableError` logs a crash and
      backs off; after, the resync is immediate and nothing is logged.

- [ ] **1.6 Typed watch words, and the stream says when nothing observes** (`mb-l3i5`;
  about +350)
  - **Scope:**
    - `WatchMode` (`native`, `polling`, `none`) and `WatchState` (`off`, `starting`,
      `running`, `failed`). Invalid combinations are refused, and a provider’s own words
      go only in `watch_reason`.
    - `/api/capabilities` stops comparing strings.
    - `events.stream` is `off`, with a reason, whenever the observer is off or has
      failed.
  - **Ports from:**
    - #984 `caef8abed` (`mb-mjfu`);
    - the `events_route.py` hunk of #986 `a233f1aa7`, rewritten against the typed
      diagnostics instead of 4g’s `IndexObserver`.
  - **Risk:** low to medium.
    The wire change on `/api/capabilities` gets a changelog fragment.
  - **Verification:**
    - the capabilities golden and its parity row;
    - the events-route invariants from #986;
    - a structural test that no host module compares watch strings.

- [ ] **1.7 The Python watcher survives ordinary races and announces a refused watch**
  (`mb-20xs`; about +400)
  - **Scope:**
    - `_hidden_from_stat` treats `ENOENT`, `ENOTDIR`, `ELOOP`, `EACCES`, and `EPERM`
      from a path’s own `lstat` as absent.
      On `main`, `_refresh_path` catches only `FileNotFoundError`
      (`python_inventory.py:2844-2845`).
    - Python 3.12’s link-loop `RuntimeError` is handled where paths are resolved.
    - A change to a symbolic link names the link.
    - A directory’s descendants are removed before a leaf is applied over it (the
      should-fix 4 of the 4h review, a defect on `main`).
    - An unreadable directory that refuses the recursive watch ends observation,
      announced: the watcher reports `failed` with a reason and a `permission` issue
      naming the path, with no traceback.
  - **Ports from:** #986 `a233f1aa7`: the race and link hunks of `watch_backends.py` and
    `python_inventory.py`, and the kind-swap conformance case.
    4h’s planning walk (`_unreadable_directories`, `_plan_around_unreadable`) is left
    out.
  - **Risk:** low. The healthy path is unchanged.
  - **Verification:**
    - the kind-swap conformance case in every wrapping;
    - the end-to-end B3 repro: `/api/capabilities` says `off`, and an issue names the
      unreadable directory;
    - the directory-replaced-by-a-file repro from
      [`fable-d/REVIEW.md`](../../reviews/evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md);
    - permission cases staged by `tests/mode_denials.make_unreadable`, which run as
      root.

- [ ] **1.8 A rule for a directory’s contents does not ignore the directory**
  (`mb-4lwv`; about +120)
  - **Scope:**
    - `HierarchicalGitIgnore` decides a directory from rules that match the directory
      itself, as `git status` and `git ls-files` do.
      So `gen/**` ignores what is inside `gen`, and `!gen/keep` re-includes.
    - Today `_matches` checks `gen/` (`ignore_filter.py:128-157`), and pathspec matches
      `gen/` against `gen/**`.
    - The rule must be decided per pattern: a directory-only rule (`build/`) still
      matches the directory.
    - The oracle in `tests/test_gitignore_hierarchical.py` queries `dir/` to
      `git check-ignore` (`:137`), which also matches `gen/` against `gen/**`. It moves
      to `git status --porcelain --ignored=matching --untracked-files=all` for
      directories, and its pattern set gains `x/**` and negations.
  - **Ports from:** new.
    The finding is item 4 of
    [`reviews/fdu-221-author-summary.md`](../../reviews/evidence/fdu-integration-2026-11-30/reviews/fdu-221-author-summary.md).
    4g recorded it as fdu’s difference, with the reason reversed (`44c8d21e3`).
  - **Risk:** low to medium.
    Ignore verdicts drive admission, totals, Recent, and the catalog’s default.
    The change is limited to contents rules.
    Users see it: a re-included file appears, and the folder reads as not ignored.
    It gets a changelog fragment.
  - **Verification:**
    - the retrospective’s probe becomes a test: git and the provider agree on `gen`,
      `gen/keep`, and `src/gen/keep`;
    - the randomized oracle passes;
    - walk goldens are unchanged.

- [ ] **1.9 Vendor fdu at `vendor/fdu`** (`mb-wedi`; about +430)
  - **Scope:**
    - fdu’s repository becomes a Git submodule at `vendor/fdu`, pinned to the commit of
      its `v0.6.0` tag. It is a source reference for reading the engine, preparing
      upstream fixes, and trying an fdu build; nothing builds, imports, installs, or
      ships it, and a clone or CI checkout without submodules works unchanged.
    - `.gitmodules` makes it shallow and keeps Metabrowser’s own fetches from reaching
      fdu.
    - Every tool that walks the tree leaves `vendor/` out, so initializing it changes no
      verdict: Flowmark, the sdist and its distribution check, bare Ruff and codespell
      runs, the public-hygiene scan, and the lint and filename checks’ fallbacks outside
      Git.
    - A pin test, `tests/test_vendored_source.py`, holds the recorded gitlink to the
      commit and, where the submodule is initialized, checks that the tag names the
      release in that commit’s own manifest.
      It also checks each tool’s exclusion against every path `.gitmodules` declares.
    - `docs/development.md` says how to initialize, use, and move it, and
      `SUPPLY-CHAIN-SECURITY.md` records it.
  - **Ports from:** branch `claude/mb-groundwork-vendor-fdu`, which carries 4j
    `636a95383` reworked on `main`.
  - **Not in scope:** the tie between the pin and `FDU_VERSION`, which needs the `fdu`
    extra and arrives with 4.5.
  - **Risk:** low. Nothing builds or ships the submodule, and every tree walk excludes
    it.
  - **Verification:**
    - the pin test, with and without the submodule initialized;
    - `make verify` with the submodule initialized gives the same verdicts as without;
    - the sdist contains no `vendor/` and no `.gitmodules`.

### Phase 2: fdu Core Improvements

**The stack.** One formal stack on jlevy/fdu, in priority and safety order.
Each layer leaves fdu’s output identical, except two that are strictly better: 2.1 reads
schema 5 and reports a refused watch at its path, and 2.3 answers more reports and
reports truer work.

- [ ] **2.1 Registry schema 5, and a refused watch names its path and keeps the OS
  error.** Open and reviewed.
  - **Scope:**
    - `chroma_ratio` is checked by shape, not retained, and kept outside the
      fingerprint.
    - `watch::notify_error` keeps notify’s `io::Error` and its path.
  - **Ports from:** jlevy/fdu#218 at `5cb5e96b`.
  - **Risk:** low.
  - **Verification:**
    - `make check` run without `CAP_DAC_OVERRIDE` and `CAP_DAC_READ_SEARCH`, with no
      permission skips (passed at `68a88979`);
    - CI on Linux, macOS, and Windows;
    - Python’s `FilesystemError.errno` is 13 at the refused path.

- [ ] **2.2 Per-row read cost: select before materializing, and classify without
  allocating.** In progress.
  - **Scope:**
    - **A1.** `flat_projection` and `aggregate_projection` build a candidate from the
      key and the retained facts, admit it, and build rows only for admitted entries.
    - **A2.** `classify.rs` shares registry strings, memoized by extension id and exact
      name, and makes one sized allocation for the native path.
  - **Ports from:**
    [`fdu-perf/prototypes/fdu-v0.6.0-perf-prototype.patch`](../../reviews/evidence/fdu-integration-2026-11-30/fdu-perf/prototypes/fdu-v0.6.0-perf-prototype.patch).
    It holds A1 in about 40 lines; for A2 it holds only a bound behind `FDU_PERF_FAST`,
    so A2 needs a real implementation.
  - **Risk:** low for A1, which leaves `Work` and rows unchanged.
    Low to medium for A2, which touches classification identity.
  - **Verification:**
    - opened-root goldens unchanged;
    - classification corpora identical;
    - allocation counts at 50k against the performance report’s A1 and A2 rows.

- [ ] **2.3 Charge report work as performed.** In progress.
  - **Scope:**
    - `report_work` (`read.rs:370-401`) charges each view a full pass on top of the
      walks. It should charge the selection walk once, and the shaping by the rows it
      shapes.
    - `rows_visited` should report the rows examined.
    - A predicted refusal (`read.rs:298-303`) should report 0 rows visited, not
      `max_work`.
    - `MAX_PAGE_WORK` is unchanged.
  - **Ports from:** new.
    The standalone review of #221 (Work Ceiling), the review’s Claim 2, and the native
    layers’ correction 6 describe it.
  - **Risk:** medium. It changes when reports answer `LimitResult`, and the `Work`
    figures the goldens pin.
  - **Verification:**
    - goldens regenerated and read line by line;
    - a test that a report over a root answers within `MAX_PAGE_WORK` wherever one walk
      fits;
    - the 500,521-entry root (review probe `r06`) answers the filtered and Recent
      mappings instead of `limit`.

- [ ] **2.4 A columnar accessor for opened reads (A8).** In progress.
  - **Scope:** an additive fdu-py accessor that returns `Flat` pages as columns of
    native values, with no per-row dict or dataclass.
  - **Ports from:** `read_flat_columns` in the performance prototype’s wheel.
  - **Risk:** low, since it is additive.
    Its name and shape need the maintainer’s review.
  - **Verification:**
    - the records equal the dict path’s on every corpus;
    - the repeated-catalog stage timings from the performance report.

- [ ] **2.5 Selected report walks cost what `ages` costs (A7, U7).** In progress.
  - **Scope:**
    - Walk `portable_entries` once, with no path rebuilt for each entry.
    - Make `Pattern::matches` stop allocating.
    - Read `controls_known_in` once per directory.
    - `ignored=exclude` reads the maintained `unignored` partition.
    - `recent` stops sorting every file.
    - A candidate with no API change: one selection walk shared among a read’s report
      projections. This is the general form of U11.
  - **Ports from:** the callgrind root causes in the performance report (A7).
  - **Risk:** medium. A larger change on the read path, with identical output.
  - **Verification:**
    - report goldens unchanged;
    - instructions per entry by callgrind for each view, against the A7 table.

- [ ] **2.6 Memory: fit the arena, slim the slot, and share strings (A6, A5, A4).** In
  progress.
  - **Scope:**
    - **A6.** `shrink_to`, with headroom, when coverage completes and when a detached
      build returns.
    - **A5.** A `u32` parent and revisions, and a boxed name.
    - **A4.** One shared string per name and per path, so `PortablePath` holds an
      `Arc<str>`, or child maps are keyed by `EntryId`.
  - **Ports from:** the memory scaffolding (`examples/mb_probe.rs`) in the performance
    prototype; the performance report, A4 to A6.
  - **Risk:** medium. Storage layout changes, with identical output.
  - **Verification:**
    - live heap bytes per entry at 50k and 300k, opened and detached, against the Memory
      Evidence table;
    - every golden unchanged.

- [ ] **2.7 Serve the maintained indexes, or stop maintaining them (A3, U5).** In
  progress.
  - **Scope:**
    - `recent` reads `recent_files` for `limit` rows.
    - `types`, `families`, and groups read the semantic tallies.
    - Windows and age counts read a range.
    - `ignored=` reads the partition.
    - Whatever no read uses stops being maintained.
      This is the remainder of `fdu-a0cf`.
  - **Ports from:** the performance report, A3; audit, U5.
  - **Risk:** medium. Read paths change with identical output.
  - **Verification:**
    - report goldens unchanged;
    - `Work` reports maintained work;
    - commit cost and heap measured before and after.

- [ ] **2.8 Reports stop holding the index lock for a whole walk.** In progress, with a
  design document first.
  - **Scope:** the design document compares four approaches, judged by commit latency
    under a looping report, memory, and the one-read-one-version invariant:
    - an immutable snapshot per read;
    - chunked walks that check the version;
    - copy-on-write subtrees;
    - maintained indexes, which make the walk short.

    The pull request implements the chosen design and amends the lock note at
    `index.rs:29-30`.

  - **Ports from:** new.
    See the review’s Claim 2 and the native layers’ Lock Hold.

  - **Risk:** high. It changes concurrency.

  - **Verification:**
    - the blocking probes, the audit review’s `r07` and the native layers’ lock probe
      ([`fdu-audit-review/REVIEW.md`](../../reviews/evidence/fdu-integration-2026-11-30/fdu-audit-review/REVIEW.md),
      Claim 2;
      [`native-layers-status.md`](../../reviews/evidence/fdu-integration-2026-11-30/native-layers-status.md),
      Lock Hold; the scripts are not committed): the p95 of commits and `Lookup`s behind
      a looping report at 51k and 301k;
    - every projection of a read still answers at one clock;
    - an unpinned read still never raises `VersionUnavailable`.

- [ ] **2.9 Packaging, as its own pull request outside the stack.** It changes no engine
  code, so it can land at any time.
  Both items come from the
  [install-cost report](../../reviews/evidence/fdu-integration-2026-11-30/install-cost.md)
  (Risks 1 and 2; Recommendations 3 and 4):
  - [ ] The sdist builds on every stable Rust: the published manifests stop denying
    warnings, which CI enforces instead, the two deprecated `fetch_update` calls are
    replaced or allowed, and CI builds the sdist on the latest stable and beta.
  - [ ] musllinux (x86-64 and arm64) and `win_arm64` wheels are published.

### Phase 3: fdu Semantics and Observation

**The stack.** One formal stack on jlevy/fdu, after Phase 2. Changes are additive, or
opt-in where default output would change.

- [ ] **3.1 One selection vocabulary and one row identity (U1).** In progress.
  - **Scope:**
    - `ReportRequest` takes `EntrySelection`.
    - Report file rows and tree nodes carry `portable_path` and `NameClassification`.
    - `Selection.since` and `before` accept integer nanoseconds.
      0.6.0 is already exact through the `@seconds.nanoseconds` string, so this is an
      ergonomic form, not a fix.
  - **Risk:** medium. It is an API addition across core and Python.
  - **Verification:**
    - a path from a report row passes back into `Lookup` unchanged;
    - one-component extensions that the registry matches whole (`.qqq`, `.o`) select
      exactly through `logical_extensions`.

- [ ] **3.2 Select by classification (U2).** In progress.
  - **Scope:** `EntrySelection.kind_ids`, `family_ids`, and `group_ids`, with `--type`
    and `--family` on the command line.
  - **Risk:** low. Additive.
  - **Verification:** type-group filters equal the Python provider’s. Today 18 of 18 are
    unmappable (review, Claim 1).

- [ ] **3.3 The tree view accounts for symlinks (U3).** In progress.
  - **Scope:** a tree node lists symlink leaves when `kinds` admits them, and counts
    them as an omission otherwise.
  - **Risk:** medium. With the default `kinds` this changes fdu’s main view, so it is
    opt-in or versioned (review, Claim 5).
  - **Verification:**
    - `kinds=(symlink,)` selects links;
    - a folder holding only links is not silently childless;
    - default goldens are unchanged unless versioned.

- [ ] **3.4 Watch around a directory the backend cannot register.** Reworked.
  - **Scope:** a `watch::WatchPlan` on inotify, for scopes that follow no link.
    `Watcher::for_scope` follows a link only where the scope does, and fdu registers
    every arriving directory itself.
  - **Ports from:** jlevy/fdu#219 at `240138da`.
  - **Risk:** medium. It changes observation behaviour, and it needs a second standalone
    review of the rework before merge.
  - **Verification:**
    - the reviewer’s probes A, Ashallow, Aroot, B, C4, and C5 run again;
    - the fdu-core suite runs without the DAC capabilities;
    - clippy passes on Linux, Windows, and macOS.

- [ ] **3.5 Retire an observation gap once its scope is read again.** Open.
  - **Scope:** a reconciliation retires a gap at or below its path that was retained
    before the pass began.
  - **Ports from:** jlevy/fdu#220 at `1b14e5f1`.
  - **Risk:** low to medium.
    One golden changes.
  - **Verification:**
    - the golden is read line by line;
    - the end-to-end B1 repro: the gap clears after its relist, and the `invalidate`
      record stays in the stream.

- [ ] **3.6 Leaf counts in `RollUpSummary` (U8).** Planned.
  - **Scope:** `links` and `others` beside `files` and `dirs`, per partition.
  - **Risk:** low. Additive, using the same ancestor merge as `files`.
  - **Verification:** “is this folder empty” is answered from the summary, with no
    `Tree` probe.

- [ ] **3.7 Bounded journal polls (A9).** Planned.
  - **Scope:** an additive `max_commits` and an impact-only detail level on
    `ChangeRequest`.
  - **Risk:** low.
  - **Verification:**
    - the cost of decoding discovery-follow polls at 50k and 300k;
    - `changes` stay complete when `all_dirty` is set
      ([`4i-design/DESIGN.md`](../../reviews/evidence/fdu-integration-2026-11-30/4i-design/DESIGN.md),
      Section 1).

- [ ] **3.8 Continuations that resume by position (U9).** Design first.
  - **Scope:** `Continue{…, on_moved: fail | resume}`, defaulting to `fail`. A resumed
    page reports the version it read.
    This contradicts a stated rule of fdu’s plan (“a later page fails with a typed
    stale-version result”), so the plan is amended before any code.
  - **Risk:** medium.
  - **Verification:** `Flat` and `Tree` chains complete under a committing writer.
    Today pinned `Flat` chains fail at 5 appends a second
    ([`4i-design/DESIGN.md`](../../reviews/evidence/fdu-integration-2026-11-30/4i-design/DESIGN.md)).

**Proposals outside the phases:**

- **Need maintainer design:**
  - U4 and U10, classifier-key tallies and the dominant key.
    The key cardinality is unbounded, and fdu’s plan gates new maintained structures on
    measurement.
  - The budgeted rollup tree (G3).
  - `fdu-eru0`, registering watches from the listed directories.
- **Candidates after this phase:**
  - U6, subtree scope, which follows U1’s vocabulary.
  - A report row that names its ignored ancestors.
    It removes Recent’s second read, which U1 does not.
  - Relisting on macOS a directory that has been made readable.

### Phase 4: Native-First Integration (Deferred)

**The stack.** One formal stack in Metabrowser, started once the fdu release carrying
Phases 2 and 3 exists.
It is planned here only in outline.

- [ ] **4.1 Measurement tools:** the discovery record, `bench_engine.py`, and
  `inventory_digest.py`. Ports #503, with its review’s A2 to A7, and `b5851accb`.

- [ ] **4.2 Refresh reads its own writes (R27).** Ports #518, with its A2 and A3 fixed.
  D8’s hold comes only with a measurement under fdu.

- [ ] **4.3 The neutral lane and the host fixes it found.** These include catalog
  assembly across pages, and observer and discovery-time conformance.
  Ports #984 (`97bf3e9a0`, `39945f893`, `772306ed0`).

- [ ] **4.4 Recovery as D14 decided.** This means:
  - a reopen cap counted per root;
  - bounded opens and closes;
  - a panic on the read path starts recovery;
  - no command starts on a failed handle;
  - the failed root answers `inventory_unavailable` with no hint;
  - `inventory_provider_failed` for a read during recovery.

  Ports #519 (`cc7787842`, `3f7916524`), the correctness half of #975 (`77abd61df`,
  `df98b817c`), and #520 `c8ca72982`.

- [ ] **4.5 Provider selection and the pinned source.** `InventoryProvider.FDU`, the
  `--inventory-provider` flag, the variable, `provider_availability` with its install
  step, one doctor line, and the `fdu` extra, whose pin the test ties to the
  `vendor/fdu` tag that 1.9 records.
  Ports #982, trimmed.
  - [ ] An installed-wheel smoke test with `[fdu]`: install the built wheel with the
    extra, run `metab --doctor`, and answer one `--api` request with fdu selected.
  - [ ] `--no-build-package fdu` in the documented install command and in the provider
    remedy, once its persistence across `uv tool upgrade` is checked.

- [ ] **4.6 The native-first adapter.**
  - **Native:** `entry`, `directory`, `catalog`, `diagnostics`, `recent`,
    `filtered_tree`, and `grouped_tree`, using U1 to U3.
  - **Typed unsupported:** `navigation`, until U4; and `rollup`, until U4, U6, U10, and
    G3.
  - **Shape:** one pool, no retry loop, and an import-ownership test.
  - **With it:** the fdu lane, the digest differential, the CI job, and the engine
    document, which states the known limits.
  - **Ports:** the native core of #985, 4l `13d12fbdf`, 4n `28b3b7a44`, and the fdu half
    of #986. Composition, the ceiling fallback, and the image are left out.

- [ ] **4.7 The browser asks once more.** `fetchInventory` retries once after a short
  `Retry-After`, then shows the 503’s sentence, with one DOM behaviour test.
  This replaces #981.

**Later stacks** add one layer per fdu change.
Each bumps `vendor/fdu`, makes one kind native, and removes its expected difference:

- navigation, after U4;
- rollup, after U4, U6, U10, and G3, with D22 decided;
- Recent in one read, after rows name their ignored ancestors.

**Default-flip gates.** Each must be met before fdu becomes the default:

1. Conformance passes on Linux and macOS with an empty expected-difference list.
2. Digests are equal on every differential corpus.
3. Every kind is native.
4. Churn reads, catalogs included, complete at Python’s rate.
5. macOS is validated (`mb-6xfh`), with a macOS CI tier.
6. A paired campaign (`mb-wb7e`) is no worse than Python.
7. Settled memory is at most Python’s.
8. Observation degrades honestly where fdu cannot watch, remote filesystems included.
9. D14 is exercised against a real fdu fault.
10. 2.3, 2.5, 2.7, and 2.8 have landed, so native reads neither refuse the default
    discovery budget nor stall commits.

## Testing Strategy

**Metabrowser:**

- `make verify` passes on every layer.
- Goldens stay byte-identical, except those a layer names.
- Conformance runs the Python provider in the plain, renamed, and split-batch wrappings
  that 1.2 adds.
- Each review finding a layer absorbs gets the probe that found it, as a test that fails
  before the fix.
- Structural checks guard the mechanisms:
  - one symlink rule (1.3);
  - every contract error has a handler (1.5);
  - no host string compares a watch word (1.6).
- Ignore verdicts are checked against `git status`, not against `git check-ignore` with
  a trailing slash (1.8).
- Permission cases use `tests/mode_denials.make_unreadable`, so they also run as root.

**fdu:**

- `make check` runs without the DAC capabilities, and CI runs on Linux, macOS, and
  Windows.
- An identical-output layer is proven two ways: by unchanged goldens, and by a
  differential against the previous build over the performance corpora (51k and 301k
  entries, with a `.gitignore`).
- A performance claim rests on counts, not wall time: allocations, callgrind
  instructions, and live heap bytes.
  Timings moved up to 2 times under load in the performance runs (performance report,
  Limits).
- The read guard is proven with the blocking probes.

**Across the two repositories (Phase 4):** Metabrowser’s fdu lane runs against
`vendor/fdu`, so each fdu change is proven from the consumer’s side before its release.

## Rollout Plan

1. **Archive.**
   - Tag each head `archive/fdu-swap/<layer>`: #498 to #986, and 4i, 4j, 4k, 4l, and 4n.
     Use the heads in the retrospective’s table.
   - When each replacement opens, close the earlier draft with “Superseded by #N; head
     preserved at tag …”, citing the commit.
   - Force-push no branch that has an open pull request.
   - Tag #498’s head `record/fdu-provider-spike-2026-11-17` (`85af074b3`). The spike’s
     README cites that tag for its code and evidence, which 1.1 leaves out of the tree.
2. **Phase 1.**
   - Create the stack with `tbd shortcut stacked-prs` (`github-stacked-prs` is granted),
     and each pull request with `tbd shortcut create-or-update-pr-simple`.
   - Merge bottom-up by `main`’s state, as `AGENTS.md` Git requires, and never arm
     auto-merge.
   - 1.5 to 1.8 carry changelog fragments; 1.1 to 1.4 and 1.9 change nothing a user
     sees.
   - The macOS app’s contract is unchanged, so `MetabRequirement.minimumRelease` stays.
3. **Phases 2 and 3.**
   - Formal stacks on jlevy/fdu.
   - A release after each phase.
     Each is a minor version, because 2.1 and 2.4, and most of Phase 3, add surface.
4. **Phase 4.**
   - fdu stays experimental and off by default until the gates are met.
   - An `auto` choice is considered only at the flip.
5. **Linear.** Each bead sits under the fdu-swap epic (`mb-r75q`), each pull request is
   recorded on it, and the epic stays `in_progress`.

## Open Questions

Each question carries a recommendation.

1. **Native or typed unsupported, with no composition?** Yes.
   D12 as #507 recorded it.
2. **Does a failed root stay failed until it is replaced or the server restarts, with no
   re-probe schedule?** Yes.
   That is D14’s wording, and no failure has been measured that a schedule would tune.
3. **Select the provider by flag or variable only, and add `config.yml` with the macOS
   app’s preference (`mb-e9uw`)?** Yes.
4. **Cite the spike’s code and evidence by a tag, not in the tree?** Yes.
   Keep its README with a dated correction.
5. **Should the browser ask once more, then show the 503’s sentence?** Yes, in 4.7.
   Until then the browser’s generic failure is unchanged.
6. **The budget edge (`mb-8lc3`).** Adopt fdu’s rule, that discovery stops only when a
   file was refused, and change the Python provider and its pinned test together.
   Until it is decided, conformance accepts both outcomes (1.4).
7. **Ignore semantics for `dir/**`.** Adopt git’s, in 1.8.
8. **Ignore scope outside a Git repository (D2).** Python applies no `.gitignore`, and
   fdu applies every one below the root.
   Decide before 4.6.
9. **The Python watcher around unreadable directories (4h’s planning walk).** Ship 1.7’s
   announced refusal now.
   Build the plan only bounded, inside the root, and falling back to the refusal, or
   wait for a listed-directories design like `fdu-eru0`.
10. **The maintainer’s design questions for fdu:**
    - U4 and U10, and their key cardinality;
    - the budgeted rollup tree and D22;
    - `fdu-eru0`;
    - U3’s default output;
    - U9 against the plan’s stale-page rule;
    - the read guard’s approach (2.8);
    - whether the ceiling should rise beyond the accounting fix.
11. **D8’s reconciling hold.** Measure it under fdu in 4.2, or drop it.
12. **fdu release cadence.** Release after each phase, as recommended under Rollout
    Plan, or once after Phase 3.

## References

- [fdu Integration Retrospective](../../reviews/review-2026-11-30-fdu-integration-retrospective.md):
  verdicts, insights, skipped workarounds, and evidence.
- [Inventory Provider Refactor and fdu Adoption](plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md):
  the plan this one continues.
- [Inventory Provider Contract](../../architecture/arch-inventory-provider.md), where
  the decisions table lives.
- [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215), Metabrowser’s proposal to
  fdu.
- [jlevy/fdu#218](https://github.com/jlevy/fdu/pull/218),
  [#219](https://github.com/jlevy/fdu/pull/219), and
  [#220](https://github.com/jlevy/fdu/pull/220).
- The workspace evidence, listed in the retrospective under Scope and Method.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
