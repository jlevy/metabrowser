# Experimental fdu provider: design decisions and plan (2026-11-30)

Prototype: scratchpad/fdu-design/prototype/fdu_inventory.py (2,103 lines),
src-wiring.patch (applies to BASE_COMMIT.txt), HOW_TO_RUN.txt, probes q1_churn.py
q2_registry.py q3_eacces.py probe_dirty.py make_corpora.py, evidence-* files; logs/ has
full conformance, suite and golden logs.
Measured on stack tip 2d9270402 (4b + chained 4c/4d/4e), fdu==0.6.0 manylinux wheel,
CPython 3.13, 4 CPUs.

## Decisions (made by the orchestrating session on the user’s standing instruction to make fdu shippable default-off)

1. D12 amended: “The experimental fdu adapter answers natively where fdu can, and
   composes the other kinds in `src/` from one image at one version, bounded by
   `max_work` and counted; the list of composed kinds may only shrink.”
   Pin goldens follow 4d’s rule for optional providers.
2. D1’s host half (`discovery_ended(state)` in coordinator.py, used at the status call
   sites in events_route.py and server.py, mb-kde1) lands in this PR as its own commit.
   Python never reports `inaccessible`, so nothing changes for it.
3. Churn limit accepted for the experimental release (typed, retryable; native tree
   stays live). Follow-up mb-5f6h: patch the image from the change journal.
4. Explicit `fdu` never falls back silently.
   No `auto` in this PR.

## Per-kind answers

- checkpoint: native state() (+ Diagnostics() pinned only when issues exist)
- entry: native Lookup (16 per native read, chunked at one version; file-less dir adds
  an `empty` probe)
- directory: native Tree/Continue (INVENTORY_TREE_PAGE_ROWS == fdu’s 4,096-row bound;
  soft work budget D6)
- catalog: native Flat(COMPACT)+Aggregate chained at one version
- filtered_tree, grouped_tree, rollup, navigation, recent: composed from one Flat(FULL)
  image at the read’s exact version, then the reference projections (~21 µs/entry; typed
  limit above max_work ≤ 1,000,000; one image kept, reused while its version is the
  tip). Every image page read with expected=version; moved version restarts an unpinned
  read, raises VersionUnavailableError for a pinned one.
- diagnostics: from state() + root Lookup rollup (directories_indexed = root dirs + 1)
- watch: native observer; observed open raising FilesystemError (errno is None) is
  retried unobserved; success → degraded for life (stale + observation_gap, D5); failure
  → that error is the root’s.
- changes: native changes(after, timeout=0.25) on one poll thread; 256-path cap →
  all_dirty
- refresh native (1,024 paths), prioritize native (64 paths, depth dropped F4), close
  joins read pool then closes (bounded by 0.25 s poll, F25)
- Registry: write a schema-4 profile from the parsed registry
  (`classification_profile()`): retained fields + placeholder hue=0. 158/158 corpus
  cases agree; fdu fingerprint ignores presentation edits, moves on registry_revision;
  field-accounting test fails on a new unaccounted field.
- Adapter bug found and fixed in prototype: fdu counts a Tree page’s own directory in
  rows_returned.

## Prototype gaps to close in production

- Replace the `_ImageProjector` subclass of `_PythonInventoryStore` with a public
  `ImageProjector` exported from providers/python_inventory.py (first commit, no
  behaviour change): load(image, *, state, diagnostics), project(query) ->
  (ProjectionResult, WorkCounters), continued(request) -> ReadResult | None, release(),
  shared projection_rows(); tests/test_image_projector.py proves it answers the five
  composed kinds exactly as the Python provider when fed the Python store’s own entries.
- Composed reads get their own executor (today they share the 4 read workers and can
  hold one ≤5 s).
- Check `_closing` inside the retry loop.
- Release the old image before building the next.
- `empty=None` for a directory whose children_complete is false (today an unreadable dir
  reads as empty: true).
