# Fable review: is the inventory backend safely swappable? (2026-11-30)

Tip reviewed: origin/claude/cool-edison-avg57h-3c-moved-version @ b56afdc0c; main @
11e0d62e3. Experiment scripts: scratchpad exp1_crashloop.py, exp2_app.py, exp3_live.py,
exp4_panic.py, exp5_hang.py (same directory as this file’s parent).

Verdict: seam is real; not yet safe to swap.
Blockers even for default-off fdu: recovery (3b) has no crash-loop budget, a permanent
invisible failed state, and a reopen that can hang shutdown; the retryable outcome (3c)
is honoured by CLI not browser, and the live SSE path treats it as a crash; selection is
one env var and an unknown value prints a traceback; conformance never runs a provider’s
own observer nor pins discovery-time semantics; multi-page assemblies assume retained
versions (D13).

## 1. Contract neutrality

Holds: only factory imports a concrete provider (factory.py:9;
tests/test_inventory_provider_ownership.py:33-44); main added no new walk/read site;
ETags carry engine session (server.py:3016, events_route.py:970,1241). Host still
depends on Python behaviour:
1. Watch strings compared: api_capabilities tests watch_mode in {"native","polling"} and
   watch_state=="running" (events_route.py:1446-1466) though contract.py:828-833 forbids
   it. mb-mjfu.
2. Browser wire models cross the seam (contract.py:95,1452-1463); main added
   RollupQuery.ignored and RollupQuery.encoding json|compact (main
   contract.py:1138-1139, python_inventory.py:2118-2119). compact is a provider
   obligation with no conformance case; D22/mb-gwlw don’t record it.
3. Pending aggregates unstated: host/browser read total_files is None as pending
   (server.py:2601,3375; events_route.py:1099; app.js:296,8146); no case reads an entry
   during discovery.
4. Presence ambiguity: Python answers unknown for any miss while coverage incomplete
   (python_inventory.py:2297-2299); bus turns an unknown dirty path into resync for
   every connection (events_route.py:462-467).
5. Assemblies assume retained versions: tree/grouped/catalog/SSE snapshot pin a version
   and restart ≤3 times with no backoff (tree_page_assembly.py:36,68-158;
   events_route.py:1283-1340). D13/mb-rs6c.
6. Python-shaped tuning: catalog/activity ask budget.max_files rows in one page
   (events_route.py:1276-1283); /api/tree polls 5 ms cold (server.py:2575-2582); one
   grouped tree at a time (runtime.py:82-91).
7. Only VersionUnavailableError and ProviderFailureError mapped (server.py:5285-5291);
   InventoryConsistencyError, InventoryPublicationError, InventoryClosedError,
   untranslated panic → 500.
8. Bypasses: metab --walk text/stream call the Python walker (mb-iyu7);
   _folder_not_indexed uses the default allowlist.
   Inferred: fdu goes all-dirty past 256 paths; host answers all_dirty with a resync for
   every connection (events_route.py:432-439).

## 2. Selection and rollout

Today: METABROWSER_INVENTORY_PROVIDER only (runtime.py:48-51; events_route.py:188-192;
walk.py:411); benchmarks take --provider.
Unknown value → ValueError (factory.py:29), raw traceback, exit 1. No extra, no fallback
(_recover reopens same backend, coordinator.py:1021). Active provider reported in
/api/index/progress, /api/index/meta, /api/capabilities, /_debug/inventory; not in metab
--doctor, startup line, UI. Global per process.
macOS app ChildEnvironment drops the var but passes METABROWSER_CONFIG_DIR (main
ChildEnvironment.swift:31), so a config.yml setting reaches Finder launches.
Default spelled in three places (factory.py:33, runtime.py:51,67).

Proposed design:
- inventory_engine/selection.py: ProviderChoice python|fdu|auto; DEFAULT_PROVIDER_CHOICE
  single constant; resolve_provider_selection() → ProviderSelection(requested, source,
  resolved, fallback_reason). Precedence --inventory-provider >
  METABROWSER_INVENTORY_PROVIDER > inventory_provider in config.yml > default (as
  --open-in does: main cli/main.py:984-989, cache/records.py:192). Flag sets the env for
  the in-process server (main cli/main.py:1031). Not loadable from a browsed repo’s .env
  (dotenv.py:101).
- Factory: InventoryProvider.FDU with lazy import; provider_availability(); typed
  InventoryProviderUnavailableError → CLIError with install command.
- Fallback never silent: explicit fdu fails at startup when absent; auto picks fdu if
  available else Python with reason; mid-session auto swaps to Python once the recovery
  budget is spent (sticky).
  Composite FallbackBackend(primary, fallback) implementing InventoryBackend.open();
  ProviderDiagnostics.provider stays truthful.
  Needs plan amendment (plan line 566 “does not add an auto fallback”; R10 “no silent
  fallback”). Wait for digest parity.
- Reporting: host-owned provider_requested, provider_fallback beside provider in
  /api/index/meta and /api/capabilities; inventory check in metab --doctor (like YAML
  accelerator, main cli/doctor.py:310-318); one startup log line.
- Parity/goldens: data-tier parity row; extend cli-api-provider-python.tryscript.md with
  flag/env/config/precedence; golden for unknown name and explicit fdu without extra
  (typed error) and auto → python+reason; cli-doctor golden; fdu pin goldens only in a
  CI job with the extra.
