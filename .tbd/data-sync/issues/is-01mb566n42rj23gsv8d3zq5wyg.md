---
type: is
id: is-01mb566n42rj23gsv8d3zq5wyg
title: Resolve the CLI and native macOS release readiness review
kind: task
status: in_progress
priority: 1
version: 23
spec_path: TODO.md
definition:
  text: |
    # CLI and native app release fixes

    The branch starts at Metabrowser `2575a82ce`. Integrate changes into a single reviewable
    pull request. The Metaproc adapter has its own package, dependency lock and review.
    Qualify the CLI before qualifying the Mac app against the published wheel.

    | Review | Bead | Acceptance |
    | --- | --- | --- |
    | A1, A2 (runtime), A18–A20 | mb-e33v | Keep existing custom definitions safe through both cleanup selectors, handle an edit during download and prevent offline fetching. Reject invalid blobs, preserve fallback and keep storage work off the event loop. |
    | A4, A5, A17 | mb-px9x | Restore the target view, filters and anchors. Preserve an active log when writes stop and scope failures to the requesting document. |
    | A2 (native), A13–A15, A24 | mb-xrzg | Honor the explicit offline flag. Update trusted tools, minimize stored paths, deliver readiness and labels for the right page and address actor warnings. |
    | A9 (header), A16 (narrow layout) | mb-4lya | Test the pending header with and without metadata and the data visible at small dimensions. |
    | A3, A21 | mb-7ksh | Match Git across equal and skewed timestamps and avoid repeated pairwise scans. |
    | A6, A16 (keyboard), A22 | mb-ba3e | Keep results tied to the active filters, give keyboard users an equivalent path, and test cancellation, clear and distinct roots. |
    | A23 | mb-obz0 | Exercise repeated navigation through large discussions with retained payload accounting. |
    | A10 and A11 | mb-g9hi | Prove the exact product, checkout and digests at each promotion step. Reject unrelated rehearsal results. |
    | A7, A8, A9 (native release CI) | mb-ul67 | Test the declared runtime and the development CLI. Guard the signing path and coordinate the existing owner setup in mb-i2tn. |
    | A9 | mb-13d3 | Diagnose hosted GitHub, Chrome and local timing failures and add focused regressions for confirmed causes. |
    | A12 | mb-s4kh | Explain the SDK break and qualify the downstream adapter. Preserve the published pin until a compatible CLI ships. |
    | A25 | mb-bqq3 | Reconcile the current released milestones, cache format, skill, upgrade and rollback guidance. |

    Each writer has a separate worktree and owns regression coverage.
    The coordinator integrates commits and verifies the coupled CLI and app changes.
    A separate Astra reviewer examines the pinned pull request for correctness and technical
    design. Address findings and verify the final commit before handoff.

    The release owner controls signing credentials, protected deployment approval, settings,
    version selection, tags and publication.
    Release qualification requires a quiet performance comparison, setup and upgrade
    exercises, candidate-specific CI and rehearsal, and a signed download check.

    <!-- This document follows common-doc-guidelines.md.
    See github.com/jlevy/practical-prose and review guidelines before editing.
    -->
  source: inline
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T05:24:11.465Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01kxnx985gd2k5epmcswersqdk
child_order_hints:
  - is-01mb567n8vyjs6aqgvqwhkp402
  - is-01mb567qkhgebzghdcbe0g6xn8
  - is-01mb567rtsrccwef4w6dz3kh0p
  - is-01mb567yfzndf1xzdq80t0v6rx
  - is-01mb567zq8vzhrzcvgbsz561ec
  - is-01mb5681r7vqkesmc0mstb0g81
  - is-01mb5689ckttwwa19vcdekfgb3
  - is-01mb568aqapydt5ya1d0k9j7q1
  - is-01mb568beg5evqe2fst15kgx0t
  - is-01mb568cmrp5kxb300j9pambgw
  - is-01mb568dvdccky91h964me6eq0
  - is-01mb568ewt84d2n51a5z36has7
  - is-01mb5d9n5zxzrdnhmfd3740388
  - is-01mb5eftp100j1z269h17d0ka1
  - is-01mb5epc5qzqdar8w3n8z0xdsv
  - is-01mb5gdg5ttc1ngfpeg64rtxr8
  - is-01mb5m028nzk8bq3ekj31vdyqy
  - is-01mb6c7tm05msa9fvafd6rp8nh
  - is-01mb6cneq8a5pan6nqe1wzaqke
hold: null
hold_until: null
created_at: 2026-12-31T04:37:17.045Z
updated_at: 2026-12-31T15:49:27.909Z
started_at: 2026-12-31T04:38:23.482Z
---
Implement Review A of Metabrowser 2575a82ce. Preserve edited data and offline intent, correct history and navigation, harden native behavior and release evidence, and check the downstream SDK. Track individual work in child issues. Qualify the code in one PR before separate release decisions.