- Bundle `empty` probes, 16 per read.

## Constants (document beside definitions)

FDU_VERSION “0.6.0” (D19; test holds it equal to the extra’s pin; open() refuses
another). NATIVE_MAX_PAGE_ROWS 4,096, _PAGE_WORK 1,000,000, _PROJECTIONS 16,
_PRIORITY_PATHS 64, _REFRESH_PATHS 1,024, NATIVE_MIN_JOURNAL_BYTES 64 KiB — restated
from fdu source at the pin (F24); a test probes each against the wheel.
CHANGE_POLL_S 0.25. RETRY_FIRST_S 0.005, RETRY_MAX_S 0.2, RETRY_BUDGET_S 5.0 (set from
the churn table, record it).
JOURNAL_BYTES_PER_QUEUE_SLOT 4,096 (measure bytes per retained commit).
LEDGER_CAPACITY 256, EMPTY_PROBE_ROWS 256, EMPTY_PROBE_PAGES 64, ISSUE_READ_ATTEMPTS 8
(confirm fdu’s 128-record continuation table before keeping 256). PROFILE_SCHEMA_VERSION
4, PROFILE_PLACEHOLDER_HUE 0.

## Wiring

- selection.py: InventoryProvider.FDU + “fdu” literal; provider_availability:
  importlib.util.find_spec branch, optional=True, remedy names
  `uv tool install --python 3.14+gil 'metabrowser[fdu]'` (or pip equivalent) and the
  free-threaded cause when Py_GIL_DISABLED is set.
  Factory: lazy import after require_installed. Doctor inventory details: fdu version.
- devtools/inventory_digest.py PROVIDER_FIELDS must drop provider_requested (and
  provider_source) — today /api/index/meta differs between any two providers.
- Records: regenerate application-config-v1.schema.yaml + hash; fdu case in
  application-config-conformance.json; refresh tests/golden/app-contract.txt.
- Packaging: pyproject extra
  `fdu = ["fdu==0.6.0; platform_python_implementation == 'CPython'"]` (mirror
  yaml-accelerator); uv.lock delta is fdu alone (1 sdist + 5 cp312-abi3 wheels, hashes
  match PyPI; evidence-q5-uv-lock-delta.diff); no exclude-newer-package entry needed
  (published 2026-11-12); uv.toml `no-build-package = ["fdu"]` so 3.14t + --extra fdu
  fails fast instead of building Rust (verified; `uv lock --check` passes).
  No PEP 508 marker can exclude free-threaded builds (uv rejects sys_abi_features).
  3.14t CI unaffected (no extra synced).
  SUPPLY-CHAIN-SECURITY.md first-party table row (fdu==0.6.0, new, MIT, no runtime deps,
  six SHA-256) + short review paragraph noting ~80 Rust crates are outside Metabrowser’s
  audits.

## Tests

- tests/test_fdu_provider.py: profile acceptance, the 158-case corpus, field accounting,
  observer fallback on an unreadable tree (setpriv non-root), panic/poison translation,
  version refusal, bound constants probed against the wheel.
  Module skips cleanly when fdu is not installed (default lane).
- tests/provider_differences.py: expected-difference registry applied in conftest.py as
  strict xfail only when that provider is selected; self-test that every entry matches a
  collected test; each entry names a bead.
  - test_provider_budget_counts_regular_files_and_stops_when_they_reach_it — mb-8lc3
  - test_provider_answers_an_unlisted_directory_with_an_empty_final_page,
    test_a_deeper_gate_lets_discovery_publish_everything_before_it,
    test_api_tree_uses_pending_inventory_without_filesystem_fallback — F18, mb-nri8
  - test_watcher_detects_new_file_after_walker_completes,
    test_polling_opt_in_reaches_serving_inventory — F20, mb-2pkb
  - digest: no-repo corpus six routes (D2, mb-8u6t); repo-subdirectory corpus six routes
    (D2, F21); backslash corpus /api/catalog (F2, D10)
