# Fable review of 4f (eedcae3ca) and 4g (2af86a012), 2026-11-30

Line numbers are pre-rebase (4g at 2af86a012). Probes: probe1.py…probe18.py,
probelib.py, routes_churn.sh, stream_flake2.sh in this directory.

Verdicts: 4f merge (F1, F2 follow).
4g ship experimental default-off after B1 and S1. Both change ci.yml (AGENTS.md
tested=yes rule if main is red at merge time).

## Blocker

B1 (4g CI) fdu lane goldens pin `"stream": "live"`, which races under fdu:
/api/index/progress answers done once coverage completes (cli/asgi_client.py:335-366)
while fdu is still between ready and watching (adapter reports reconciling, observer
starting; fdu_inventory.py:695-700, 744-769), so /api/capabilities answers polling /
inventory-done+polling-fallback (events_route.py:1731-1744). 3/120 non-live with 4
concurrent `metab --api /api/capabilities`; 3/40 under CPU load; Python 0/160. Pinned in
tests/golden/cli-api-provider-fdu.tryscript.md:117, cli-api-shell, cli-untrusted.
~1 in 10 inventory-fdu runs would fail.
Fix: have wait_for_index (or the --api readiness) wait for a settled observer, or mask
in the lane.

## Should-fix 4g

S1 Catalog size filter uses allocated bytes: `_catalog_selection`
(fdu_inventory.py:918-926) builds fdu.Selection(kinds=…) without size=; fdu default
metric is allocated.
CatalogQuery(size_less_than=5): Python 34, fdu 1; with size=SizeMetric.APPARENT fdu 34.
Host: sparse 150 MiB .logs/x.jsonl → _read_candidates raises TypeError “the activity
catalog returned a record outside its predicates” (active_tracker.py:137-138) every
tick; a 3-byte file with 120 MiB preallocated is dropped.
Add a conformance case telling apparent from allocated size.
S2 Retrying catalog reads starve plain native reads: _read_sync sleeps in the worker
(fdu_inventory.py:964); catalog uses the 4-worker read pool.
50k files, 5 Hz append, 4 concurrent full-catalog reads → an EntryQuery waited 4.9 s (3
concurrent: 293 ms).
Engine doc’s "native reads stay live"/"Kept apart" don’t hold for chained native reads.
S3 Churn limit lower than docs say and covers catalog: 50k files 5 Hz → /api/index/meta,
/api/capabilities, /api/tree?depth=0, /api/recent, /api/rollup 503 after ~5 s,
/api/catalog 503 after ~15 s, only /api/tree?depth=2 answers (Python all 200). 300k 1
Hz: same six 503. 50k 1 Hz: six of seven 200, /api/recent 503 once.
Image build 1.4 s at 50k, 10.9 s at 300k. /api/index/meta and /api/capabilities bundle a
composed NavigationQuery (events_route.py:1171-1180) — consider not making
meta/capabilities depend on a composed read.
All failures typed. Changelog ("many times a second") and gate 4 ("every 50 ms") should
state the measured envelope.
S4 close() waits for a whole image build: 13.99 s at 300k vs 0.06 s Python; _materialize
(fdu_inventory.py:1661-1677) never checks closing.
S5 Mismatched fdu release → InventoryContractError traceback from lifespan
(fdu_inventory.py:2079-2085), and doctor says `inventory: ok`,
`fdu: installed (fdu 0.5.9)`. Check the pin in provider_availability → typed Error: line
and doctor problem.
S6 Reads needing a second native call can’t complete during discovery
(300k cold): DirectoryQuery+DiagnosticsQuery 0/15, catalog 0/14, entry+diagnostics 4/21,
navigation none (Python all).
Put Lookup("") and Diagnostics() in the first native read (fdu_inventory.py:1107-1111);
don’t call state() before the catalog read (1100-1104). S7 fdu .gitignore limits drop
rules silently: a line over 16 KiB or a file over 4 MiB is refused by fdu; files Python
marks ignored aren’t; coverage complete, no issue.
_options (fdu_inventory.py:499-513) leaves control_budget/control_line_limit at
defaults; nothing reads ReadDiagnostics.controls.
Surface as an issue (and/or raise limits to match Python), add to expected differences
with a bead if irreducible.
S8 Catalog read charged twice: 1,011 entries, selective catalog first answers at
max_work=1011 Python vs 2021 fdu (Flat + Aggregate summed, fdu_inventory.py:1497-1512).
Above 500k entries the activity tracker’s catalog would pass the 1M default every tick.
S9 `--walk` text and `--walk --stream` ignore the chosen engine (cli/walk_cli.py:176-204
call the Python walker; mb-iyu7). docs/command-line.md:1026 and the flag help say the
choice applies to walking — fix the docs/help to state the limitation (or route through
the runtime if cheap), and make an explicit fdu choice with these modes at least not
silently serve Python (typed note or error).
S10 Expected-difference list honest but incomplete: add S1/S7/S8 if not fixed;
`**/gen/**` (Python marks the directory itself ignored, fdu does not); continuations die
at any version move (contract allows); discovery-time rules unverified for fdu (five
entries fail at the gate refusal; direct probe found no violation).

## Should-fix 4f

F1 Split wrapper loses data on resume over a provider whose batch spans several
versions: PerturbedHandle._delivered puts the state-only half at outer(batch.version) -
1; over fdu, resuming from that cursor re-delivered version 12 with no dirty paths,
new.txt never came back.
4g’s python_provider marks on tests/test_perturbed_provider.py:125, :161 hide it.
Replay-capacity mark is a legitimate unit difference (fdu’s 64 KiB journal floor) — list
it with a bead or a precise marker; the split one conceals a wrapper bug: place the half
just above the previous delivered version, then unmark.
No product impact (coordinator never resumes mid-stream).
F2 Neutral lane weaker than described: doesn’t perturb all-dirty during discovery,
unknown `empty`, or pending aggregates; adjust the docs claim ("everything the contract
leaves to a provider" overstates) and optionally add those perturbations.
`neutral` job 5-minute timeout unmeasured in CI.

## Nits

Engine doc “all-dirty past the contract’s path bound” — adapter takes fdu’s combined
impact (fdu_inventory.py:1955), so all-dirty at fdu’s 256 paths.
Makefile/docs say plain `uv run --frozen` uninstalls fdu — on uv 0.11.32 only --exact or
uv sync does.
no-build-package governs this repo’s uv runs, not a user’s uv tool install;
fix the supply-chain wording.
entries_observed counts files only (fdu_inventory.py:730) vs Python all entries;
freshness fresh while discovering and at a budget stop vs Python partial.
Peak memory 300k: 626 vs 365 MB (record).
`empty=None` with totals set contradicts 4f’s “all set together” wording — reconcile the
rule text.

## Outside both layers

Python watcher dies when a directory is replaced by a file of the same name
(_refresh_path catches only FileNotFoundError, python_inventory.py:2866-2873) → sent to
layer 4h.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
