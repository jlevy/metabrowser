# Standalone review of Metabrowser 4h (jlevy/metabrowser#986), 2026-11-30

Reviewed 7d8c0b3a8 against 663fe42b9; probes in ~/review-4h/probes/. (Saved by the
orchestrator from the reviewer’s hand-back.)
Verdict: do not merge as is.

## Blocker

1. Planning walk unbounded, follows links out of the root, and runs before the server
   starts (watch_backends.py `_unreadable_directories`, `_plan_around_unreadable`;
   `run_watcher` reports no status until planning + second install + probe;
   python_inventory `open()` waits for it; lifespan waits for open).
   Root {locked, src/, link -> /}: base open 0.02 s (watch failure announced); head
   never returns (45 s+); `metab --api` “did not start within 30s”; server not serving
   at 126 s; 2,000,586 listings in 150 s through /, /proc, /sys.
   Without links: 41,641 dirs + one unreadable dir, open 1.37–1.52 s vs 0.20–0.24 s.
   Trigger: home folder with a Wine/Proton prefix.
   Fix: plan inside the root only, never give notify a link path, bound the walk, fall
   back to the announced failure.

## Should-fix

2. Link back to an ancestor desyncs planning from notify’s walk: `running` over a hole
   (2 of 11 writes arrive).
3. Cancelling during planning logs a spurious ERROR (cancel path calls .result() on the
   already-refused consumer).
4. Directory replaced by a symlink keeps its old subtree under a leaf entry; same cause
   in base for dir moved away and replaced by a file (stale descendants, wrong
   total_files). Fix: remove(rel) before applying a leaf over a directory.
5. Docs/changelog overclaim: notify 8.0.0 (watchfiles 1.2.0) drops every add-watch error
   for later directories (inotify.rs:393-395), so a moved-in tree with an unreadable
   directory loses siblings silently (bead mb-vw0s) and the watch limit ends observation
   only at install. `unobserved` is a snapshot at install.
6. `_reached` test change is honest for the provider but weakens the unit test.
- Extra: the plan follows links to directories (`_child_directory`); with notify’s
  follow-symlinks default and one watch per inode, unlinking/retargeting a link to a
  directory loses or misattributes changes in its target (0 of 2 arrive; wrong paths
  `other/...`). Predates the PR in healthy roots (order-dependent), made total by the
  plan (bead mb-oeiz).
  Full fix needs watchfiles to expose follow_symlinks(false).

## Nits

`_hidden_from_stat` docstring wrong for list-but-not-search parents; a test name
contradicts the stream mapping; neutral-lane exemption should key on a module-level
`require_fdu()`; “one of eight” is order-dependent (4/8 ext4, 0/8 tmpfs);
low-probability races between planning and install; an exhausted inotify instance limit
reads as no refusal.

## Checks out

`_refresh_path` absent mapping only removes; link naming correct while stable; link-loop
RuntimeError handling safe; make_unreadable correct; fdu expected difference accurate;
events-route test states invariants; no shared mutable state for free-threaded Python.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