- Fix, don’t list: the 4d tests using `fdu` as “the unknown name” or asserting
  FduInventory absent from the factory (pick another unknown name); test_cache_layout
  pair fails whenever METABROWSER_INVENTORY_PROVIDER is set (clear the variable in those
  tests); test_inventory_walk_work ×2 and test_cli_main reach into Python internals (pin
  Python explicitly); test_perturbed_provider ×2 (wrapper self-tests over Python;
  host-rule test iterates to convergence).

## Goldens and parity

- tests/golden/cli-api-provider-fdu.tryscript.md + parity rows; teach
  devtools/run_goldens.py (or the golden runner) to leave out the pin golden of an
  optional provider that is not installed.
- Mask walker_task in cli-api-shell (fdu reconcile window, F15).
- Regenerate cli-surface, cli-doctor, cli-api-provider-python and goldens embedding
  doctor output (container: cli-doctor’s root-only cases fail on baseline).

## CI

One job `inventory-fdu`: ubuntu-latest, Python 3.13 (GIL); register in REQUIRED_JOBS
(devtools/check_ci.py) and ci-ok’s needs; one step `make test-fdu` with
METABROWSER_INVENTORY_PROVIDER=fdu: (1) conformance + seams +
tests/test_fdu_provider.py; (2) declared FDU_TESTS product suites, with a gate failing
any module that opens inventory through the harness but is left out; (3) every tryscript
golden; (4) digest differential over small built corpora against a checked-in table.
Every `uv run` in the target passes `--extra fdu` (plain `uv run --frozen` uninstalls
fdu). Timeout from CI measurement (here: conformance 11 s, 117 files 247 s on 4 workers,
170 goldens ~9 min).

## Docs

arch-inventory-provider.md (status, D12 amended, held-by cells of D1/D5/D9); new
arch-inventory-engine-fdu.md; docs/command-line.md, docs/installation.md (extra, GIL
build), docs/scale-benchmark.md; plan stage-2 text (no longer blocked on F1/open
failure: adapter workarounds); changelog.d/mb-urh5.md marking the provider experimental;
note that config.yml `inventory_provider: fdu` is read by every metab sharing the config
dir incl. the macOS app — a build without the extra stops with the unavailable error.

## Measured (for docs/PR body)

Conformance provider-parametrized 78/84 (26/28 × 3 wrappings); product suites by area
fdu: tree 66/67, rollup 92/92, recent 12/12, catalog+activity 24/24, events/SSE 58/58,
lifecycle/recovery/watch 110/113, paths/gitignore/wire 123/123. Digest 7/7 identical on
repo root (3,059 files), synthetic 20k, mixed corpus.
bench_engine synthetic 20k medians Python vs fdu: open→settled 1,476 vs 727 ms; peak RSS
64 vs 123 MiB; filtered tree first/repeat 47/32 vs 484/35 ms; rollup 56/0.6 vs 90/5.5;
navigation 66/0.6 vs 70/0.9; catalog repeat 51 vs 361 ms; directory repeat 0.3 vs 1.2
ms. Churn (append every 50 ms): fdu composed reads fail after the 5 s budget; Python
62/62.

## Default-flip gates (record in the plan)

1 conformance 28/28 × 3 on Linux and macOS, expected-difference list empty; 2 digests
equal on every differential corpus incl.
D2 and backslash and large references; 3 every kind native (no composition
counters/image); 4 churn reads complete at Python’s rate (F26, D13); 5 macOS validation
mb-6xfh incl. D18 + macOS CI tier; 6 paired campaign mb-wb7e no worse than Python
(catalog 7x slower today); 7 settled memory ≤ Python (D16; peak 1.9x today); 8 native
observation degrade (F3) and remote fs (F20/F28); 9 D14 recovery exercised against a
real fdu fault (F18). `auto` (fdu where installed, Python otherwise, reason reported;
explicit fdu stays typed-fail) is warranted at the flip, not before.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
