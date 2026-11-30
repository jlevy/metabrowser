# 4i (mb-5f6h) status: paused 2026-11-30

Paused at the coordinator’s request while the adapter’s use of fdu is audited (the user
asks whether a Python-side image of the whole index is the right way to use an
incremental engine; the plan’s Phase 2 exit says the adapter retains no mirror state).

Branch `claude/cool-edison-avg57h-4i-image-patch`, pushed, on 4h `7d8c0b3a8` (rebased
after 4h’s CI fix). Worktree kept at `~/wt-4i`.

## Commits

1. `1cb8d94c3` inventory: let ImageProjector move a loaded image forward by its
   differences. Final form.
   `ImageProjector.patch/restate/counts`, the store’s
   `_replace_index_entry_locked`/`_pop_index_entry_locked`; `load` always loads; the
   adapter restates a reused image.
   Test: patched projector equals one loaded whole.
2. `c16bab2b3` inventory: patch fdu’s composed image from its change journal, and build
   it in pieces. Final form, apart from docs.
   Beyond the prototype:
   - work charged to `ReadResult.work`: a build’s native reads, or a patch’s journal
     commits plus one `Lookup` a path; a build fdu moved during is charged to the first
     read answered from it (`_HeldImage.uncharged`); a patch reads at most
     `min(PATCH_MAX_PATHS, smallest max_work)` paths;
   - `audit_image`/`ImageAudit` moved out of `src/` into
     `tests/test_fdu_image_patch.py`;
   - a poll that stops short of fdu’s version is followed from its cursor;
   - before discovery ends the pinned `Flat` build stands (4g behaviour); a piecewise
     build that disagrees with fdu’s counts is read again whole, pinned;
   - rows converted as they arrive; a listing is read alone (close waits for at most one
     page); a moved attempt keeps no traceback frames (they pinned a build’s rows
     through the retry wait);
   - retention measured and recorded beside `JOURNAL_BYTES_PER_QUEUE_SLOT`;
     `WIDE_LISTING_ATTEMPTS` justified from a measurement.
   - New tests: never moves backward, count check catches a bad patch, count check on a
     bad build, work charged (nonzero and bounded), patch bounded by `max_work`, close
     during a patch, journal reset rebuild with a correct answer, a real 4,200-child
     folder under deterministic churn (1 and 4 moves), composed reads answering under
     real observed appends.
3. `7bf71a196` WIP catalog fallback.
   Code and tests done; commit message is a placeholder without the attribution lines,
   to be rewritten when the stack is reordered.
   A catalog whose native chain finds the version gone is answered by the read’s next
   attempts from the image (compose pool), once discovery has ended, counted
   `fallback_catalog`; projector continuations page it; pinned reads never fall back.
   Tests: fallback answer equals the native catalog of the same version (one page and
   paged), a pinned catalog is refused, catalog reads answer under observed appends;
   default lane: projector catalog equals the Python provider’s, and its continuation.
4. `fd47844cb` WIP docs: the engine document’s Composed Kinds section rewritten.

## Left

- Docs: the Churn Envelope’s measured table (Python / 4h / 4i), the memory line in
  Measured, plan gate 3 and 4 text, D12’s rewording in `arch-inventory-provider.md` and
  the plan, engine-doc catalog row, `changelog.d/mb-5f6h.md`, and trimming the stale
  churn sentence in `changelog.d/mb-urh5.md`. Then `make format`.
- Reorder into (a) projector API, (b) patch and build, (c) docs, (d) catalog with its
  docs; reword the WIP commits.
- Measurements: the three-trial matrix (`bench/run_final.sh`), cold at 300k, quiet
  memory at 50k and 300k, routes through `metab --api` (`bench/routes_final.sh`).
- Gates not yet run: `make lint-check`, `make test-neutral`, the full `make test-fdu`,
  `make -k verify`.

## Measured so far (shared 4-processor Linux machine, load 0.6 to 1.3)

- One trial, 30,000 files, 1 append/s, one reader, 20 s: Python 253 answered, 0 refused,
  p50 36 ms; 4h 26 answered, p50 912 ms, 20 images built; 4i 230 answered, 0 refused,
  p50 43 ms, 1 image, 21 patches (`evidence/churn/*-t1.json`).
- Smoke, 50,000 files, 5 appends/s, with the catalog, 4i: 113 answered, 0 refused, p50
  136 ms, p95 468 ms; catalog 16 of 16 answered by fallback, p50 259 ms (4h’s catalog
  never answered at 5/s in the prototype’s runs); peak RSS 372 MiB, settled 217; audit
  identical (`smoke-fdu-patch-50k-5hz.json`).
- Journal retention at the default 4 MiB: observed, one file appended 20 times a second,
  5,141 to 5,267 commits (477 to 487 s) before a poll from the first version reset;
  refresh-driven, 4,200 to 4,500 commits, three to an append (`probe_retention_*.json`,
  `probes/probe_retention.py`). One poll delivered every commit up to fdu’s version in
  every case.
- A 4,200-child listing (two native pages): 38 ms median, 50 ms max
  (`probe_wide_listing.txt`).
- Tests: the fdu conformance set (contract, seams, fdu provider, image patch, image
  projector, differences) 239 passed, 3 skipped (mode denials), 16 xfailed in 35 s at 4
  workers; `tests/test_fdu_image_patch.py` alone is about 10 s wall at 4 workers, the
  four differential cases 2 to 5 s each.
  `devtools.check_fdu_types` clean.

## Bearing on the audit

The image is a full Python mirror of fdu’s index (memory: the prototype measured 300k
peak 1,008 MiB, settled 666, against Python’s 499 and 403), and patching it makes that
mirror live. It removes churn as a limit for composed kinds without native projections,
but it is the opposite of “retains no mirror state”; the catalog fallback extends the
mirror’s use to a native kind.
The journal-exactness dependence and the retention bound are the other costs.
The projector API (commit 1) and the tests and audit are reusable whichever way the
audit goes.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
