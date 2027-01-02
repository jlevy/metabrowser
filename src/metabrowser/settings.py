"""Centralized configuration constants for metabrowser.

Single source of truth for every tunable in the browser plane.
Importing from here (instead of defining constants inline in
the module that uses them) keeps the surface visible and makes
future env-var overrides a one-place change.

Convention for now: hard-coded defaults. If environment overrides become
useful, centralize their parsing here instead of scattering direct
``os.environ`` reads across the package.

The :func:`client_settings_dict` helper exposes the JS-relevant
subset to the client via the index template. The Python
constants below are the source; the client never duplicates a
value, it reads it from ``window.METABROWSER_SETTINGS``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from metabrowser.capabilities import Capabilities, get_capabilities
from metabrowser.file_extensions import (
    SYNTAX_LANGUAGE_BY_BASENAME,
    SYNTAX_LANGUAGE_BY_EXTENSION,
)
from metabrowser.file_type_filters import (
    FILE_TYPE_GROUP_DISPLAY_ORDER,
    FILTER_TYPE_PRESETS,
    serialize_distribution_colors,
    serialize_file_type_registry,
)
from metabrowser.gz_io import serialize_compression_codecs
from metabrowser.keymap import serialize_reserved_shell_keys

# ── Server port ──────────────────────────────────────────────

# Canonical port for metabrowser (serve + browse tunnel endpoint).
# Single source of truth — do not hardcode 8411 anywhere else.
DEFAULT_BROWSER_PORT = 8411

# ── Diagnostics ──────────────────────────────────────────────

# Shared cutoff for slow-request warnings and slow background-helper summaries.
# Routine details stay behind DEBUG without obscuring failures.
SLOW_OPERATION_LOG_SECONDS = 2.0

# The level names METABROWSER_LOG_LEVEL and --log-level accept. Membership is
# checked before the name reaches ``getattr(logging, ...)``, which would
# otherwise return any module attribute: ``BASIC_FORMAT`` is a format string,
# and ``setLevel`` raises on it. Lives here rather than in ``cli.common`` so
# the server can check it without importing the CLI, and therefore typer.
VALID_LOG_LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# The ``extra`` key of a log record that records a condition the application gave a
# typed answer of its own; its value is that answer's code, such as
# ``inventory_unavailable`` (`InventoryOutcome.log`). A command that runs the application
# in process reports the answer itself, so its console shows the record's line and not
# its traceback (``command_console`` in ``cli/common.py``). A served server never enters
# ``command_console``, so its log shows the record whole, traceback and all. Lives here
# for the reason VALID_LOG_LEVELS does: the application sets it without importing the
# CLI.
ANSWERED_LOG_KEY = "answered"

# ── Document reading width ──────────────────────────────────

# New profiles read documents and boxed prose at this many logical characters per
# line. The host-wide browser preference overrides it after the reader makes a
# choice. Calibrated in headless Chrome against the default Public fontset
# (Gelasio 0.474 serif, Public Sans 0.477 sans, 15 px body): 98 logical characters
# yields ~94 average / ~98 max wrapped characters across both standalone Markdown
# documents (696.8 px text, 776.8 px wide card silhouette, matching KPress's prior
# 782.3 px card at 102) and boxed PR/issue/commit cards (701.2 px text).
DOC_MAX_CHARS_DEFAULT = 98

# ── Text preview chunking ────────────────────────────────────

# See docs/arch-large-content-rendering.md for the cost model these come from.
#
# The source view puts real text in a `white-space: pre` surface, so the
# browser never searches for wrap opportunities and layout is proportional
# to line count. Measured in Chromium 141: scrolling stays at ~33 ms at every
# size tried, and a single 2M-character minified line paints in ~70 ms. The
# old 128 KiB chunk was therefore costing 31 clicks to open a 4 MiB source
# file for no measured benefit.
# A contiguous run of added or deleted lines longer than this folds
# behind an expander in the diff view, so one large rewrite cannot bury
# the changes around it. Measured on this project's own 65-file pull
# request (13,020 changed lines in 127 runs): at 40, 42 runs fold and
# 83% of the lines start hidden, while the 85 ordinary runs — most real
# changes — are untouched. Set to 0 to disable folding entirely.
DIFF_FOLD_THRESHOLD = 40
# Lines of the run shown above the expander, so a fold always starts by
# showing what the change is before offering the rest.
DIFF_FOLD_VISIBLE = 20
# The unchanged lines one open of a hunk's gap shows (diff-view.js, `renderGapFold`), and the
# most one `view=lines` answer of the comparison route holds (builtin_plugins/diff/sidekick.py).
# A longer gap opens this many nearest its hunk, behind a bar for the rest. Measured 2026-11-24
# in headless Chrome 152 on a Mac at a load average near 140, opening the gap above a hunk of a
# 20,000-line Python file, answered in the page, through the production view and highlighter:
# 1,000 lines were all drawn 104-111 ms after the click, in batches of 100, and highlighted in
# one 14 ms lexer call, with no task of 50 ms; 2,000 took 227-232 ms, past the 200 ms an
# interaction may take, and 4,000 570-618 ms, with a 46-68 ms lexer call and a 71 ms task.
DIFF_GAP_LINES = 1000

# Full view adds unchanged lines to the patch's excerpt. The same measured text
# budgets as a gap read apply to that initial inline view. The two line limits
# serve different interactions, so a smaller Full limit need not shrink gaps.
DIFF_FULL_SOURCE_MAX_LINES = 1000
# Measured in Chrome on 2026-11-25: drawing this much plain source took 42–74 ms
# with no 50 ms task. Twice as much caused an 82–84 ms task. A gap still returns
# at least one line, even if that line alone exceeds the budget.
DIFF_LINE_ANSWER_MAX_BYTES = 512 * 1024
# One patch file, one Git file's patch, or one Git hydration batch. At this
# size, parsing a 442,000-line patch took 3.4 s and its result occupied 13.5 MB
# of JSON (2026-11-02). A file that only exceeds the batch loads separately.
DIFF_PATCH_MAX_BYTES = 8 * 1024 * 1024
# One comparison's file manifest or one parsed patch's file sections. Both
# report when entries were omitted.
DIFF_CHANGE_LIST_MAX_FILES = 2000

TEXT_PREVIEW_CHUNK_BYTES = 2 * 1024 * 1024
# Each Load more asks for twice the last chunk, capped here, so reaching a
# large file takes a handful of clicks while no single click stalls.
TEXT_PREVIEW_MAX_CHUNK_BYTES = 8 * 1024 * 1024
# Hard clamp on one request, which also bounds the decompression window for a
# compressed artifact.
TEXT_PREVIEW_REQUEST_MAX_BYTES = 16 * 1024 * 1024
# Highlight.js tokenization plus attached-DOM layout creates one span per token.
# Chromium 141 measurements in docs/arch-large-content-rendering.md put representative
# 512 KiB sources at 0.34–1.14 s and 29k–170k spans; 2 MiB reaches 1.48–4.45 s
# and 117k–682k spans. The shell performs this work after first paint and keeps
# the loaded syntax-highlighted prefix at or below this bound.
SYNTAX_HIGHLIGHT_MAX_BYTES = 512 * 1024

# ── Inventory provider walker ────────────────────────────────

# Deepest directory level a depth-bounded read descends to by default: an event
# snapshot at a scope other than root-depth-2, and ``walk_tree`` and the ``walk``
# library when no depth is given. The opened provider itself discovers without a
# depth limit.
INVENTORY_MAX_DEPTH = 20
# The built-in default discovery budget, overridden only by the operator setting
# ``inventory_max_files`` (``user_settings.py``): the most regular files discovered per served
# root (``DiscoveryBudget.max_files``). It bounds the memory the retained index holds
# and the time a first walk takes. Discovery streams entries as it finds them, so
# routes answer from a partial index at once; this is where it stops. At the cap the
# provider reports partial coverage with a resource-budget issue, keeps what it found
# readable, and stops observing the tree; see "The Cap" in
# docs/project/architecture/arch-inventory-provider.md. docs/benchmark-scale.md measures
# walk times.
INVENTORY_MAX_FILES = 1_000_000
# One provider read may materialize this many tree rows. Complete route and event
# snapshots follow version-pinned pages, so this bounds individual projection work
# without truncating the response. It is deliberately separate from ``max_files``:
# the latter is a discovery coverage budget and can be two orders of magnitude larger.
INVENTORY_TREE_PAGE_ROWS = 4_096
# Not read by anything: ``walker.py`` re-exports it as ``DEFAULT_REFRESH_TTL_S``,
# and no idle re-walk of old entries exists.
INVENTORY_REFRESH_TTL_S = 600.0

# Walker-emit batch size. The initial scan generates one upsert
# per file and dir; emitting them as individual fs.change events
# would produce ~500k events for a large repo and overflow every
# subscriber's queue. Batching ~256 ops per event keeps the
# event count to a few thousand while letting the UI still see
# the tree fill in incrementally.
INVENTORY_WALKER_EMIT_BATCH = 256

# ── /api/events SSE transport ────────────────────────────────

# The event bus's ring buffer assigns process-wide event ids and keeps this many
# recent envelopes for diagnostics. It is never replayed: every connection, a
# reconnect included, starts from a fresh coherent snapshot.
SSE_RING_BUFFER_CAPACITY = 5_000

# Per-connection bounded queue. Overflow replaces stale deltas with
# a resync marker, and the browser reconnects for a fresh snapshot.
# This bound protects one connection; bus-level fanout governs
# delivery across connections.
SSE_PER_CONNECTION_QUEUE_SIZE = 1_024

# The inventory's change-queue size (``InventoryConfig.change_queue_size``): it bounds
# the provider's change history and subscriber queue and the coordinator's relay queue
# and history, which the event bus reads once and fans out to every connection. The
# walker batches its upserts, but large roots and watcher bursts can still fill a
# queue. Overflow becomes one reset, so browsers refresh from authoritative snapshots
# rather than lose live updates silently.
SSE_BUS_INVENTORY_QUEUE_SIZE = 4_096

# Heartbeat cadence — long enough to keep proxies alive; short
# enough that a stalled producer is noticed quickly client-side.
SSE_HEARTBEAT_INTERVAL_S = 15.0

# Worker-pool size for asyncio's default executor. Provider reads and cache-served
# /api/tree and /api/recent calls run via asyncio.to_thread; the default pool (~12)
# queues them behind activity stat storms. Under the GIL more workers buy queueing,
# not parallelism.
DEFAULT_EXECUTOR_WORKERS = 64

# ── Active-file tracker ──────────────────────────────────────

# Cadence at which the active-file tracker probes .logs/.state
# entries to refresh their fingerprint. The live stream and
# compatibility snapshot use the same activity cadence.
ACTIVE_TRACKER_INTERVAL_S = 5.0

# How many candidates one tick of the tracker's rotating sweep probes, beyond the
# files it shows as active and the ones whose catalog facts just changed. It bounds
# what an idle server pays per tick, and it sets how long a write that no watcher
# reports can wait for its badge: one tick while the candidates fit in one sweep,
# otherwise one tick per this many candidates (150 s for 30,000 at the 5 s cadence).
# A write the watcher reports does not wait for the sweep.
#
# Measured with devtools/measure_active_tracker_tick.py on 30,000 trackable files (M1
# Pro, load average 250 to 330, so CPU time rather than wall time): a probe costs about
# 10 µs of CPU, and an idle tick took 3.0 ms at 250, 9.8 ms at 1,000, 37.8 ms at 4,000,
# and 291 ms at 30,000. 1,000 is 0.2% of one core at the 5 s cadence. Before the sweep,
# a tick probed every candidate and looked a process up for every log: 2.1 to 2.6 s on
# 3,000 folders of 5 logs and 5.4 to 7.2 s on 300 folders of 95, the same 30,000 files.
ACTIVE_TRACKER_SWEEP_FILES = 1000

# Files unchanged for this many polls drop their ``active=true``
# flag. ~30 s of inactivity tags a file as quiet again.
ACTIVE_TRACKER_QUIET_POLLS = 6

# ── Recent view ──────────────────────────────────────────────

# Cluster threshold as a fraction. A bucket clusters when
# (max_age - min_age) / max_age <= this. 5 % is tight enough
# that mixed-age dirs stay expanded but loose enough that the
# run-dir write-storm pattern collapses cleanly.
RECENT_CLUSTER_PCT = 0.05

# "Live" is the same recent-mtime window for every file. Specialized
# log tracking still owns active badges and live tailing, but it does
# not change filter membership.
LIVE_FILE_WINDOW_S = 90.0

# Window keys (UI choices) and their seconds-back values; ``None``
# means unbounded ("all"). Both the server endpoint and the
# browser read from this dict.
RECENT_WINDOW_SECONDS: dict[str, float | None] = {
    "live": LIVE_FILE_WINDOW_S,
    "1h": 60 * 60,
    "24h": 24 * 60 * 60,
    "7d": 7 * 24 * 60 * 60,
    "30d": 30 * 24 * 60 * 60,
    "all": None,
}

RECENT_DEFAULT_WINDOW = "24h"
# What bounds this is not first render — it is that the client
# re-clusters the whole result on every ``fs.change`` burst, debounced
# to ``RECENT_RECLUSTER_DEBOUNCE_MS``. Measured in a real browser on
# this tree (cluster + render, per burst):
#
#     2 000 →  10ms,  1.4MB HTML      10 000 →  44ms,  6.7MB
#     5 000 →  18ms,  3.4MB           20 000 →  58ms, 13.4MB
#
# At 5 000 a burst costs under a fifth of the debounce interval, so a
# dispatch writing a hundred files a second still leaves the main
# thread idle most of the time; 10 000 spends nearly half of it and
# the payload starts to matter. The cap also stopped being the thing
# that hides a user's own work once truncation learned to drop
# gitignored files first (see the Python provider's ``_recent_projection``) — it now
# only bounds how much build output rides along, so headroom here
# buys a large monorepo room for its *tracked* churn rather than more
# ``node_modules``.
RECENT_DEFAULT_LIMIT = 5_000
RECENT_MAX_LIMIT = 5_000

# Re-cluster the Recent panel at most this many times per
# second when fs.change ops are flowing. Caps render thrash on
# bursty workloads (a dispatch starting writes a hundred files
# per second).
RECENT_RECLUSTER_DEBOUNCE_MS = 100

# ── Index progress footer ────────────────────────────────────

# The left-nav crawl indicator polls a lightweight progress endpoint
# while the eager inventory walk is active. Keep the cadence human-
# visible but quiet; the server ETag buckets responses by the same
# file-count stride so unchanged buckets return 304.
# Four local reads of each status route took under 4 ms (163-byte index progress,
# 497-byte source status). Allow a busy host and the 3 s server-held page probe.
STATUS_REQUEST_TIMEOUT_MS = 10_000
INDEX_PROGRESS_POLL_MS = 1_000
INDEX_PROGRESS_UPDATE_FILES = 1_024

# Rendered directory totals should normally converge through the inventory
# event stream. If any remain pending this long, the browser records one
# correlated client/server diagnostic for that unresolved episode.
PENDING_TALLY_DIAGNOSTIC_DELAY_MS = 5_000
PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT = 20
PENDING_TALLY_DIAGNOSTIC_MAX_BODY_BYTES = 64 * 1_024

# Fallback first-paint row budget when the browser cannot measure the
# navigation viewport. Normal rendering derives the budget from the live pane.
TREE_AUTO_EXPAND_FALLBACK_ROWS = 24

# ── Folder rollup (/api/rollup) ──────────────────────────────

# Emitted-node bounds for the treemap rollup. Depth bounds the emitted
# tree only (totals stay full-subtree); ``top`` caps children per
# directory before the rest bucket; ``ext_top`` caps envelope
# extension-tally rows before the remainder row. The semantic breakdown
# independently caps No extension basenames and Other types extensions;
# the route clamps every query parameter to the corresponding maximum.
# The Treemap asks for both maxima, depth and top, and lets the node
# budget (ROLLUP_DEFAULT_NODES, or ``nodes=`` up to ROLLUP_MAX_NODES)
# bound the response: emission expands the heaviest folder first, so a
# deep or wide request spends the same node budget, on the folders that
# hold the most. The depth bounds the request, not
# what is drawn: the node budget and the map's room decide that, and a
# chain of single-folder levels can nest past twelve in a large pane.
#
# What depth does add is reach: a deep request can expand a large
# directory far down, and expanding a directory visits every child.
# Emission selects the leading ``top`` children rather than sorting
# them all (``_ordered_children`` in inventory_rollup.py). Measured on
# 2026-11-22 for a 100k-file directory at level 10, with warm
# aggregates, depth 12 and top 200: a build_rollup took a median of
# 0.36 s CPU when it sorted every child and 0.09 s when it selected,
# with byte-identical output (11 interleaved runs each). The host was
# heavily loaded (load average 245-295 on 10 CPUs), so the wall-clock
# medians, 6.9 s and 1.5 s, measure the scheduler more than the work.
ROLLUP_DEFAULT_DEPTH = 3
ROLLUP_MAX_DEPTH = 12
ROLLUP_DEFAULT_TOP = 40
ROLLUP_DEFAULT_EXT_TOP = 12
ROLLUP_MAX_EXT_TOP = 32
ROLLUP_DEFAULT_EXT_RANK = "bytes"
ROLLUP_FILE_TYPE_FILENAME_LIMIT = 20
ROLLUP_FILE_TYPE_REMAINING_LIMIT = 20
FOLDER_DISCOVERY_MAX_ENTRIES = 4_096

# Global emission budget for one rollup response, unless ``nodes=``
# names another. ``top`` bounds a single directory; a balanced tree
# multiplies per level, so this cap is what actually bounds response
# size (nodes past it become children:null lazy sentinels or fold into
# rest buckets).
#
# Measured on 2026-11-22 at depth 12, top 200, warm aggregates, encoding
# included (9 runs each; host load 230-260 on 10 CPUs, so CPU time is
# the stable figure). This repository, 35,790 files, 33,191 of them
# ignored:
#
#   nodes   unignored  unexpanded  deepest  JSON       gzip     CPU
#   1,200     804        136        5       233,625    33,325    9 ms
#   2,400   1,302        407        8       467,879    58,114   16 ms
#   4,000   1,408        464        8       762,951    93,760   23 ms
#   6,000   1,626        657        8     1,194,375   143,496   31 ms
#
# and a synthetic 138,001-file repository-like tree, unignored nodes
# 796 / 1,734 / 2,728 / 3,724 at the same budgets, 12 to 28 ms CPU.
# Most nodes were files too small for the map of the time, an element
# per cell, which fold into their folder's remainder cell: at 1,200 the
# Overview's compact map drew 118 cells on this repository and left 136
# folders unexpanded. 4,000 reaches the depth the larger budgets reach
# for about 25 ms of server CPU, so it stays the budget of a caller that
# names none, the Overview's compact map among them.
ROLLUP_DEFAULT_NODES = 4_000

# The largest budget ``nodes=`` may name, and what ``nodes=max`` asks
# for, as the Treemap view does. Measured on 2026-11-23 on this
# repository's main checkout, as for ROLLUP_MAX_TOP below, at depth 12
# with ``top`` at the budget, laid out with the canvas map's cell cap
# as it stood (PAINT_MAX_CELLS in treemap-map.js), Files metric, Show
# ignored on. Bytes are the result as the route encodes it, gzip at
# delivery.GZIP_LEVEL; CPU is one build and encode with warm aggregates,
# median of 5, on a host at load average 270-280 on 10 CPUs:
#
#   nodes   JSON MB  compact MB  gzip MB  CPU ms  cells   unexpanded  remainder  file cells
#   4,000    0.79      0.43       0.09      23    3,923     19.1%      25.9%       5.6%
#   8,000    1.57      0.82       0.19      43    7,668     12.2%      22.7%      10.3%
#   16,000   3.19      1.50       0.36      73   15,686      2.3%      20.6%      19.1%
#   24,000   4.79      2.10       0.53     100   23,135      0.7%      13.4%      27.1%
#   32,000   6.37      2.62       0.68     130   25,000      0.2%       8.5%      31.2%
#   whole    7.50      2.89       0.79     124   25,000      0.2%       8.1%      31.6%
#
# (the whole tree is 38,402 nodes; gzip is the JSON encoding's). The
# unexpanded share is gone by 16,000; past about 26,000 the map
# paints PAINT_MAX_CELLS and folds the rest into remainders, so 32,000
# is the knee: 24,000 to 32,000 draws 4 points more of the map as
# files, 32,000 to the whole tree 0.4 more. With Show ignored off the
# map asks ``ignored=exclude``, and the visible tree, 2,740 nodes,
# fits the default budget whole (0.51 MB JSON, 0.21 MB compact, 9 ms).
# The browser's parse and layout at this size is measured separately,
# in the WebKit gate's treemap case.
ROLLUP_MAX_NODES = 32_000

# ``top=max`` asks for no per-directory cap but the node budget's share:
# a directory may emit up to the fraction of its own subtree that the
# budget left is of the subtrees still waiting to expand
# (``_emit_limit`` in inventory_rollup.py), so a flat folder early in
# the heaviest-first order cannot spend the budget the ones after it
# need, and a budget that covers the tree emits all of it. ``top`` can
# never usefully pass the budget, so its maximum is the budget's.
#
# Measured on 2026-11-23 on this repository's main checkout (38,818
# entries, 35,790 files, 2,740 entries visible) with the production
# build_rollup at depth 12, laid out by the production layout at
# 1223x587 with a cell floor of 0.5 px and no cell cap, Files metric,
# Show ignored on, by the replay the dense treemap research describes
# (docs/project/research/research-2026-11-22-dense-treemap-rendering.md,
# "Rollup Budget on This Repository"). Share of the map in unexpanded folders /
# remainder cells / file cells, in percent:
#
#   nodes   top 200 (before)   top = budget     budget share
#   4,000   51.9 /  8.9 /  6   64.4 / 2.1 /  7  19.1 / 25.9 /  6
#   8,000   36.4 /  9.5 / 11   54.2 / 0.1 / 13  12.2 / 22.7 / 10
#   16,000  19.6 /  9.6 / 18   30.1 / 0.2 / 23   2.3 / 20.5 / 19
#   32,000   0.4 /  9.6 / 30    6.4 / 0.0 / 37   0.2 /  5.9 / 35
#   whole    0.2 /  9.6 / 31    0.2 / 0.0 / 41   0.2 /  0.0 / 41
#
# The share has the least area in unexpanded folders, and in unexpanded
# folders and remainders together, at every budget; a cap of 200 keeps
# 9.6% in remainders however large the budget, and raising ``top`` to
# the budget alone leaves the most unexpanded. It draws up to 4 points
# less of the map as files than ``top`` at the budget, which spends the
# budget on the files of the first folders it reaches. A share by
# subtree weight, or one with a floor of 10, 40, or 200 children, left
# more unexpanded at every budget below the whole tree. The same
# responses with Show ignored off, at 4,000 nodes: 7.2 / 5.8 / 58 with
# the share, 25.8 / 14.7 / 37 before, and 33.4 / 0.0 / 48 with top at
# the budget. A share of all entries alone
# left 10.8% unexpanded with Show ignored on, but 0.6 / 55.7 / 14 with
# it off, so a response that carries ignored entries shares by both
# populations and takes the larger.
ROLLUP_MAX_TOP = ROLLUP_MAX_NODES

# Trailing debounce for treemap refresh after inventory change events;
# read by the SDK's watchRollup.
ROLLUP_WATCH_DEBOUNCE_MS = 1_000

# Encoded rollup bodies retained for reuse, keyed by ETag. One open folder
# view asks for a handful of shapes at once (the Overview totals, the file-type
# breakdown, the treemap at its own depth), and several tabs on the same folder
# ask for the same ones, so a cache of a few entries covers the repeats.
#
# ROLLUP_BODY_CACHE_BYTES bounds the bytes beside the entries. A body is
# capped by its node budget regardless of tree size, and the largest a
# request may ask for is ROLLUP_MAX_NODES in the JSON encoding: 6.37 MB
# on this repository at 32,000 nodes, about 200 bytes a node (the table
# above). Eight of those would hold 51 MB. The shapes a folder's views
# ask for together are smaller: the Treemap's at the maximum in the
# compact encoding, 2.62 MB, the Overview's map at the default budget,
# 0.79 MB, and the tally-only breakdown, a few kilobytes. 16 MiB holds
# that set for four folders, or two of the largest bodies with one set
# beside them, against the 6 MB ceiling of eight 4,000-node bodies
# before the budget rose. A body larger than the bound is not retained,
# since keeping it would evict every other.
#
# This is a settled-index optimization. During a scan the revision has already
# moved by the time a body is stored, so every stored body is unreachable the
# moment it lands; the reuse shows up once the crawl finishes. Superseded
# bodies age out by insertion order rather than needing to be swept.
ROLLUP_BODY_CACHE_ENTRIES = 8
ROLLUP_BODY_CACHE_BYTES = 16 * 1024 * 1024


# ── Git graph panel ──────────────────────────────────────────

# Every ``/api/git/`` handler spawns ``git`` on a request path, so each
# invocation is bounded twice: by wall clock and by how much stdout we
# are willing to buffer. A repository large enough to exceed either is
# reported as a failure rather than being allowed to stall the loop or
# grow the resident set without limit.
GIT_SUBPROCESS_TIMEOUT_S = 15.0
GIT_SUBPROCESS_MAX_BYTES = 32 * 1024 * 1024

# Commits per ``/api/git/log`` page. The default is sized so the first
# page fills a tall panel with room to scroll before the second request;
# the max is the clamp applied to a caller-supplied ``limit``.
GIT_LOG_DEFAULT_LIMIT = 250
GIT_LOG_MAX_LIMIT = 1_000

# Budgets for the v0.9 continuous-history implementation. The evidence and
# derivation live in ``explorations/git-history/README.md``. They are frozen
# before the continuation and virtual-window mechanisms so neither phase can
# choose a convenient unmeasured limit while it is being implemented.
GIT_HISTORY_WINDOW_MAX_ROWS = 256
GIT_HISTORY_WINDOW_OVERSCAN_ROWS = 64
GIT_HISTORY_PAGE_CACHE_PAGES = 8
GIT_HISTORY_SEGMENT_REBASE_PX = 8_000_000
GIT_HISTORY_SESSION_IDLE_TTL_S = 300.0
GIT_HISTORY_SESSION_MAX_ENTRIES = 8
# Walks match the session-entry bound so an active tab can never have its
# live walk evicted by another tab short of the registry itself being
# full. A lower ceiling (originally 2) made a third tab evict an active
# walk and thrash every open tab through 410-and-replay recovery. The
# measured 10,000-commit walk holds 16.9 MiB of Git-child RSS, so eight
# concurrent walks bound at roughly 135 MiB, transient and TTL-reaped.
GIT_HISTORY_SESSION_MAX_WALKS = 8
# Measured for one GIT_LOG_DEFAULT_LIMIT page (largest observed
# accumulation 114,071 bytes, merge-heavy corpus). Sessions scale this
# linearly with their page size, so a route-legal ``limit`` up to
# GIT_LOG_MAX_LIMIT stays inside the budget instead of failing.
GIT_HISTORY_SESSION_PARSER_MAX_BYTES = 128 * 1024
# Per session, not global: GIT_HISTORY_SESSION_MAX_ENTRIES sessions each
# get this budget, so the aggregate ceiling is 512 MiB. The spool lives in
# ``tempfile.gettempdir()``, which is tmpfs on many Linux distributions —
# there this bounds RAM rather than disk. Both are transient: the reaper
# reclaims an idle session and shutdown releases every spool.
GIT_HISTORY_SESSION_MAX_STORAGE_BYTES = 64 * 1024 * 1024

# Changed files returned by ``/api/git/commit/{revision}``. A commit that
# touches more than this reports ``files_truncated`` rather than being
# silently shortened.
GIT_COMMIT_MAX_FILES = 1_000

# UTF-8 bytes of a commit message's body that ``/api/git/commit-markdown/{revision}``
# renders as Markdown; a longer body shows as written. Git's trailer block is outside the
# bound: it is split off and answered as written, not rendered, so only the prose before
# it counts (``git/message.py``). The bound a pull request's description has
# (``MAX_BODY_BYTES`` in ``builtin_plugins/github/pull_record.py``, which
# ``tests/test_git_commit_message.py`` pins this to), since the two render through the
# same path. Measured 2026-11-18 on this
# repository's 4,673 commits: the largest body is 9,105 bytes (p99 2,503, median 357), and
# KPress's render and the allowlist took about 50 ms in process for 64 KiB of these bodies
# (12 ms for 9 KiB, 190 ms for 256 KiB; Apple M1 Pro, load average 22), far inside the
# Markdown child's deadline (``diff/markdown_projection_worker.py``).
GIT_COMMIT_BODY_MARKDOWN_MAX_BYTES = 64 * 1024

# Repository identity (root, HEAD, capability) is stable between commits
# but must not go stale across a checkout. Short TTL, same shape as the
# gitignore checker cache in ``tree.py``. Unborn HEAD entries bypass the
# cache so the first commit appears immediately.
GIT_REPO_INFO_TTL_S = 5.0

# Past the TTL an identity is kept while the refs' state (``git/ref_state.py``) is
# unchanged, which covers HEAD, the refs, the repository's configuration files, the
# ``.git`` entry, and the owners of the served root, ``.git`` and the Git directory. It
# is kept this way only for a repository the reader owns; any other keeps the TTL. The
# state does not cover the Git installation or the reader's global and system
# configuration, so an identity this old is rediscovered in the background, off the
# request that found it. Requests keep the old identity until that discovery ends, so
# such a change shows within this age plus one TTL plus one discovery, about 65 s. A
# correctness bound rather than a cost bound: the rediscovery is three Git processes,
# which cost a request about 55 ms at the server when it paid them inline (exp-081 and
# the contention sweep after it). It is also how long a repository past the state's
# entry bound is not walked again (``MAX_REF_ENTRIES``).
GIT_REPO_INFO_MAX_AGE_S = 60.0

# Client-side pacing for the hover card and speculative commit prefetch. The card is
# backed by the same commit-detail request the detail view uses, so a fast drag across
# the graph must not issue one request per row. Pointer-hover intent latency measured in
# ``explorations/performance-loop/click-audit.mjs`` lands a hover-to-click within
# ~80-120 ms, so 60 ms filters rapid row drags while still starting hover prefetch before
# the click lands (the earlier 300 ms delay missed pointer-hover prefetch entirely).
GIT_HOVER_DEBOUNCE_MS = 60

# Client-side pointer-hover delay before prefetching a file row in the Files tree.
# Matches ``GIT_HOVER_DEBOUNCE_MS`` for the ~80-120 ms hover-to-click window measured in
# ``explorations/performance-loop/click-audit.mjs``.
FILE_PREFETCH_HOVER_DELAY_MS: Final[int] = 60

# Bounded in-memory LRU cache ceiling for ``GET /api/counterpart`` answers keyed by
# ``(root_id, head_oid, origin_refs_stamp, page, view)``. Each entry holds ~300 bytes
# (under 100 KB total at the ceiling).
COUNTERPART_CACHE_ENTRIES: Final[int] = 256

# Bounded client-side commit-detail cache, shared by the hover card and
# the detail view so hovering then selecting a row is one request.
GIT_DETAIL_CACHE_SIZE = 200

# Characters of comparison JSON the Commits panel keeps, so a revisited
# commit's diff mounts with no request. Measured 2026-11-11 over this
# repository's last 200 commits, merges included: 28 KB at the median,
# 203 KB at the 90th percentile, and 3.3 MB at the largest, 28 MB in all.
# The parsed answer holds 0.97 to 1.66 times its JSON length in V8's heap
# (five answers from 28 KB to 3.3 MB, here and in review B of #368), so the
# heap this bounds is up to about 27 MiB. It keeps about eighty
# 90th-percentile commits, and one answer may take a quarter of it.
GIT_COMPARISON_CACHE_BYTES = 16 * 1024 * 1024

# ── File ages on a Git revision (git/file_ages.py, git/file_ages_service.py) ──────────

# Wall time one ``git last-modified -r -z`` read may take before it is cut and the files it
# had not reached stay undated. A background job, so no request waits on it. It bounds the
# read of the history and nothing else: a read derived from an ancestor and, when it must,
# the cold read that follows it each have their own; the blob index, the probes that find an
# ancestor (`merge-base`, `rev-list --count`), and the read of the commit times run before or
# after it, each under the 15 s `GIT_SUBPROCESS_TIMEOUT_S` of a store read, so a whole job can
# take about this long again. Measured
# 2026-11-20 with Git 2.56.1 on four local histories, best of three, on a machine at load
# average 80 to 100 (so every figure is a ceiling): 0.24 s for 799 files over 2,214
# commits; 2.0 s for 2,350 over 4,818; 3.0 s for 12,836 over 10,881; 13.6 s for 35,824
# over 11,899. The time follows the files a history still has to date, not the commits:
# the 35,824-file history took 4.5 times the 12,836-file one over about the same commits.
# 45 s is three times the slowest of those, so a history of about 100,000 files over the same
# depth is read whole, and a larger one is cut and says so. It stays under the 60 s a one-shot
# command waits for the index (`INDEX_READY_TIMEOUT_S` in `cli/asgi_client.py`), so a cut read
# is printed as partial and does not time the command out. Writing a commit-graph with
# ``--changed-paths`` first was measured too and did not help (2.27, 5.9, and 16.0 s for the
# same three, against 2.0, 3.0, and 13.6 without), so no store is given one. A one-level
# read, ``git last-modified <commit>``, took 0.04 to 0.13 s on every one of them.
GIT_AGES_TIMEOUT_S = 45.0

# Answers kept, one per commit, across every revision the process has shown. One is each
# file's name and an 8-byte time, about 95 bytes a file (measured 2026-11-20 on this
# repository's 2,394 files, whose paths average 46 bytes, with tracemalloc, the names held as
# their own objects as a kept answer holds them): 3.4 MB for the 35,824-file history above,
# so eight are about 27 MB. A branch switch back to a revision shown a moment ago is a
# lookup, and an answer for a commit whose ancestor is kept, with no merge between, reads
# only the commits since it.
GIT_AGES_CACHE_REVISIONS = 8

# How long a revision whose read failed is left alone before a page asks again, so a
# failing Git is run once per interval and not once per poll.
GIT_AGES_RETRY_AFTER_S = 30.0

# How long an answer cut by the budget is served before the next request reads again. A
# history that was cut once will be cut again unless the machine was busy, and a read is
# 45 s of Git, so this is five minutes and not 30 s: a judgment, not a measurement.
GIT_AGES_CUT_RETRY_AFTER_S = 300.0

# Reads that may run at once, across every revision the process shows; the next waits, and
# its page sees the state dating. A read is a Git process whose memory follows the history:
# `git last-modified -r -z HEAD` peaked at 254 MB resident on the 35,824-file, 11,899-commit
# history above and at 87 MB on this repository's 2,394 files (`/usr/bin/time -l`, Git 2.56.1,
# 2026-11-20). Time did not limit it: on a 10-core machine at load average 5, one read of the
# large history took 1.9 s, and 2, 4 and 8 at once took 1.6, 1.6 and 1.7 to 1.8 s each. So the
# bound is memory: two keep the worst case near half a gigabyte.
#
# A served pin has one revision, and leaving it cancels its read (`GitRevisionSubject.aclose`),
# so no served flow holds two reads at once: the bound is a defence for a caller that asks for
# several revisions' ages, and only the service's own tests reach it.
GIT_AGES_MAX_CONCURRENT_READS = 2

# Client polling of a read in progress, in milliseconds: one job with one end, so quicker than
# the inventory's index progress poll. A poll of an answer that is already there costs the
# server 0.3 ms in process on this repository's 2,424 files (median of 60, 2026-11-20), and
# 3 to 7 ms over HTTP on a 40,000-file history (review A of #652), so 500 ms is a few
# thousandths of one core for the seconds a read takes.
GIT_AGES_POLL_MS = 500

# How long a page keeps asking for a read before it gives up, in milliseconds: four reads'
# budgets. One job can take two of them, a read derived from an ancestor and the cold read
# it falls back to, and three store reads of up to `GIT_SUBPROCESS_TIMEOUT_S` more (the
# names, the ancestor probes, the commit times): 135 s at the defaults. A job that waits for
# a slot behind others takes longer than that, and a page that has stopped asking shows what
# it has until it is reloaded.
GIT_AGES_WATCH_GIVE_UP_MS = int(GIT_AGES_TIMEOUT_S * 4 * 1000)

# ── Repository Pulse (git/pulse.py) ──────────────────────────

# Maximum commits scanned in one streaming ``git log`` header walk for ``/api/git/pulse``.
# Measured 2026-12-20 on Apple M1 Pro (Git 2.56.1, host load avg 9–29) across small (200
# commits: 16.9 ms), medium ``jlevy/metabrowser`` (7,252 HEAD: 222.6 ms; 13,915 scope=all:
# 448.0 ms), large 50k linear streaming (580.9 ms, 24.1 MiB Git RSS) and realistic 50k with
# 10% merges & ~450 B bodies (916.5 ms, 33.2 MiB Git RSS), and XL 150k streaming (1,911.3 ms,
# 59.1 MiB Git RSS). At 100,000 commits a streaming walk takes ~1.2–1.9 s typical (~3.2 s
# heavy-merge worst case, 5x under ``GIT_SUBPROCESS_TIMEOUT_S``) with O(64 KiB) stdout RAM
# and ~40–65 MiB Git RSS; walking ``-n (PULSE_MAX_COMMITS + 1)`` detects truncation in one
# pass.
PULSE_MAX_COMMITS: Final[int] = 100_000

# In-stream progress publication stride (commits) inside one streaming ``git log`` walk.
# Measured 2026-12-20 on the 50k synthetic fixture: 1,000 commits streamed in 36.6 ms,
# 2,000 in 49.6 ms (381 KB), and 5,000 in 103.9 ms. Using 2,000 as the in-stream checkpoint
# stride publishes ``commits_scanned`` quickly on large repos without paying a second Git
# subprocess spawn or re-walk.
PULSE_PREFIX_COMMITS: Final[int] = 2_000

# Maximum commits in a bounded window before ``include_churn=1`` refuses to spawn
# ``git diff --shortstat --no-renames``. Measured 2026-12-20 on ``jlevy/metabrowser``:
# 24h (22 commits) = 81.1 ms, 7d (53) = 127.3 ms, 30d (2,502) = 525.4 ms, 90d (6,322) =
# 602.5 ms (1,101.3 ms with rename detection), and 1y (7,252) = 409.3 ms. Capping at 10,000
# covers every bounded window on medium repositories while short-circuiting mega-repo windows.
PULSE_CHURN_MAX_COMMITS: Final[int] = 10_000

# Maximum commits in a requested window before ``GET /api/git/pulse/commits`` declines
# per-commit ``git log --no-renames --numstat`` aggregation and returns
# ``available=False, reason="over_cap"``.
# Measured 2026-12-23 on Apple M1 Pro (Git 2.56.1, host load avg 22–34) comparing plain
# ``git log --no-renames --numstat`` (merges emit ``is_merge=True`` without double-counting
# merged branch lines) against ``--diff-merges=first-parent`` (2.4–4x slower on merge-heavy
# real history and double-counting merged branch diffs):
#   - Small synthetic repo (47 commits, incl. root, binary, merge): 26.8 ms median,
#     13.6 KB JSON.
#   - Large synthetic 55k-commit repo (~10% merges): n=200 -> 38.4 ms (57.8 KB JSON),
#     n=300 -> 59.7 ms (86.7 KB), n=500 -> 49.4 ms (144.4 KB), unbounded 54,999 ->
#     1,844.8 ms (15.9 MB JSON).
#   - Medium real repo ``jlevy/metabrowser`` (7,300 HEAD commits, 66 merges in last 200):
#     24h (19 commits) = 234.2 ms (6.5 KB JSON), 7d (65) = 499.0 ms (22.5 KB),
#     n=50 = 290 ms / 318 ms CPU (17.3 KB), n=100 = 623 ms / 571 ms CPU (34.3 KB),
#     n=200 = 970 ms / 918 ms CPU (67.1 KB; 2,334 ms / 1,720 ms CPU with
#     ``--diff-merges=first-parent``), n=300 = 1,931 ms / 1,276 ms CPU (99.5 KB),
#     n=500 = 3,947 ms / 2,207 ms CPU (164.7 KB), 30d (1,752) = 19,737 ms (583.4 KB),
#     90d (5,971) = 12,175 ms (2.0 MB).
# Capping at 200 stays sub-second even on heavy real repositories (~15x under
# ``GIT_SUBPROCESS_TIMEOUT_S``), sub-40 ms on small and 50k synthetic fixtures, ~67 KB
# serialized JSON, and >=4–6 px per bar in the timeline chart.
PULSE_COMMIT_BARS_MAX_COMMITS: Final[int] = 200

# Concurrent background pulse walks across the process. Mirrors
# ``GIT_AGES_MAX_CONCURRENT_READS = 2``; measured 2026-12-20 on the realistic 50k fixture:
# 1 walk = 761.1 ms (~33.2 MiB RSS), 2 concurrent = 851.0 ms combined (~66.3 MiB RSS),
# 4 concurrent = 807.2 ms (~132.6 MiB RSS). Two slots allow simultaneous ``default`` and
# ``all`` indexing for one served repository without RSS storms under rapid ref switches.
PULSE_MAX_CONCURRENT_READS: Final[int] = 2

# Cooldown after a failed pulse walk before polling retries Git, matching
# ``GIT_AGES_RETRY_AFTER_S`` so a failing repository does not spin-loop on polls.
PULSE_RETRY_AFTER_S: Final[float] = 30.0

# Shared preview-row limit across Overview's summary lists (contributors, branches,
# releases, and recent activity), keeping peer cards visually balanced above the README
# and matching ``OVERVIEW_PREVIEW_LIMIT`` in ``builtin_plugins/folder/repo-pulse-panel.js``.
OVERVIEW_PREVIEW_LIMIT: Final[int] = 4

# Top contributors returned on Overview's compact Repository Pulse digest.
OVERVIEW_TOP_CONTRIBUTORS: Final[int] = OVERVIEW_PREVIEW_LIMIT

# Recent activity rows returned on Overview's compact Repository Pulse digest.
OVERVIEW_RECENT_ITEMS: Final[int] = OVERVIEW_PREVIEW_LIMIT

# Page size defaults and cap for ``GET /api/git/contributors``.
# Measured 2026-12-20: 50 rows with 52–90 bucket sparklines serialize to 35–41 KB JSON
# (0.26–0.30 ms); 200 rows serialize to 141–164 KB (~1 ms, well under route_memo's 2 MiB
# entry cap) while eliminating GitHub's 100-contributor ceiling.
PULSE_CONTRIBUTORS_DEFAULT_LIMIT: Final[int] = 50
PULSE_CONTRIBUTORS_MAX_LIMIT: Final[int] = 200

# Recent commit bounds for ``GET /api/git/contributor``. Measured 2026-12-20 on
# jlevy/metabrowser (7,270 commits): limit=10..50 takes 16–60 ms for active authors and
# 132–136 ms worst-case for 1-commit authors; default 10 matches the profile panel spec.
CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT: Final[int] = 10
CONTRIBUTOR_RECENT_COMMITS_MAX_LIMIT: Final[int] = 50

# Non-merge commits scanned by ``git log --no-renames --name-only --no-merges`` for
# ``GET /api/git/contributor`` top touched directories. Measured 2026-12-20 on
# jlevy/metabrowser: N=50 -> 60–92 ms (22–26 KB), N=200 -> 139–199 ms (87–139 KB, top-4
# dirs match N=1000), N=500 -> 312–369 ms (203–234 KB), N=1000 -> 409–598 ms (391–424 KB).
CONTRIBUTOR_AREAS_MAX_COMMITS: Final[int] = 200
CONTRIBUTOR_AREAS_TOP_LIMIT: Final[int] = 10

# Maximum commit OIDs or logins resolved in one 1-point batched GraphQL query.
# Measured 2026-12-20: 20 aliases with ``fragment ContributorUserFields`` lex in 0.43 ms
# (2.8 KB query), stay strictly within GitHub's 1-point (<=100 node) bucket even under
# conservative node accounting, and fit inside a 4 KiB POST body for SHA-256 OIDs.
CONTRIBUTOR_PROFILE_BATCH_SIZE: Final[int] = 20

# Freshness TTL for mutable GitHub user profile rows in ``contributor_profiles``.
# Bio/company/location/website/avatar change rarely relative to repo standing (300 s);
# 1 hour keeps revisits free while explicit user Refresh (``retry: true``) bypasses TTL.
# Immutable ``commit_attributions`` never expire on TTL.
CONTRIBUTOR_PROFILES_TTL_S: Final[float] = 3600.0

# ── Unified Activity Updates (updates/) ──────────────────────

# Fixed UTC-aligned span width (seconds) for server-side activity clumping
# (``epoch // UPDATES_SPAN_S * UPDATES_SPAN_S``). Every clumped ``UpdateRow`` stays
# strictly inside one UTC hour so clumping is local (resumable at span boundaries),
# append-only (preserving ``since`` and ``id`` while a burst is open), and capped.
UPDATES_SPAN_S: Final[int] = 3_600

# Default consecutive-change burst gap (seconds) for clumping repeated updates on one
# subject (such as branch pushes). Individual sources may pass a source-specific gap
# (for example, 900 s for branch pushes and 1,800 s for comment threads).
UPDATES_GAP_S: Final[int] = 900

# Page size default and upper bound for ``GET /api/updates``.
# Measured 2026-12-21 on mixed standalone/burst/squash-merge workloads (500 to 5,000
# changes, 1.58–18.39 ms pure clumping): 50 rows serialize to ~25 KB JSON (matching
# ``PULSE_CONTRIBUTORS_DEFAULT_LIMIT``) and 200 rows serialize to ~101 KB JSON, well
# inside ``route_memo.MAX_ENTRY_BYTES`` (2 MiB).
UPDATES_DEFAULT_LIMIT: Final[int] = 50
UPDATES_MAX_LIMIT: Final[int] = 200

# Maximum inline ``Reference`` members retained on one ``UpdateRow`` in ``GET /api/updates``.
# Larger bursts set ``members_truncated = True`` and remain expandable via
# ``GET /api/updates/item``.
UPDATES_MAX_MEMBERS: Final[int] = 20

# Maximum inline subsumed ``EventRow`` entries retained on one ``EventRow.associated`` in
# ``GET /api/updates``. Larger parent events (such as a 5-PR landed stack carrying 15
# transitive member PR, merge commit, and branch-deletion events) set
# ``associated_truncated = True`` and resolve in full via ``GET /api/updates/item?type=event``.
UPDATES_INLINE_ASSOCIATED_MAX: Final[int] = 12

# Maximum commit rows per composed span. Existing measurements on 7,281 default
# commits put a span at ~220 KB of Git metadata. Indexing the pinned walk uses the
# Pulse walk ceiling and the common Git stdout limit independently of this bound.
UPDATES_COMMITS_CAP: Final[int] = 1_000

# Maximum ref events emitted per ``GET /api/updates`` request from ``git for-each-ref``.
# Measured 2026-12-21 on ``jlevy/metabrowser``: ``for-each-ref --sort=-creatordate``
# across 1,451 refs runs in 62.6 ms median (62.3–67.6 ms, 312 KB).
UPDATES_REFS_CAP: Final[int] = 200

# Consecutive-change burst gap (seconds) for clumping pull-request and issue comment
# threads in ``GET /api/updates``. Thirty minutes groups one active review conversation
# while separating distinct discussion rounds.
UPDATES_COMMENT_GAP_S: Final[int] = 1_800

# Automatic freshness TTL (seconds) for cached GitHub ``/activity`` and ``/events``
# snapshots in ``repo_ops`` (``repo_activity:<reader>``;
# ``builtin_plugins/github/activity.py``). Three minutes comfortably exceeds GitHub's
# default 60 s ``X-Poll-Interval`` while respecting any larger ``X-Poll-Interval``
# header GitHub returns; revisits use conditional ETags (``304 Not Modified`` = 0
# rate-limit points).
REPO_ACTIVITY_TTL_S: Final[float] = 180.0

# Rolling cap for normalized ``/repos/{o}/{r}/activity`` rows retained per reader in
# ``repo_ops`` (``repo_activity:<reader>``; ~35 KB JSON, well inside the 128 KiB payload cap).
REPO_ACTIVITY_MAX_ITEMS: Final[int] = 150

# Rolling cap for normalized high-signal ``/repos/{o}/{r}/events`` rows retained per
# reader in ``repo_ops`` (``repo_activity:<reader>``; ~40 KB JSON, well inside the 128 KiB
# payload cap).
REPO_ACTIVITY_EVENTS_MAX_ITEMS: Final[int] = 150

# Bounded SQLite scan limit over ``pulls`` via ``pulls_updated_number`` for pull-request
# lifecycle events and window velocity KPIs in ``builtin_plugins/github/activity.py``.
# Measured 2026-12-21 on macOS WAL SQLite catalogs of 50,000 and 250,000 pull requests:
# ``SEARCH/SCAN pulls USING INDEX pulls_updated_number`` at LIMIT 2,000 runs in
# 0.79–1.96 ms (~8,000–20,000 SQLite opcodes), strictly O(LIMIT) independent of catalog
# size and 25x inside ``ACTIVITY_READ_OPCODES`` (500,000).
REPO_ACTIVITY_PULLS_LIMIT: Final[int] = 2_000

# Maximum repeated ``branch`` query parameters accepted by
# ``GET /api/plugin/github/activity?branch=...`` to attach linked pull-request chips via
# ``ref_pulls.ref_pulls_of`` (~0.3 ms warm LRU hit, < 1 KB JSON vs ~250–300 KB for
# ``/api/source/refs?kind=branch``). Matches the 20 active branches returned by
# ``GET /api/git/pulse``.
REPO_ACTIVITY_BRANCHES_MAX: Final[int] = 20

# Bounds for offline PR and PR-stack commit-grouping metadata on
# ``GET /api/plugin/github/activity`` (``commit_groups``). Sized just above
# ``PULSE_COMMIT_BARS_MAX_COMMITS`` (200) so every bounded commit-bar window carries
# complete PR and stack brackets (~5 KB typical 30d window, <= ~65 KB worst case at cap)
# without bloating unbounded ``window=all`` envelopes on large pull-request catalogs.
REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS: Final[int] = 250
REPO_ACTIVITY_COMMIT_GROUPS_MAX_STACKS: Final[int] = 100

# ── GitHub Releases (builtin_plugins/github/releases.py) ─────

# Automatic freshness TTL (seconds) for cached paginated GitHub Releases snapshots
# (``repo_ops`` ``repo_releases:<reader>`` + Tier 2 ``ProviderBlobStore`` ``repo_releases``).
# Matches other slow-changing repository-wide snapshots (``REPO_METADATA_FRESH_FOR_S``,
# ``LABEL_FRESHNESS_S``, ``STACK_FRESHNESS_S``): revisits use per-page conditional
# ``If-None-Match`` ETags (``304 Not Modified`` = 0 rate-limit points) and explicit user
# retry refreshes immediately unless a rate-limit hold applies.
REPO_RELEASES_TTL_S: Final[float] = 300.0

# Default and maximum page size for ``GET /api/plugin/github/releases``. Default 20
# doubles ``RepoPulseMeta``'s 10-release preview (~15–25 KiB wire JSON) while keeping
# initial Activity Releases rendering crisp; max 100 matches GitHub's REST ``per_page``
# ceiling (~80–150 KiB JSON with inline excerpts).
REPO_RELEASES_DEFAULT_LIMIT: Final[int] = 20
REPO_RELEASES_MAX_LIMIT: Final[int] = 100

# GitHub REST ``GET repos/{owner}/{repo}/releases`` page size and pagination ceiling per
# background refresh. Ten full pages fetch up to 1,000 releases (covering 100% of release
# history for typical repositories at <= 10 REST core points on a cold miss and 0 points
# on ``304`` revisits, while keeping the Tier 2 blob well under its 4 MiB byte cap with
# oversized notes >= 4 KiB spilled to ``release-notes`` blobs).
REPO_RELEASES_PAGE_SIZE: Final[int] = 100
REPO_RELEASES_MAX_PAGES: Final[int] = 10
REPO_RELEASES_MAX_ITEMS: Final[int] = REPO_RELEASES_PAGE_SIZE * REPO_RELEASES_MAX_PAGES


# ── Remote images ────────────────────────────────────────────

# The host-wide preference cookie that turns off the images of the web in untrusted
# Markdown (static/remote-images.js, which has the same key). Off unless this cookie is
# ``1``: a cookie, as the theme and reading width are, so one choice covers every server
# on this host (each folder's lands on its own port). The shell reads it on the page
# request, so the page's ``img-src`` and METABROWSER_SETTINGS agree with the reader's
# choice from the first byte, and the browser enforces it; the page never needs to read it.
BLOCK_REMOTE_IMAGES_COOKIE = "metabrowser.blockRemoteImages"


def blocks_remote_images(cookies: Mapping[str, str]) -> bool:
    """Whether the reader has turned off remote images: their cookie is exactly ``1``."""

    return cookies.get(BLOCK_REMOTE_IMAGES_COOKIE) == "1"


# ── Client settings export ───────────────────────────────────


def client_settings_dict(
    *,
    syntax_highlight_max_bytes: int = SYNTAX_HIGHLIGHT_MAX_BYTES,
    capabilities: Capabilities | None = None,
    block_remote_images: bool = False,
) -> dict[str, Any]:
    """The subset of settings injected into the client via the
    index template. Reading from a single dict keeps the JS
    side from duplicating constants.

    Convention: keys here mirror the JS-side constant names
    (``RECENT_LIMIT``, ``RECENT_WINDOW_SECONDS``, …); the client reads
    via ``window.METABROWSER_SETTINGS.RECENT_LIMIT`` etc.
    """

    return {
        "FILE_TYPE_REGISTRY": serialize_file_type_registry(),
        "DISTRIBUTION_COLORS": serialize_distribution_colors(),
        "FILTER_TYPE_PRESETS": FILTER_TYPE_PRESETS,
        "FILE_TYPE_GROUP_ORDER": FILE_TYPE_GROUP_DISPLAY_ORDER,
        "DOC_MAX_CHARS_DEFAULT": DOC_MAX_CHARS_DEFAULT,
        "RECENT_DEFAULT_WINDOW": RECENT_DEFAULT_WINDOW,
        "RECENT_LIMIT": RECENT_DEFAULT_LIMIT,
        "RECENT_WINDOW_SECONDS": RECENT_WINDOW_SECONDS,
        "RECENT_CLUSTER_PCT": RECENT_CLUSTER_PCT,
        "RECENT_RECLUSTER_DEBOUNCE_MS": RECENT_RECLUSTER_DEBOUNCE_MS,
        "STATUS_REQUEST_TIMEOUT_MS": STATUS_REQUEST_TIMEOUT_MS,
        "INDEX_PROGRESS_POLL_MS": INDEX_PROGRESS_POLL_MS,
        "INDEX_PROGRESS_UPDATE_FILES": INDEX_PROGRESS_UPDATE_FILES,
        "PENDING_TALLY_DIAGNOSTIC_DELAY_MS": PENDING_TALLY_DIAGNOSTIC_DELAY_MS,
        "PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT": PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT,
        "TREE_AUTO_EXPAND_FALLBACK_ROWS": TREE_AUTO_EXPAND_FALLBACK_ROWS,
        "SSE_HEARTBEAT_INTERVAL_S": SSE_HEARTBEAT_INTERVAL_S,
        "GIT_LOG_LIMIT": GIT_LOG_DEFAULT_LIMIT,
        "GIT_HISTORY_WINDOW_MAX_ROWS": GIT_HISTORY_WINDOW_MAX_ROWS,
        "GIT_HISTORY_WINDOW_OVERSCAN_ROWS": GIT_HISTORY_WINDOW_OVERSCAN_ROWS,
        "GIT_HISTORY_PAGE_CACHE_PAGES": GIT_HISTORY_PAGE_CACHE_PAGES,
        "GIT_HISTORY_SEGMENT_REBASE_PX": GIT_HISTORY_SEGMENT_REBASE_PX,
        "GIT_AGES_POLL_MS": GIT_AGES_POLL_MS,
        "GIT_AGES_WATCH_GIVE_UP_MS": GIT_AGES_WATCH_GIVE_UP_MS,
        "GIT_HOVER_DEBOUNCE_MS": GIT_HOVER_DEBOUNCE_MS,
        "FILE_PREFETCH_HOVER_DELAY_MS": FILE_PREFETCH_HOVER_DELAY_MS,
        "GIT_DETAIL_CACHE_SIZE": GIT_DETAIL_CACHE_SIZE,
        "GIT_COMPARISON_CACHE_BYTES": GIT_COMPARISON_CACHE_BYTES,
        "ROLLUP_DEFAULT_DEPTH": ROLLUP_DEFAULT_DEPTH,
        "ROLLUP_DEFAULT_TOP": ROLLUP_DEFAULT_TOP,
        "ROLLUP_DEFAULT_EXT_TOP": ROLLUP_DEFAULT_EXT_TOP,
        "ROLLUP_DEFAULT_EXT_RANK": ROLLUP_DEFAULT_EXT_RANK,
        "ROLLUP_FILE_TYPE_FILENAME_LIMIT": ROLLUP_FILE_TYPE_FILENAME_LIMIT,
        "ROLLUP_FILE_TYPE_REMAINING_LIMIT": ROLLUP_FILE_TYPE_REMAINING_LIMIT,
        "ROLLUP_WATCH_DEBOUNCE_MS": ROLLUP_WATCH_DEBOUNCE_MS,
        "DIFF_FOLD_THRESHOLD": DIFF_FOLD_THRESHOLD,
        "DIFF_FOLD_VISIBLE": DIFF_FOLD_VISIBLE,
        "DIFF_GAP_LINES": DIFF_GAP_LINES,
        "DIFF_FULL_SOURCE_MAX_LINES": DIFF_FULL_SOURCE_MAX_LINES,
        "SYNTAX_HIGHLIGHT_MAX_BYTES": syntax_highlight_max_bytes,
        "SYNTAX_LANGUAGE_BY_BASENAME": dict(SYNTAX_LANGUAGE_BY_BASENAME),
        "SYNTAX_LANGUAGE_BY_EXTENSION": dict(SYNTAX_LANGUAGE_BY_EXTENSION),
        "COMPRESSION_CODECS": serialize_compression_codecs(),
        "TEXT_PREVIEW_CHUNK_BYTES": TEXT_PREVIEW_CHUNK_BYTES,
        "TEXT_PREVIEW_MAX_CHUNK_BYTES": TEXT_PREVIEW_MAX_CHUNK_BYTES,
        # The page's subject's block when its shell names one: a pin's is never the
        # process's (capabilities.capabilities_for).
        "CAPABILITIES": (capabilities or get_capabilities()).as_wire(),
        # The reader's privacy preference, as the page was served under it: whether an
        # untrusted document's images from the web are shown as text instead
        # (inert_html.py and static/inert-html.js), and the page's ``img-src`` agrees.
        "BLOCK_REMOTE_IMAGES": block_remote_images,
        # The plugin shortcut facade refuses these, as the manifest loader does.
        "RESERVED_SHELL_KEYS": serialize_reserved_shell_keys(),
    }


__all__ = [
    "ACTIVE_TRACKER_INTERVAL_S",
    "ACTIVE_TRACKER_QUIET_POLLS",
    "ACTIVE_TRACKER_SWEEP_FILES",
    "BLOCK_REMOTE_IMAGES_COOKIE",
    "CONTRIBUTOR_AREAS_MAX_COMMITS",
    "CONTRIBUTOR_AREAS_TOP_LIMIT",
    "CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT",
    "CONTRIBUTOR_RECENT_COMMITS_MAX_LIMIT",
    "COUNTERPART_CACHE_ENTRIES",
    "DEFAULT_BROWSER_PORT",
    "DEFAULT_EXECUTOR_WORKERS",
    "DOC_MAX_CHARS_DEFAULT",
    "FILE_PREFETCH_HOVER_DELAY_MS",
    "FOLDER_DISCOVERY_MAX_ENTRIES",
    "GIT_COMMIT_BODY_MARKDOWN_MAX_BYTES",
    "GIT_COMMIT_MAX_FILES",
    "GIT_COMPARISON_CACHE_BYTES",
    "GIT_AGES_CACHE_REVISIONS",
    "GIT_AGES_CUT_RETRY_AFTER_S",
    "GIT_AGES_MAX_CONCURRENT_READS",
    "GIT_AGES_POLL_MS",
    "GIT_AGES_WATCH_GIVE_UP_MS",
    "GIT_AGES_RETRY_AFTER_S",
    "GIT_AGES_TIMEOUT_S",
    "GIT_DETAIL_CACHE_SIZE",
    "GIT_HISTORY_PAGE_CACHE_PAGES",
    "GIT_HISTORY_SEGMENT_REBASE_PX",
    "GIT_HISTORY_SESSION_IDLE_TTL_S",
    "GIT_HISTORY_SESSION_MAX_ENTRIES",
    "GIT_HISTORY_SESSION_MAX_STORAGE_BYTES",
    "GIT_HISTORY_SESSION_MAX_WALKS",
    "GIT_HISTORY_SESSION_PARSER_MAX_BYTES",
    "GIT_HISTORY_WINDOW_MAX_ROWS",
    "GIT_HISTORY_WINDOW_OVERSCAN_ROWS",
    "GIT_HOVER_DEBOUNCE_MS",
    "GIT_LOG_DEFAULT_LIMIT",
    "GIT_LOG_MAX_LIMIT",
    "GIT_REPO_INFO_MAX_AGE_S",
    "GIT_REPO_INFO_TTL_S",
    "GIT_SUBPROCESS_MAX_BYTES",
    "GIT_SUBPROCESS_TIMEOUT_S",
    "INDEX_PROGRESS_POLL_MS",
    "STATUS_REQUEST_TIMEOUT_MS",
    "INDEX_PROGRESS_UPDATE_FILES",
    "INVENTORY_MAX_DEPTH",
    "INVENTORY_MAX_FILES",
    "INVENTORY_TREE_PAGE_ROWS",
    "INVENTORY_REFRESH_TTL_S",
    "INVENTORY_WALKER_EMIT_BATCH",
    "LIVE_FILE_WINDOW_S",
    "OVERVIEW_PREVIEW_LIMIT",
    "OVERVIEW_RECENT_ITEMS",
    "OVERVIEW_TOP_CONTRIBUTORS",
    "PENDING_TALLY_DIAGNOSTIC_DELAY_MS",
    "PENDING_TALLY_DIAGNOSTIC_MAX_BODY_BYTES",
    "PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT",
    "PULSE_CHURN_MAX_COMMITS",
    "PULSE_COMMIT_BARS_MAX_COMMITS",
    "PULSE_CONTRIBUTORS_DEFAULT_LIMIT",
    "PULSE_CONTRIBUTORS_MAX_LIMIT",
    "PULSE_MAX_COMMITS",
    "PULSE_MAX_CONCURRENT_READS",
    "PULSE_PREFIX_COMMITS",
    "PULSE_RETRY_AFTER_S",
    "RECENT_CLUSTER_PCT",
    "RECENT_DEFAULT_LIMIT",
    "RECENT_DEFAULT_WINDOW",
    "RECENT_MAX_LIMIT",
    "RECENT_RECLUSTER_DEBOUNCE_MS",
    "RECENT_WINDOW_SECONDS",
    "REPO_ACTIVITY_BRANCHES_MAX",
    "REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS",
    "REPO_ACTIVITY_COMMIT_GROUPS_MAX_STACKS",
    "REPO_ACTIVITY_EVENTS_MAX_ITEMS",
    "REPO_ACTIVITY_MAX_ITEMS",
    "REPO_ACTIVITY_PULLS_LIMIT",
    "REPO_ACTIVITY_TTL_S",
    "ROLLUP_BODY_CACHE_BYTES",
    "ROLLUP_BODY_CACHE_ENTRIES",
    "ROLLUP_DEFAULT_DEPTH",
    "ROLLUP_DEFAULT_EXT_RANK",
    "ROLLUP_DEFAULT_EXT_TOP",
    "ROLLUP_DEFAULT_NODES",
    "ROLLUP_DEFAULT_TOP",
    "ROLLUP_FILE_TYPE_FILENAME_LIMIT",
    "ROLLUP_FILE_TYPE_REMAINING_LIMIT",
    "ROLLUP_MAX_DEPTH",
    "ROLLUP_MAX_EXT_TOP",
    "ROLLUP_MAX_NODES",
    "ROLLUP_MAX_TOP",
    "ROLLUP_WATCH_DEBOUNCE_MS",
    "SSE_BUS_INVENTORY_QUEUE_SIZE",
    "SSE_HEARTBEAT_INTERVAL_S",
    "SSE_PER_CONNECTION_QUEUE_SIZE",
    "SSE_RING_BUFFER_CAPACITY",
    "SYNTAX_HIGHLIGHT_MAX_BYTES",
    "TEXT_PREVIEW_CHUNK_BYTES",
    "TEXT_PREVIEW_MAX_CHUNK_BYTES",
    "TEXT_PREVIEW_REQUEST_MAX_BYTES",
    "TREE_AUTO_EXPAND_FALLBACK_ROWS",
    "UPDATES_COMMENT_GAP_S",
    "UPDATES_COMMITS_CAP",
    "UPDATES_DEFAULT_LIMIT",
    "UPDATES_GAP_S",
    "UPDATES_INLINE_ASSOCIATED_MAX",
    "UPDATES_MAX_LIMIT",
    "UPDATES_MAX_MEMBERS",
    "UPDATES_REFS_CAP",
    "UPDATES_SPAN_S",
    "blocks_remote_images",
    "client_settings_dict",
]
