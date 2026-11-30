# End-to-end findings (2026-11-30), 4g head 2af86a012, python vs fdu in Chromium

Evidence in this directory (screenshots, logs/, scripts/). Both providers render
identically and agree except expected differences; live-update latency ~100–500 ms both.

B1 (fdu) every directory created while observed adds an `observation_gap` issue
(`filesystem observation lost precision at <dir>: WatchSetupRace`; files in a new dir:
`UnknownAncestry`; transient:true) to /api/index/progress, /api/index/meta,
/api/capabilities that never clears, even after the dir is deleted; fdu caps at 64 +
“(+N further issues omitted by fdu)”. Index contents stay correct.
Python never reports these.
Repro: serve fdu on a git-init’d dir; mkdir single; curl /api/index/progress; rm -r
single; wait 60 s.

B2 (fdu) under churn composed reads (Overview file types, Treemap, Group by, Recent,
/api/catalog, tallies in /api/tree?depth=0) stall: first 503 at 6.7–16.6 s, not 5 s —
provider RETRY_BUDGET_S (5 s) × up to 3 host attempts (_MAX_ASSEMBLY_ATTEMPTS in
tree_page_assembly.py) + queue wait on COMPOSE_WORKERS (2) not counted.
30k files, /api/tree?depth=3&group_by=type: idle 0.5–0.7 s (python same); 1 Hz append
1.4–2.5 s (python 0.44–0.56); 5 Hz 13.0 s then 200 only after appends stopped (python
0.45–0.61). With browser active, 10.5 s at 1 Hz.
3k-file repo: no 503s at 200 Hz.
Browser never showed the “busy; retrying…” note (Overview’s file-type summary has
nowhere to show it); page loaded during 45 s churn showed “Could not load file types.
[Retry]” at ~40 s, self-cleared ~2 s after appends stopped.
Metabrowser tails appended logs, so ~1 Hz append on a large root is a normal case.
Proper fix: mb-5f6h (patch the image from the journal).

B3 (both; python half predates the stack) one unreadable directory freezes the whole
index: no live change ever appears (also not after reload/Refresh); /api/capabilities
says events.stream “polling” but nothing polls; browser shows nothing (nothing in
static/*.js reads issues); python logs a traceback (watcher stopped … PermissionError
(os error 13) about [".../locked"]) — the watcher doesn’t pass watchfiles’
ignore_permission_denied; fdu logs “fdu could not observe this root (Permission denied
…); it is not observed”.
Both show locked/ as an ordinary empty folder.
→ bead mb-k5o7 (layer 4h); UI indicator mb-prcg.

B4 (both, pre-existing) /view/locked/ logs a traceback from
builtin_plugins/softschema/offer.py:28 candidate.is_dir() PermissionError → suggested
separate task.

B5 (4g wording) tests/provider_differences.py DIGEST_DIFFERENCES “no-repo” reason is
backwards: outside a Git repository the Python provider applies NO .gitignore and fdu
applies every .gitignore below the root (4-file non-repo: python ignores nothing; fdu
ignores x.log, proj/trace.log, proj/build; synth: python 4,825 files vs fdu 4,499 + 326
ignored). Unverified: fdu also marked proj/ itself ignored though no rule matches it.

B6 (low) devtools/inventory_digest.py false mismatch near a recency band edge:
/api/tree?depth=0 recency_tallies are cut at each request’s clock (touch -d
@$((now-3600+2)) → python vs python DIFFERS). Pin the clock or normalise recency
tallies.

B7 (fdu/host low) unreadable dir: /api/tree?depth=1 has_children:true (unknown), depth 2
and 3 has_children:false, empty:true; the engine doc says empty is unknown for such a
dir.

Rough edges: unknown-provider errors from the variable/config.yml don’t repeat the bad
value, and config.yml `FDU` doesn’t mention case; doctor’s “not read” detail says “…and
metab --doctor reports it” inside doctor’s own output; the fdu install command is one
fixed string whatever the install method (source checkout: `uv sync --extra fdu`; also
omits yaml-accelerator that installation.md recommends alongside); failed watcher
reported python native/failed vs fdu none/failed with reasons watch-failed vs
observer_unavailable (make consistent); during churn header size and nav band size
differ momentarily.

Not exercised: mb-8lc3 budget edge (INVENTORY_MAX_FILES fixed 500,000, no override).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
