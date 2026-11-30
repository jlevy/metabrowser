# fdu stack #221: author’s final summary and listed-directories evaluation (2026-11-30)

(Saved by the orchestrator from the fdu correctness agent’s report.)

## Listed-directories design (one NonRecursive watch per listed directory)

Verdict: the better end state for inotify; not built now.
L-sized, crosses the scan/watch boundary; it is fdu’s planned bead fdu-eru0 (#215 F15)
and needs the maintainer’s decision.
Better: watched == listed; refusals synchronous at listing; links followed per scope;
overflow tears nothing down; no reliance on notify’s recursive walk; kqueue/file
registration irrelevant; same watch count as recursive mode.
Costs: every walker (cold discovery, parallel scan walker, reconciliation) must register
before listing via a scan->watch hook called concurrently; fdu owns registration across
rename/removal (notify does not remap one-level watches; shared inode descriptors); the
watch session’s handoff changes shape; new directories registered at batch latency.
Instead #219 plans only where registrations cannot alias: inotify only, scopes that
follow no link; the engine’s watcher follows links only where the scope does; fdu
registers every arriving directory itself.
Reviewer probes pass: A 20/20, Ashallow 20/20, Aroot 0 missed, B 3/3, C5 10/10, C4 0
root invalidations.

## Heads

- #218 claude/metabrowser-up-1-correctness 5cb5e96b: registry schema 5 (chroma_ratio as
  presentation, outside the fingerprint); refused watch names path, keeps OS error (13,
  or 2 for vanished). make check passed (68a88979) without DAC caps, no skips; CI green.
- #219 claude/metabrowser-up-2-watch-unreadable 240138da: reworked; Watcher::for_scope
  public (library parity; fixes Documentation job); fdu-core suite passes without DAC
  caps; clippy --all-features Linux/Windows/macOS.
- #220 claude/metabrowser-up-3-reconciled-gaps 1b14e5f1: retire an observation gap once
  its scope is read again; fixes the four-outcome violation in `fdu --watch` repaints;
  stops gaps crowding real issues out of the 64-issue bound; one golden changed, read
  line by line.

## Candidate dispositions

1 schema 5 fixed (#218). 2 unreadable dir refuses observed open: fixed on Linux (#219);
errno=None fixed (#218). 3 sticky observation_gap fixed (#220). 4 `**/gen/**`: NOT an
fdu bug; fdu agrees with git (`git status --ignored=matching`; `!gen/keep` re-includes)
— the Python provider is the one that differs from git.
5 no-repo/subdirectory ignore rules: documented design (control.rs); deferred F21/D2. 6
tree rows_returned: documented, not a bug.
7 escaping: documented contract; F2/D10 breaking design decision, deferred.
8 test seams: deferred (public-API design).
9 larger features: U1–U11; U1/U2 planned above perf; U3/U4/U9 proposals.

## Planned follow-ups written up in #218

Lock-held report walks (0.8 s at 51k, 6.8 s at 301k); work-ceiling accounting (perf
agent); tree node budget; macOS relist of a directory made readable; fdu-eru0.

## Metabrowser changes once fdu releases this

Drop the schema-4 profile shim; drop the unobserved reopen after EACCES (Linux, no-link
scopes); drop hiding of reconciled gaps; remove matching EXPECTED_DIFFERENCES entries
(mb-tp2a, the gap entry, and `**/gen/**`, which is Python’s difference from git); bump
FDU_VERSION.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
