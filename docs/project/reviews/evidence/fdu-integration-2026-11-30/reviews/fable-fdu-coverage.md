# Fable review: fdu feature coverage and migration risk (2026-11-30)

Revisions: Metabrowser main 11e0d62e3; stack tip b56afdc0c; fdu 9d6dba3 (2026-11-25).
Tags: [C] code, [X] executed against published fdu==0.6.0 wheel (Linux), [R] reported by
the 2026-11-17 research, [I] inferred.
Probe scripts: scratchpad/scripts/probe1-7.py (unreadable-dir probes used setpriv
dropping dac_override/dac_read_search).

## Bottom line

1. No gap has closed. fdu main is source-identical (crates/*/src, crates/fdu-py/python)
   to the revision the research ran against (git diff --stat 4450be7 9d6dba3: 12 files,
   docs/tooling only). Version 0.6.0, Unreleased empty; PyPI latest 0.6.0 (2026-11-12).
   [X]
2. Upstream idle: jlevy/fdu#215 open, zero comments, no linked PRs.
   Opened-root commits by month: Aug 23, Sep 122, Oct 8, Nov 12 (incidental).
   [X]
3. fdu does not provide every feature today: 3 of 9 query kinds native (entry,
   directory, catalog; diagnostics adapter-composable); refuses Metabrowser’s shipped
   registry at open; cannot complete a multi-page read while its version moves; main
   moved since the research (dense Treemap rollup 2026-11-23) in ways no F-item covers.
4. Boundary and direction hold; the critical path is entirely upstream fdu work with no
   activity, plus the unmerged groundwork stack.

## 1. Coverage matrix (fdu today)

- Open/progressive discovery/lifecycle/state: Yes (opened.py:1456-1508). F15, F3 edges.
- Entry lookup: Partial.
  ≤16 projections/read (engine_contract.rs:769); no empty fact; unknown under unreadable
  dir. F5, F6.
- Directory listing/paging: Partial.
  Order matches; 4,096 rows/page (:771); soft work budget; continuations die on any
  version move. D6, D11, F26/D13.
- Filtered tree (ext/filename/family/recency/size): No (engine_contract.rs:941-999).
  F13, F8.
- Grouped tree: No. F13.
- Directory scalar totals: Yes (index.rs:208-233). F6 for totals during discovery/with
  holes.
- Rollup node tree (/api/rollup Overview, Treemap): No (scalars only).
  F10, F12, D22 + untracked main changes.
- Navigation tallies: No natively; partial via Report (full pass each, raw-level
  extensions, nine fixed age bands).
  F10, F11.
- Recent files: No natively; partial via Report (full pass, native paths, no ignored
  demotion); maintained recent_files index (index.rs:837,:4357) has no reader.
  F9, F8; gitignored_directories needs batched ancestor lookups (F5).
- Catalog: Partial. Flat+EntrySelection+Aggregate (read.rs:741-865); host asks
  500,000-row pages (events_route.py:1430) so adapter must chain 4,096-row pages at one
  version; 12-15 µs/row.
  F8, F14, F26, D11.
- Classification: semantics yes (153/153 corpus [R]); open with shipped registry NO:
  `line 95: unknown family field "chroma_ratio"` [X]; schemas 3,4 only
  (file_rollup_manifest.rs:31,:198), hue required (:224). F1/D9, mb-uem0, F19.
- .gitignore: Partial.
  Rules above opened root not read (git ignores sub/y.log, fdu does not) [X]; live
  .gitignore edits observed and reclassify [X] (Python does not).
  D2/F21, D3/R7 mb-s0v3, R8 mb-8u6t.
- Hidden files: Yes for scope (admission.rs:19-52); Linux watch registration ignores
  scope (403 dirs registered vs 156 in scope).
  F15.
- Symlinks/special: Yes (leaf, never followed, outside totals).
  F6 for empty.
- Unreadable dirs: Partial.
  Unobserved: ready, coverage partial/inaccessible, one permission issue, lookups below
  unknown; host then shows “scanning” forever (events_route.py:984-998). Observed open
  worse (section 2). D1/R6 mb-kde1, F6, F3.
- Discovery budget: fdu stops only when a file would exceed it (index.rs:2939): 3 files
  under max_files=3 is ready/complete; stack pins the opposite
  (tests/test_inventory_provider_contract.py:1509-1560). mb-8lc3, D17.
- Paging/bounds: refused past 16 projections, 4,096 rows, 1,000,000 work, 64 priority
  paths, 1,024 refresh paths; no bound constants exported to Python.
  D11, F24, R5 mb-rs6c.
- Version pins: exact pins, tip-only retention (read.rs:42-48,:133-137); refresh of a
  changed file = 3 commits, unchanged = 2. F26/D13, F22, D8, R31.
- Live watch: notify recursive (watch.rs:46,:251-265), create arrives in 51 ms; no
  polling backend, no fs-type check, observer failure → failed (opened.rs:578-586). F3,
  F20, F28, D4, D5, D21, mb-pn95, mb-dwo6.
- Change stream: clocked journal, poll returns every retained commit
  (journal.rs:64-160); 256-path cap (engine_contract.rs:1696); removing a 300-entry dir
  = one all-dirty commit.
  F7, D20, D8, mb-l2eh.
- Refresh/prioritize: yes/partial (prioritize no depth, opened.rs:317). F27, F4.
- Close/cancel: yes; one blocked poll not cancellable (journal.rs:135). F25.
- Git inputs: in-tree .gitignore only; neither side reads .git/info/exclude or global
  excludes; git pins bypass the provider (coordinator.py:333-362).
- Diagnostics: partial (≤64 issues); no boundary metrics/watch vocabulary/engine logs.
  R4 mb-mjfu.
- Native failure isolation: panic is BaseException and poisons the root
  (opened.py:1434-1448); no fault seam.
  D14, F18.
- macOS: Unknown, never validated; opened discovery uses portable read_dir reader off
  Linux/glibc (scan.rs:1671-1716); file held open for writing reported as of last close.
- Persistence/restart: No; opened route refuses any cache (execution.rs:478-487). Parity
  with Python today; mb-omhf expects it.
- Packaging: five cp312-abi3 wheels + sdist, no deps; no musl, free-threaded, Windows
  arm64.

F1-F28: none closed (27 open; F22, F23 never proposed).
F12’s requirement also changed on Metabrowser’s side.
F26: Flat continuation already stores a path position (read.rs:753-758,:793-803), only
the version check blocks it.

## 2. Untracked needs

1. Rollup changed (9ef234624, 12216586d, 2026-11-23): budgeted node tree, heaviest-first
   under shared node budget (inventory_rollup.py:425-478),
   ROLLUP_MAX_NODES/ROLLUP_MAX_DEPTH (settings.py), per-level entry counts all/visible
   (inventory_rollup.py:123-131), file rows as children, ignored=exclude and
   encoding=compact (contract.py:1138-1139; server.py:3603-3615). F12/D22 describe the
   old shape.
2. Ignore rules in a root not inside a Git repo: Python applies none (walker.py:93-110,
   tree.py:137-196); fdu applies every .gitignore below the root (2 of 3 files ignored).
   Changes unignored totals, Recent, catalog default, ignored=exclude for folders of
   repos (common in the macOS app).
3. Observed open fails outright on Linux when any directory under the root is
   unreadable, including hidden/pruned out-of-scope ones: FilesystemError EACCES. Spike
   ran as root so never saw it.
   Python degrades to a failed watch.
4. Discovering any directory with ≥~256 entries is an all-dirty commit → SSE resync +
   projection-cache clear (events_route.py:481-487, runtime.py:86-88).
5. Warm restart: opened route cold-only; only fdu’s fdu-wpa0 covers it.
6. macOS conformance in CI absent (mb-6xfh is one-off manual).
7. Git pins call build_rollup directly (git/content_routes.py:149); host shaping must be
   shared after R3.
8. Default-selection policy where no wheel exists (musl, free-threaded, older macOS).
9. WATCHFILES_FORCE_POLLING (watch_backends.py:195-199) has no fdu equivalent beyond
   F20. mb-8lc3: fdu implements the proposed rule, so fails the case the stack pins.

## 3. Risks

Semantic: ignored-set differences, budget edge, directories_indexed, aggregates withheld
until coverage completes (one unreadable dir → never totals); backslash ordering (F2);
partial/inaccessible reads as scanning forever; observer failure is failed; open can
fail EACCES/ENOSPC; poll mode refused; panic BaseException.
2-3 commits per refresh invalidates pins, ETag-keyed rollup bodies, activity tracker
candidate cache (active_tracker.py:160-180). Churn: any assembly longer than one
4,096-row page (SSE snapshot depth 20, catalog) fails while version moves, after 3
attempts; live-log tailing moves the version continuously.
Perf: ~12-18 µs/row at the seam; 500k-file catalog = seconds; memory equal to Python on
project-10 (159 vs 161 MB); single producer.
Platform: macOS primary and unmeasured (slow reader; fdu exp-126 6.5x one-shot wall
time); Docker/FUSE: fdu would go silently stale (F28). Packaging: fdu first-party,
exempt from cool-off (SUPPLY-CHAIN-SECURITY.md:34-45); needs table row with wheel
digests and exclude-newer-package entry; make install syncs groups not extras
(Makefile:40-44); CI runs 3.14t (ci.yml:104) which abi3 can’t serve, marker unknown; ~80
Rust crates invisible to Metabrowser audits.
Ownership: same owner, one maintainer; seven fdu releases 2026-09-25..11-12, none since;
fdu-py Alpha; fdu-a0cf, fdu-pokc, fdu-2xfp remaining.
Rollback: opened route writes nothing, Python stays in the build → selection flip, but
.env cannot carry the provider var (dotenv.py:94-102) and the macOS app drops it
(ChildEnvironment.swift:14-37). A flag the app uses is an app-contract change
(metab-contract.toml, golden, MetabRequirement.minimumRelease).

## 4. Research/plan status

Holds: boundary; three of nine kinds native; both open-time blockers; lifecycle fit;
method; packaging readiness; rule that adoption needs every kind native plus gates.
Stale: “17 of 22 conformance cases pass” (now 28 cases x 2 wrappers; fdu fails the
budget-edge case by construction); F12/D22 predate Treemap; D2 incomplete (no-repo
case); R21 done on main differently (re-reads on version move; under fdu’s finer
versions fires more often, each a full Flat scan); plan’s CHANGELOG rule; spike harness
reaches into _PythonInventoryStore privates, not re-run on main; spike ran as root; R15
could use the user config.yml (config_file.py); “thin adapter after fdu’s open-time
group releases” has no upstream motion — treat upstream work as the schedule.

## 5. Next steps ((a) default-off blocker, (b) default-on blocker)

1. MB: land groundwork stack after merge-up (mb-r75q). (a)(b)
2. fdu issue: decision on #215 (answer the twelve joint decisions or state opened-root
   work is paused). (a)(b)
3. fdu PR: F1 classification profile (optional presentation fields, schemas 3-5); only
   hard open-time blocker.
   (a)(b)
4. fdu issue: observed open EACCES on any unreadable dir; F3 acceptance case.
   (a) on non-root trees, (b)
5. MB PR: thin adapter mb-urh5 (factory entry, --inventory-provider, typed unsupported
   result, metabrowser[fdu] extra with exact pin + supply-chain row, Linux CI job on GIL
   builds), with adapter fallback: if observed open fails, reopen unobserved and report
   D5 degraded. This is (a).
6. MB PR: re-run spike on merged main as non-root against 28-case registry and both
   wrappers; replace “17 of 22”.
7. MB PR: record decisions in arch-inventory-provider.md: ignore scope without enclosing
   repo; Treemap rollup aggregate shape (amend D22); mb-8lc3 → “stop only when a file
   was refused”, change Python provider and pinned test together.
8. fdu issue: amend F12/D22 in #215 for the budgeted heaviest-first tree.
9. fdu PR: F26 resumable positions (Flat first), then MB D13 ledger mb-rs6c. (b); also
   needed for (a) to be usable under churn.
10. MB PR: R6 honest unreadable dirs in Python provider (mb-kde1).
11. fdu issue: discovery commits >256 entries go all-dirty.
12. MB: macOS validation (mb-6xfh) then macOS CI tier for provider conformance.
13. fdu: F24, F5, F6, F3.
14. fdu: native projections and cost: F10, F12 (amended), F9, F11, F13, F14, F15, F7,
    F8, F16 (bulk reader for macOS).
15. MB: R3 contract-owned aggregates with host shaping shared with Git pins (mb-gwlw,
    mb-nqgs); R8 git check-ignore oracle incl.
    subdirectory and no-repo (mb-8u6t); R4 mb-mjfu; R9 mb-qiv7.
16. fdu: adoption gates F2, F20 or F28 (mb-pvc4); F21 with D2.
17. MB: macOS app provider preference mb-e9uw via config.yml or flag, with app-contract
    and minimumRelease update.
18. MB: packaging policy (extra vs dependency, auto fallback where no wheel); run U3
    mb-wb7e or decouple walker loop and mb-omhf from fdu.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
