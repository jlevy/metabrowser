# Standalone review of fdu stack #221 (#218, #219, #220), 2026-11-30

Reviewer: independent, read cold; probes and logs in ~/review-fdu-221/. Reviewed at
5f28dae3 (#220 head) against main 9d6dba3c. (Saved by the orchestrator from the
reviewer’s hand-back.)

## Verdicts

- #218 (schema 5; refused watch names path, keeps errno): release-ready as a strict
  improvement, with the Windows/MSRV fix 12e239f6 (cfg(unix) on a test helper).
- #219 (observe around an unreadable directory): NOT release-ready.
- #220 (retire a reconciled observation_gap): sound as a change; must land after #219’s
  blockers are fixed and merge the fixed layer 2 for green CI.

## #218

- Blocker (fixed by 12e239f6): helper `backend_registers_each_directory` lacked
  `#[cfg(unix)]`; Windows and MSRV failed under -D warnings.
- Should-fix: FSEvents comment wrong.
  FSEvents checks nothing at registration, but delivery is filtered by permissions
  (Apple FSEvents guide, “File System Event Security”).
- Nits: `PathNotFound` loses raw ENOENT (Python sees errno=None, not FileNotFoundError);
  watch-limit test lacks the with-path case inotify actually produces; under schema 3/4
  the chroma_ratio errors win over “requires schema_version 5” (cosmetic); CHANGELOG
  entries for layers 1 and 2 disagree.
- Schema 5 verified sound: real registry fingerprint equals its schema-4 rewrite.

## #219

1. Blocker: plan follows symlinks; inotify has one watch per inode and notify remaps the
   watch to the symlink path; `cover`’s unwatch of the symlink removes the real
   directory’s watch (strace: add_watch(R/zlink)=7 same as R/b, then rm_watch 7). Probe
   C5: b/c5 silently never observed.
   Probe C4: runtime `ln -s a zz` makes every write in a/** invalidate the whole root.
   New silent-loss path where the tree previously failed loudly.
2. Blocker: runtime-refusal handling is dead code against notify 8.2.0: inotify drops
   add-watch errors for new dirs except a watch limit; kqueue drops all.
   Probe A: a moved-in tree with an unreadable dir loses 12/20 siblings silently.
   Probe B: a dir that becomes readable later is never observed.
   CHANGELOG/docs claim otherwise.
3. Should-fix: `maintain` swallows registration failures (`let _ = error;`).
4. Should-fix: every overflow tears down and rebuilds all watches (104 rm / 109 add).
5. Should-fix: kqueue claims wrong (registers files; NonRecursive registers only the
   dir; an unreadable file read as a refused dir).
   No BSD CI.
6. Should-fix: relist depends on `relist_new_dirs`.
7. Should-fix: tests cannot catch these (path-keyed fake backend, sorted order, oracle
   calls production code, no symlink fixture, injected refusal).
- Design suggestion: register one NonRecursive watch per listed directory ("what is
  watched equals what was listed"). The author narrowed the plan instead (inotify only,
  no-symlink scopes, register arriving dirs itself, dead path removed); all probes pass
  after the rework (A 20/20, Aroot 0 missed, B 3/3, C5 10/10, C4 0 root invalidations).
- macOS: #219 changes nothing there; after chmod, nothing relists the directory, so its
  contents wait for a change inside it (honest but partial).
  Suggested: relist on every backend when verification updates a directory held with an
  incomplete listing.

## #220

- Rule sound: retires only issues at/below the reconciled path published before the
  pass; disproves_old is false on lost races, budget refusals, terminal errors.
- Depends on #219’s correctness.
  Nits: stale doc comment watch_session.rs:1570-1576; vestigial exemption index.rs:4115.

## Work ceiling (read.rs)

“Conservative” is literally true but it is an accounting defect: each view is charged a
full `entries` though views are built from one walk; the charge lands in
`Work.rows_visited` (documented “rows examined”); a predicted refusal reports
`rows_visited: max_work` with no row examined.
Effective limit ~333k entries (flat files view), 250k (tree + extensions).
Predates the stack. Fix: charge the walk as performed; report measured rows; 0 for a
predicted refusal.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