- Extra: fdu==<exact> with marker, SUPPLY-CHAIN-SECURITY.md row, wheel smoke
  with/without (R14). Unconfirmed: marker excluding free-threaded 3.14t.
- Flip: DEFAULT_PROVIDER_CHOICE → auto in a minor release; keep Python CI lane.

## 3. Safety nets

Conformance selectable and parametrized
(tests/test_inventory_provider_contract.py:147,158-170): 28 cases
plain/renamed/split-batches.
Pins settled unwatched semantics well.
Does not pin: live observation (all cases watch_mode="off"; e2e suite drives
coordinator.refresh via Python _emit_for_path,
tests/test_e2e_filesystem_to_sse.py:34,119-124); discovery-time semantics (pending
aggregates, scope of unknown); main’s ignored/encoding; navigation row shape (mb-nqgs);
gitignore oracle (D2); case/normalization (D18); unreadable dirs (D1); digest corpus is
7 entries and omits entry mtimes (:232-246). Differential: devtools/inventory_digest.py
digests seven routes per provider in fresh processes and refuses a run where
served≠requested (:100-102); static corpora only; not a gate.
No shadow mode (non-goal, plan 62-63). Perturbed provider lacks single-version
retention, 256-path dirty limit, per-session sequences.
3a: no lost update found.

## 4. Bugs in the stack

1. Unbounded reopen loop: _request_recovery starts a new supervisor whenever the last
   finished (coordinator.py:975-988); RECOVERY_ATTEMPT_DELAYS_S caps only consecutive
   open failures within one run (:1011-1040). Handles failing changes() 20 ms after
   open: 170 reopens / 169 host resets in 5 s, never failed.
2. Failed state permanent, invisible, mis-advertised: after 3 open failures all of
   /api/index/progress, /api/index/meta, /api/capabilities, /api/tree, /api/rollup,
   /api/recent → 503 inventory_provider_failed Retry-After: 1, forever (only lifespan
   and --walk ever open a root: events_route.py:204, walk.py:412). No route surfaces
   provider_failure (only resource_budget read from state.issues).
   CHANGELOG claim and inventory_moved.py:26-31 untrue.
   No golden for inventory_provider_failed.
3. Hanging reopen blocks everything incl.
   shutdown: reopen awaits backend.open() and first read unbounded while holding the
   coordinator lock (coordinator.py:751-757).
4. Reads in flight past drain bound → 500: InventoryConsistencyError
   (coordinator.py:474-478,242-243) unhandled.
5. Panic on read path not recovered: _provider_call catches only ProviderFailureError
   (coordinator.py:563-570); BaseException propagates raw, no recovery.
6. Live path treats retryable as crash: VersionUnavailableError from unpinned entry read
   in _project_change logs “events bus relay crashed”; backoff doubles to 30 s
   (events_route.py:401-417).
7. Browser ignores the 503: loadTree shows “Could not load files.
   Refresh the page to try again.”
   on any non-OK (app.js:1182-1199); nothing reads Retry-After or the codes.
8. Wrong comment coordinator.py:1013-1014 (checkpoint does wait on _transitioning,
   :676-677).
9. Abandoned closes accumulate, never joined at close() (coordinator.py:1071-1081)
   (inferred).
10. Merge hazards: 2b strict xfail (tests/test_python_inventory_provider.py:1527-1531)
    vs main’s bd2750d49 fix; CHANGELOG entries vs changelog.d.
11. test_each_shipped_provider_has_the_one_golden_that_pins_its_name (:351-370) forces
    an fdu pin golden; contradicts D12; cannot pass without the extra.

## 5. PRs

Layer changes: #498 conflicts + plan changelog wording; #501 typed error for unknown
provider, rework pin-golden test; #503 fragment; #507 record ignored/encoding under D22;
#508 delete xfail, assert mtime after live change, fix docs, cases for new rollup params
(head has two red Chrome jobs); #519 items 1,2,3,5 + comment + changelog claim +
fragment; #520 items 4,6, golden for inventory_provider_failed, fragment; item 7 own PR
before fdu. Then: Python-only prerequisites: (1) browser retry for retryable 503
(browserless state machine + golden session); (2) selection surface
(flag/env/config.yml/typed errors/doctor/startup line/parity row/goldens, python-only
value); (3) conformance completeness (live observation via provider’s own observer,
discovery-time rules, navigation row shape, gitignore oracle R8); (4) paging under
version movement (mb-rs6c, D13) + perturbations for single-version retention and
dirty-path limit; (5) typed watch vocabulary (mb-mjfu); (6) contract-owned aggregates
(mb-gwlw), ignored/encoding to host; (7) --walk through runtime (mb-iyu7, R24); (8)
bounds on open/close/reads under the coordinator (D15). (a) Default-off: (9) thin
adapter mb-urh5 with Linux CI job running conformance + product suites + digest
differential; needs 2, 4, fixed stack, fdu open-time group mb-xd56; (10) mb-b1v3; (11)
native projections; (12) macOS validation; (13) mb-e9uw macOS app preference.
(b) Default-on: (14) auto + FallbackBackend; (15) mb-wb7e paired measurement with
budgets; (16) field differential via debug digest; (17) flip default in a minor release.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
