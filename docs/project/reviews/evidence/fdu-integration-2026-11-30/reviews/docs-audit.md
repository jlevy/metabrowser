# Docs audit of the fdu stack (tip b56afdc0c vs main 11e0d62e3), 2026-11-30

Line numbers are on the pre-merge tip; re-locate after the merge-up.

1. CHANGELOG.md: 1c/3b/3c Unreleased entries → changelog.d/mb-yp2j.md, mb-quis.md,
   mb-e19z.md. 3b text false ("folder reports a failed index with a provider_failure
   issue": /api/index/meta, /progress, /capabilities raise in that state, review A8 on
   #520). 3c text silent on a root that stays failed but still answers “retry in 1 s”
   (review A1 on #520).
2. arch-inventory-provider.md:
   - :294-299 mtime_ns gap fixed by main bd2750d49 (#686, mb-6fme); delete, cite
     test_provider_directory_times_are_their_newest_regular_file; remove strict xfail
     test_a_live_change_moves_a_directory_mtime_with_its_newest_file (layer 2b).
   - D14 row (:585) and :349-352 overclaim the reopen cap (review A1 on #519: cap resets
     after each successful reopen; 280 opens in 2 s vs cap 3).
   - :56-59 says the relay “publishes a host reset”; it now starts the supervisor
     (review B9 on #519).
   - :136-142 + parity rows treat both 503 codes as retryable; a root that stays failed
     is not transient; golden cli-api-inventory-moved.txt pins only
     inventory_version_moved.
   - D12 row (:583) “no fdu goldens until every kind is native” contradicts
     test_each_shipped_provider_has_the_one_golden_that_pins_its_name (also plan
     :528-529, Adding a Provider step 2 :519-521).
   - D9/D22: main 12216586d added RollupQuery.encoding json|compact and ignored
     include|exclude; provider builds compact arrays (inventory_rollup._compact_file).
     Record under D22; ignored is a semantic fdu must answer.
     Update research’s “Two Projections Return Browser Wire Models”.
   - :65-66 and Adding a Provider step 5 (:527): devtools/bench_serving.py:87 and
     explorations/performance-loop/run.py:205 hard-code INVENTORY_PROVIDERS=("python",);
     nothing ties them to InventoryProvider (docs/scale-benchmark.md:52). Derive or pin.
   - :532-538 tree._dir_tree is dead code (R24), not a behaviour difference.
   - Status :8-10 cites closed mb-54tl; cite mb-hej8. References :645-651 add revisited
     research and review.
3. plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md: status (:3,:7-13)
   says 2C/2D not started; layers 1-3 of 2C implemented in #501-#520 (unmerged).
   Tick layer checkboxes (:450-473): R12 (1a,1b), R13 (1a), R16/R18 (1c), decisions
   record (2a), R1/R2 (2b), R27 (3a), D14 (3b, partly), R31 (3c). :512, :520 say
   CHANGELOG.md → changelog.d fragment.
   :523-525 R17 precheck shipped as devtools/inventory_digest.py.
   :507 R21 premise stale (main 9b7c934b0: catalog re-read only on engine version move;
   bounded sweep ACTIVE_TRACKER_SWEEP_FILES).
4. arch-inventory-engine-python.md :200-204 same mtime gap; contradicts main’s new
   bullet. Delete.
5. arch-live-delivery.md :116-119 names only inventory_version_moved resync reason;
   events_route.py:704 also sends inventory_provider_failed
   (test_a_provider_failure_during_the_snapshot_asks_the_stream_to_resync). Recovery
   paragraph :67-77 understates failed state (every coordinator call waits during
   recovery; in failed state refresh/prioritize/decoration writes raise; failed reset
   keeps pre-failure version so the bus can drop it for idle browsers).
6. arch-server-and-content.md:56-58 “Two typed failures have application-wide handlers”:
   3c adds a third (503 handler for VersionUnavailableError/ProviderFailureError);
   folder view of /api/file catches these itself (review A3 on #520).
7. arch-parity-registry.md: conflict resolution (both sides).
   /api/events exemption reason: normal response never terminates; its one finite case
   (resync when the first snapshot can’t be read, either code) asserted by
   tests/test_inventory_moved.py.
8. research-2026-11-17-fdu-backend-revisited.md: stale on tip :297-304
   (inventory_harness default provider, fixed 1a), :300 (discovery regex, fixed 1c),
   :317; stale vs main :276,:314,:738 (activity tracker every 5 s). Add a status
   sentence: layers 1-3 implemented in #501-#520; findings describe Metabrowser
   db08e3b8. D12/R11 (:528,:683,:711) CHANGELOG.md → fragment.
9. explorations/fdu-provider-spike/README.md:58-88 Reproduce only works at db08e3b8
   (runtime.py:78 passes seams=; spike launcher.py/routes.py don’t accept it).
10. Small: explorations/README.md:10 spike listed in Loop table (use main’s spike
    wording); explorations/fdu-inventory-adapter/ in no index.
    docs/project/README.md conflict :252-273; extend arch-doc description :27.
    docs/development.md:156,:168 bench_engine.py wording ("the provider-handle layer,
    which times one provider’s handle with no server"). arch-views-models-routes.md:219
    /_debug/inventory row links Server and Content; point to
    arch-inventory-provider.md#work-and-performance-evidence and
    docs/realtime-debugging.md.
    docs/architecture.md:58 Inventory row lacks inventory_moved.py and
    inventory_engine/seams.py.
    August research :12-16 add pointer to revisited research.
11. Beads: mb-54tl, mb-x5lm, mb-yp2j, mb-7z9i closed while PRs open → reopen.
    “Merge-ready” in nine stack-bead titles, epic mb-r75q, mb-hej8 note is stale (review
    C on #520 2026-11-21 says hold for design review; A1 on #519 unaddressed).
    mb-54tl title D1-D19 → D1-D22. mb-urh5 drop R31 and unpinned VersionUnavailableError
    route handling (done by 3c, mb-e19z). mb-7br0 duplicate of mb-6fme fixed by #686 →
    close. mb-fhw6 overlaps mb-e19z/#520 → link.
    Stack beads also include mb-6zdt (3a, #518), mb-smzo (#498).
12. fdu API described accurately: fdu main 9d6dba3, crates 0.6.0, CHANGELOG Unreleased
    empty. fdu-py opened.py:
    OpenedIndex.open/read/state/changes(after,*,timeout)/refresh/prioritize/close,
    OpenedOptions, EntryScope, SemanticIdentity, TimeBasis.
    file_rollup_manifest.rs:31 SCHEMA_VERSIONS=[3,4] vs Metabrowser schema_version=5;
    read.rs push_text escapes only %. F1, F2, D10 still hold.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
