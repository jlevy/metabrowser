"""The event log as a person reads it: spans nested under their parents, timed and counted.

``metabrowser.event_log`` writes one JSON record per line, and a span is up to three of
them: a ``start`` (a job writes one), ``open`` records while it runs late, and an ``end``
with its duration and outcome. This module reads one segment's bytes into a
:class:`Table` of items, each span put together from its records, and answers the four
views the event log's built-in plugin (``builtin_plugins/event_log``) shows, each a plain
function of a table and a filter, so ``metab ROOT --api`` reads every one:

``timeline``
    The items in time order, nested: a request, the job it started, the process the job
    ran. A page of the children of one span, or of the roots.
``slowest``
    The slowest items, longest first, each with the spans above it, and the
    distribution of every item's time.
``by_kind``
    For each kind of record and each name within it, how many, how they ended, and how
    long they took.
``errors``
    The failures grouped by cause, as ``/api/event-log/failures`` groups them
    (:class:`metabrowser.event_log_route.FailureTally`), the page's reports apart, and
    the work that had not ended when the log did.

**Time.** A span's start is its ``start`` record's moment, else its ``end`` record's moment
less its duration, else its latest ``open`` record's moment less the age that record
carries. A span with no ``end`` record is *unfinished*: the server stopped, or was killed
mid-line, before it finished, and its age is measured to the log's last record.

**Filters.** The views take the filters ``/api/event-log`` does (``kind``, ``outcome``,
``name``, ``client``, ``cause``, ``min_ms``), with the same meaning, through the same
:class:`~metabrowser.event_log_route.Query`. A filtered timeline keeps each span that
matches and the spans above it, so a slow ``git`` process is shown inside the request that
waited for it.

**Bounds.** A file is read to :data:`MAX_VIEW_BYTES`, the size of one segment as the log
bounds it, and refused above it: a file the log did not write, or several joined, is for
the Raw JSON view. A response carries at most :data:`MAX_LIMIT` rows.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Final, Literal

from cachetools import LRUCache

from metabrowser import event_log, event_log_semantics
from metabrowser.event_log_route import (
    FAILURE_OUTCOMES,
    FailureTally,
    Query,
    QueryError,
    choices,
    parse_query,
)

# The most bytes one view reads: a segment as the writer bounds it (``MAX_FILE_BYTES``, and
# the line that crosses it), so every file the log wrote opens whole. A larger file is not
# a segment of the log. Measured 2026-11-19 on one macOS machine at a load average near 19,
# Python 3.14: a segment at the bound, 2.09 MB of 8,191 records and 7,908 spans in the
# writer's shapes (mostly requests, a refresh job with its processes every 25th), is put
# together in 62 ms (the median of seven), and each view of the result takes 3 to 9 ms.
MAX_VIEW_BYTES: Final[int] = event_log.MAX_FILE_BYTES + event_log.MAX_LINE_BYTES

# The rows in one answer. A request's row is about 375 bytes of JSON, so a page of
# ``DEFAULT_TIMELINE_ROWS`` is 75 KB built in 2 ms, and ``MAX_LIMIT``, which is 375 KB, in
# 3 ms. The page draws a row in 14 DOM nodes, and a page of 200 in 53 to 83 ms in headless
# Chrome at that load, however many rows it already shows (event-log-views.js,
# ``paintTimeline``), which is the first thing a person waits on and why a page is not the
# whole segment. ``DEFAULT_SLOWEST_ROWS`` is the 50 slowest, 22 KB, which the Latency view
# draws whole.
DEFAULT_TIMELINE_ROWS: Final = 200
DEFAULT_SLOWEST_ROWS: Final = 50
MAX_LIMIT: Final = 1000
# The names each kind lists, most time first; the answer says how many more there are.
NAMES_SHOWN: Final = 12
# The work still running at the log's end that Errors lists, longest first, and the
# spans above one that a row names, nearest first.
UNFINISHED_SHOWN: Final = 50
# Maximum correlated connectivity transitions and reachability probes surfaced near the
# top of the Errors view, newest first.
CONNECTIVITY_EVENTS_SHOWN: Final = 20
PATH_DEPTH: Final = 6
# Where the distribution of times is cut, in milliseconds: the slow threshold
# (``event_log.OPEN_AFTER_MS``) is one edge, so "slow" means one thing here and in the
# log. The answer carries the edges, and the page reads them from it.
LATENCY_EDGES_MS: Final[tuple[float, ...]] = (
    1.0,
    10.0,
    100.0,
    500.0,
    event_log.OPEN_AFTER_MS,
    10_000.0,
)
# How many segments' tables the server keeps, keyed by the content's fingerprint, so a
# page that asks for the next screen of a timeline, or opens a span, reads no file again.
# One table of a segment at the bound held 18.9 MB (``tracemalloc``, the segment above),
# so three are at most about 57 MB; a person browsing a log has one or two open, and every
# view of one log shares its table.
MAX_TABLES_KEPT: Final = 3

# Kinds that are unconditionally network/connectivity telemetry on ``filter=network`` live
# views (``/api/event-log/view/*``). Mechanism kinds that carry both local and remote work
# (``subprocess``, ``job``, ``browser``, ``request``) are classified individually by
# :func:`filter_network` using :func:`event_log.is_network_subprocess` and
# :func:`event_log.is_network_job` so local ``git`` CLI commands and local background jobs
# never leak into ``filter=network``.
ALWAYS_NETWORK_KINDS: Final[frozenset[str]] = frozenset({"probe", "connectivity"})

# The longest time a record may claim, in milliseconds: a year. A duration is a span's own
# length, and a file the log did not write can say anything (1e300), which would put a start
# before the calendar's first year. A longer one is read as this.
MAX_DURATION_MS: Final = 365 * 24 * 3600 * 1000.0
# The years a record's time may name. The writer stamps the wall clock; a stamp outside
# these is a file that is not the log, and the record is left out like one with no time.
_EARLIEST: Final = datetime(2000, 1, 1, tzinfo=UTC).timestamp()
_LATEST: Final = datetime(2200, 1, 1, tzinfo=UTC).timestamp()
# How deep an attribute may nest before it is read as nothing: the writer's are one or two
# levels, and the recursion that copies and serializes them must not be a file's to set.
MAX_ATTR_DEPTH: Final = 6

ItemType = Literal["span", "mark", "report"]
SortKey = tuple[float, int]
# Where a span's start comes from, worst to best: the moment of the first record seen, an
# ``open`` record's moment less its age, an ``end`` record's less its duration, and a
# ``start`` record's own, which a job writes.
_FROM_OPEN: Final = 1
_FROM_END: Final = 2
_FROM_START: Final = 3


class ViewError(ValueError):
    """A request the views cannot answer; ``code`` says why, for the route's answer.

    The message is what the view shows; *detail*, when given, is what an agent needs
    beyond it, such as the span ID a request named.
    """

    def __init__(self, message: str, code: str, status: int = 400, *, detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.detail = detail


@dataclass(slots=True)
class Item:
    """One thing the log says happened: a span, a mark, or what a page reported."""

    type: ItemType
    key: str
    kind: str
    name: str
    # Seconds since the epoch; for a span, when it began.
    start: float
    pid: int
    line: int
    event: str = ""
    span: int | None = None
    parent: int | None = None
    client: str | None = None
    dur_ms: float | None = None
    outcome: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict[str, Any])
    opens: int = 0
    ended: bool = False
    # The key of the span above, when this file holds it; ``orphan`` is a span that names
    # a parent the file does not (it began in an earlier segment).
    parent_key: str | None = None
    orphan: bool = False
    # The end record, kept for the failure tally.
    record: dict[str, Any] | None = None
    # Which record the start came from, so a better one replaces a worse (``_FROM_*``).
    start_rank: int = 0
    # Nearest enclosing job/request context captured from the full segment before filtering
    # so promoted CLI rows retain internal caller provenance after wrapper jobs are elided.
    caller: dict[str, Any] | None = None
    # CLI tool tag (from ``attrs["tool"]`` or legacy ``gh``/``git`` subprocess basename).
    tool: str | None = None

    def begin(self, moment: float, rank: int) -> None:
        """Take *moment* as the span's start unless a better record gave one."""

        if rank >= self.start_rank:
            self.start = moment
            self.start_rank = rank

    @property
    def unfinished(self) -> bool:
        return self.type == "span" and not self.ended

    @property
    def sort_key(self) -> SortKey:
        return (self.start, self.line)


@dataclass(slots=True)
class Table:
    """One segment, read: its items, and who is nested under whom."""

    items: list[Item]
    spans: dict[str, Item]
    # Items by the span above them; ``None`` keys the roots, which include every mark and
    # report. Each list is in time order.
    children: dict[str | None, list[Item]]
    records: int
    skipped: int
    first: float
    last: float
    pids: list[int]
    size: int = 0
    # How many spans are above each span: worked out once, as the table is built.
    depth: dict[str, int] = field(default_factory=dict[str, int])
    # The marks and reports, by key, as ``spans`` holds the spans: a row of the timeline is
    # found by its key whichever it is.
    points: dict[str, Item] = field(default_factory=dict[str, Item])
    # Provider-agnostic traffic category per item key (computed from ``classify_traffic``,
    # with parent ``job`` spans inheriting remote child traffic when not tagged explicitly).
    traffic: dict[str, event_log.TrafficCategory] = field(
        default_factory=dict[str, event_log.TrafficCategory]
    )

    def elapsed_ms(self, item: Item) -> float | None:
        """How long *item* took, or, for an unfinished span, how long it had run when
        the log ended; ``None`` for a mark, or a report that is not the end of a wait."""

        if item.type == "report":
            # A report written while a wait was still running (an ``open`` record) holds
            # the time so far, and the report that ends it the whole: only the whole is
            # a time to rank.
            return item.dur_ms if item.event == "end" else None
        if item.dur_ms is not None:
            return item.dur_ms
        if item.unfinished:
            return max(0.0, (self.last - item.start) * 1000)
        return None

    def offset_ms(self, item: Item) -> float:
        return round((item.start - self.first) * 1000, 1)


def _seconds(stamp: object) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.fromisoformat(stamp).timestamp()
    except (ValueError, OverflowError, OSError):
        return None
    return moment if _EARLIEST <= moment < _LATEST else None


def _number(value: object) -> float | None:
    """A finite number, or ``None``: a count or size, which a file may make any size."""

    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _duration(value: object) -> float | None:
    """A duration in milliseconds, kept from 0 to :data:`MAX_DURATION_MS`, or ``None``."""

    number = _number(value)
    return None if number is None else min(max(number, 0.0), MAX_DURATION_MS)


def _whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _clean(value: object, depth: int = 0) -> object:
    """*value* as JSON can carry it: a number that is not finite is ``None``, and anything
    nested deeper than :data:`MAX_ATTR_DEPTH` is cut, so what a file puts in an attribute
    cannot fail the answer that repeats it."""

    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        if depth >= MAX_ATTR_DEPTH:
            return None
        return {str(k): _clean(v, depth + 1) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if isinstance(value, list):
        if depth >= MAX_ATTR_DEPTH:
            return None
        return [_clean(v, depth + 1) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def _attrs(value: object) -> dict[str, Any]:
    cleaned = _clean(value)
    return cleaned if isinstance(cleaned, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def _span_key(pid: int, span: int) -> str:
    return f"{pid}:{span}"


def build_table(data: bytes) -> Table:
    """The records in *data* put together as spans, marks, and reports. Blocking.

    Lines that are not records of this schema's version (a torn last line, a later
    version) are counted in ``skipped`` and read no further, as every reader of the log
    does (:func:`metabrowser.event_log.parse_lines`).
    """

    spans: dict[str, Item] = {}
    points: list[Item] = []
    lines = [raw for raw in data.splitlines() if raw.strip()]
    records = 0
    last = 0.0
    first = math.inf
    pids: dict[int, None] = {}
    for number, record in enumerate(event_log.parse_lines(data), start=1):
        moment = _seconds(record.get("ts"))
        if moment is None:
            continue
        records += 1
        last = max(last, moment)
        pid = _whole(record.get("pid")) or 0
        pids[pid] = None
        kind = _text(record.get("kind")) or "unknown"
        name = _text(record.get("name")) or ""
        event = _text(record.get("event")) or ""
        duration = _duration(record.get("dur_ms"))
        span = _whole(record.get("span"))
        if kind == "browser" or span is None:
            began = (
                moment - duration / 1000 if duration is not None and kind == "browser" else moment
            )
            first = min(first, began)
            point_attrs = _attrs(record.get("attrs"))
            point = Item(
                "mark" if event == "mark" else "report",
                f"{pid}@{number}",
                kind,
                name,
                began,
                pid,
                number,
                event=event,
                client=_text(record.get("client")),
                dur_ms=duration,
                outcome=_text(record.get("outcome")),
                attrs=point_attrs,
                tool=event_log.classify_tool(kind, name, point_attrs),
            )
            point.record = record if kind == "browser" and event == "end" else None
            point.ended = True
            points.append(point)
            continue
        key = _span_key(pid, span)
        item = spans.get(key)
        if item is None:
            item = Item("span", key, kind, name, moment, pid, number, span=span)
            spans[key] = item
        item.name = item.name or name
        item.parent = item.parent if item.parent is not None else _whole(record.get("parent"))
        item.client = item.client or _text(record.get("client"))
        item.attrs.update(_attrs(record.get("attrs")))
        item.tool = event_log.classify_tool(item.kind, item.name, item.attrs)
        if event == "start":
            item.begin(moment, _FROM_START)
        elif event == "open":
            item.opens += 1
            if duration is not None:
                item.begin(moment - duration / 1000, _FROM_OPEN)
        elif event == "end":
            item.ended = True
            item.dur_ms = duration
            item.outcome = _text(record.get("outcome"))
            item.record = record
            if duration is not None:
                item.begin(moment - duration / 1000, _FROM_END)
        first = min(first, item.start)
    return _link(
        list(spans.values()),
        points,
        spans,
        records=records,
        skipped=len(lines) - records,
        first=first if first != math.inf else last,
        last=last,
        pids=list(pids),
        size=len(data),
    )


def _compute_traffic(
    ordered: list[Item],
    spans: dict[str, Item],
    children: dict[str | None, list[Item]],
    depth: dict[str, int],
) -> dict[str, event_log.TrafficCategory]:
    """Compute semantic traffic categories for every item in a table.

    Uses :func:`event_log.classify_traffic` as the single source of truth. A ``job`` span
    whose own classification is ``"local"`` (no explicit ``attrs["traffic"]`` or
    ``attrs["service"]``) inherits remote traffic from its children bottom-up so parent
    refresh jobs wrapping ``gh`` (``"api"``) or ``git fetch`` (``"git_sync"``) carry the
    exact category of the remote work they drive.
    """

    traffic: dict[str, event_log.TrafficCategory] = {
        item.key: event_log.classify_traffic(item.kind, item.name, item.attrs) for item in ordered
    }
    for span in sorted(spans.values(), key=lambda s: depth.get(s.key, 0), reverse=True):
        if span.kind != "job":
            continue
        if "traffic" in span.attrs:
            continue
        service = span.attrs.get("service")
        if isinstance(service, str) and service:
            continue
        child_categories = {
            traffic[child.key]
            for child in children.get(span.key, ())
            if traffic.get(child.key) in ("api", "git_sync", "tool")
        }
        if "api" in child_categories:
            traffic[span.key] = "api"
        elif "git_sync" in child_categories:
            traffic[span.key] = "git_sync"
        elif "tool" in child_categories:
            traffic[span.key] = "tool"
    return traffic


def _link(
    span_items: list[Item],
    points: list[Item],
    spans: dict[str, Item],
    *,
    records: int,
    skipped: int,
    first: float,
    last: float,
    pids: list[int],
    size: int,
    mark_orphans: bool = True,
) -> Table:
    for item in span_items:
        if item.parent is None:
            continue
        above = _span_key(item.pid, item.parent)
        if above == item.key:
            continue
        if above in spans:
            item.parent_key = above
        elif mark_orphans:
            item.orphan = True
    _break_circles(span_items, spans)
    depth = _depths(span_items, spans)
    for item in span_items:
        if item.caller is not None or item.parent_key is None:
            continue
        ancestors: list[tuple[str, str, dict[str, Any]]] = []
        at = item
        while at.parent_key is not None and len(ancestors) < PATH_DEPTH:
            at = spans[at.parent_key]
            ancestors.append((at.kind, at.name, at.attrs))
        ancestors.reverse()
        item.caller = event_log_semantics.build_caller(ancestors)
    ordered = sorted([*span_items, *points], key=lambda i: i.sort_key)
    children: dict[str | None, list[Item]] = defaultdict(list)
    for item in ordered:
        children[item.parent_key].append(item)
    children_dict = dict(children)
    traffic = _compute_traffic(ordered, spans, children_dict, depth)
    return Table(
        ordered,
        spans,
        children_dict,
        records,
        skipped,
        first,
        last,
        pids,
        size,
        depth,
        {point.key: point for point in points},
        traffic,
    )


def _is_network_browser_report(item: Item) -> bool:
    """Whether a ``browser`` report belongs in ``filter=network``.

    Excludes purely local UI main-thread freezes (``render ...``), rate-limit marks
    (``browser.*``), and completed healthy local fetches (e.g. ``fetch /api/tree`` with
    ``outcome == "ok"``); keeps failed, never-completed, or still-open fetches and late
    page waits (``wait ...``).
    """

    if item.name.startswith("render ") or item.name.startswith("browser."):
        return False
    return item.outcome in FAILURE_OUTCOMES or item.event == "open" or item.name.startswith("wait ")


def _clone_item(item: Item) -> Item:
    return Item(
        type=item.type,
        key=item.key,
        kind=item.kind,
        name=item.name,
        start=item.start,
        pid=item.pid,
        line=item.line,
        event=item.event,
        span=item.span,
        parent=item.parent,
        client=item.client,
        dur_ms=item.dur_ms,
        outcome=item.outcome,
        attrs=dict(item.attrs),
        opens=item.opens,
        ended=item.ended,
        parent_key=None,
        orphan=False,
        record=item.record,
        start_rank=item.start_rank,
        caller=dict(item.caller) if item.caller is not None else None,
        tool=item.tool,
    )


def _derive_table(table: Table, kept_items: list[Item]) -> Table:
    kept_spans: dict[str, Item] = {}
    kept_points: list[Item] = []
    for item in kept_items:
        cloned = _clone_item(item)
        if cloned.type == "span":
            kept_spans[cloned.key] = cloned
        else:
            kept_points.append(cloned)

    # When an intermediate wrapper span (e.g. an elided ``job``) was removed between a kept
    # child and a kept outer ancestor (such as a failed outer ``job`` or ``request``),
    # reparent the child to its nearest kept same-pid ancestor rather than detaching it.
    def _nearest_kept_parent(item: Item) -> int | None:
        if item.parent is None:
            return None
        direct_key = f"{item.pid}:{item.parent}"
        if direct_key in kept_spans:
            return item.parent
        above_key: str | None = direct_key
        seen: set[str] = {item.key}
        while above_key is not None and above_key not in seen:
            seen.add(above_key)
            if above_key in kept_spans and kept_spans[above_key].pid == item.pid:
                return kept_spans[above_key].span
            ancestor = table.spans.get(above_key)
            above_key = ancestor.parent_key if ancestor is not None else None
        return None

    for cloned in kept_spans.values():
        cloned.parent = _nearest_kept_parent(cloned)
    for point in kept_points:
        point.parent = _nearest_kept_parent(point)

    all_kept = [*kept_spans.values(), *kept_points]
    first = min((item.start for item in all_kept), default=table.first)
    last = table.last if all_kept else first
    pids = list(dict.fromkeys(item.pid for item in all_kept))
    return _link(
        list(kept_spans.values()),
        kept_points,
        kept_spans,
        records=table.records,
        skipped=table.skipped,
        first=first,
        last=last,
        pids=pids,
        size=table.size,
        mark_orphans=False,
    )


_REMOTE_TRAFFIC_CATEGORIES: Final[frozenset[str]] = frozenset({"api", "git_sync", "link"})


def _elidable_wrapper_jobs(
    table: Table,
    *,
    categories: frozenset[str] = _REMOTE_TRAFFIC_CATEGORIES,
    tools: frozenset[str] | None = None,
) -> set[str]:
    """Internal Python ``job`` spans whose CLI/link work is represented by kept children.

    In focused views (``filter=network``, non-local ``traffic=`` queries such as
    ``traffic=api`` or ``traffic=tool``, and ``?tool=`` queries), showing internal job
    names like ``pull_cores._prepare`` or ``mirror_refresh.StoreSession._refresh_job`` at
    the top level hides the actual ``gh ...``, ``git ...``, or plugin CLI commands
    underneath collapsed rows. Elide a ``job`` span only when descendants *surviving the
    active filter* (*categories* and optional *tools*) fully represent it:

    1. It has at least one non-``job`` descendant matching *categories* (and *tools* if set);
    2. If the job is still ``unfinished``, at least one of those surviving descendants is
       also ``unfinished`` (so the active CLI command itself surfaces as running); and
    3. If the job failed, at least one of those surviving descendants also failed (so a
       Python failure after a successful CLI call, or a cross-category failure under a
       single-category filter such as ``traffic=api``, is never hidden).

    Every promoted child keeps its parent job/request metadata in ``item.caller``.
    """

    remote_descendants: dict[str, list[Item]] = defaultdict(list)
    for item in table.items:
        if item.kind == "job":
            continue
        traffic = table.traffic.get(item.key) or event_log.classify_traffic(
            item.kind, item.name, item.attrs
        )
        if traffic not in categories:
            continue
        if tools is not None:
            item_tool = item.tool or event_log.classify_tool(item.kind, item.name, item.attrs)
            if item_tool not in tools:
                continue
        above = item.parent_key
        while above is not None:
            parent = table.spans.get(above)
            if parent is None:
                break
            if parent.kind == "job":
                remote_descendants[above].append(item)
            above = parent.parent_key

    elidable: set[str] = set()
    for job_key, descendants in remote_descendants.items():
        job = table.spans.get(job_key)
        if job is None or not descendants:
            continue
        if job.unfinished and not any(child.unfinished for child in descendants):
            continue
        if job.outcome in FAILURE_OUTCOMES and not any(
            child.outcome in FAILURE_OUTCOMES for child in descendants
        ):
            continue
        elidable.add(job_key)
    return elidable


def _is_network_item(table: Table, item: Item, elidable_jobs: set[str]) -> bool:
    """Whether *item* belongs in the CLI-first ``filter=network`` view."""

    if item.kind == "job":
        if item.key in elidable_jobs:
            return False
        traffic = table.traffic.get(item.key) or event_log.classify_traffic(
            item.kind, item.name, item.attrs
        )
        return (
            traffic in ("api", "git_sync", "link")
            or event_log.is_network_job(item.name, item.attrs)
            or item.outcome in FAILURE_OUTCOMES
            or item.unfinished
        )
    traffic = table.traffic.get(item.key) or event_log.classify_traffic(
        item.kind, item.name, item.attrs
    )
    if traffic in ("api", "git_sync", "link"):
        return True
    if item.kind == "browser":
        return _is_network_browser_report(item)
    if item.kind == "request":
        return item.outcome in FAILURE_OUTCOMES or item.unfinished
    return False


def filter_network(table: Table) -> Table:
    """Return a CLI-first derived table keeping remote traffic (``api``, ``git_sync``,
    ``link``) and failed/unfinished work.

    Promotes actual ``gh ...`` and upstream ``git ...`` CLI calls and connectivity probes
    directly to top-level rows instead of burying them under internal Python ``job``
    wrappers (such as ``pull_cores._prepare``), while retaining wrapper jobs that have not
    spawned a remote child yet or failed independently of their children. Every promoted
    row retains its parent job and request context in ``caller``.

    Excludes local ``git`` CLI reads, healthy local background jobs, and local browser UI
    freezes without mutating *table*.
    """

    elidable_jobs = _elidable_wrapper_jobs(table)
    kept = [item for item in table.items if _is_network_item(table, item, elidable_jobs)]
    return _derive_table(table, kept)


def filter_traffic(table: Table, categories: tuple[str, ...]) -> Table:
    """Return a derived table restricted to the requested provider-agnostic *categories*.

    Automatically includes ``"link"`` (``probe`` and ``connectivity`` transitions) whenever
    any remote category (``"api"`` or ``"git_sync"``) is selected so users see *why* remote
    traffic paused or resumed. When viewing remote categories without ``"local"``, elides
    delegating wrapper ``job`` spans so ``gh ...`` and remote ``git ...`` invocations appear
    directly at top level with their caller provenance intact. When ``"local"`` is included,
    preserves nesting under parent ``job`` spans that wrap kept work.
    """

    if not categories:
        return table
    selected = frozenset(categories)
    remote_selected = bool(selected & {"api", "git_sync"})
    effective = selected | ({"link"} if remote_selected else frozenset())
    if effective >= frozenset(event_log.TRAFFIC_CATEGORIES):
        return table

    if "local" not in effective:
        elidable_jobs = _elidable_wrapper_jobs(table, categories=effective)
        kept = [
            item
            for item in table.items
            if not (item.kind == "job" and item.key in elidable_jobs)
            and (
                table.traffic.get(item.key)
                or event_log.classify_traffic(item.kind, item.name, item.attrs)
            )
            in effective
        ]
        return _derive_table(table, kept)

    # Local-inclusive filter: keep parent ``job`` spans wrapping matching children.
    job_ancestors: set[str] = set()
    for item in table.items:
        traffic = table.traffic.get(item.key) or event_log.classify_traffic(
            item.kind, item.name, item.attrs
        )
        if traffic not in effective:
            continue
        above = item.parent_key
        while above is not None and above not in job_ancestors:
            parent = table.spans.get(above)
            if parent is None:
                break
            if parent.kind == "job":
                job_ancestors.add(above)
            above = parent.parent_key

    kept = [
        item
        for item in table.items
        if (
            table.traffic.get(item.key)
            or event_log.classify_traffic(item.kind, item.name, item.attrs)
        )
        in effective
        or (item.kind == "job" and item.key in job_ancestors)
    ]
    return _derive_table(table, kept)


def filter_tool(table: Table, tools: tuple[str, ...]) -> Table:
    """Return a derived table restricted to items tagged with one of *tools*.

    Elides delegating wrapper ``job`` spans so matching CLI subprocesses appear directly at
    top level with caller provenance preserved, without auto-including ``"link"`` probes.
    Retains wrapper jobs that failed independently or remain unfinished between tool runs.
    """

    if not tools:
        return table
    selected = frozenset(tools)
    all_categories = frozenset(event_log.TRAFFIC_CATEGORIES)
    elidable_jobs = _elidable_wrapper_jobs(table, categories=all_categories, tools=selected)
    kept_jobs: set[str] = set()
    matching_keys: set[str] = set()
    for item in table.items:
        item_tool = item.tool or event_log.classify_tool(item.kind, item.name, item.attrs)
        if item_tool not in selected:
            continue
        matching_keys.add(item.key)
        above = item.parent_key
        while above is not None:
            parent = table.spans.get(above)
            if parent is None:
                break
            if parent.kind == "job" and above not in elidable_jobs:
                kept_jobs.add(above)
            above = parent.parent_key
    kept = [
        item
        for item in table.items
        if item.key in matching_keys or (item.kind == "job" and item.key in kept_jobs)
    ]
    return _derive_table(table, kept)


def _break_circles(span_items: list[Item], spans: dict[str, Item]) -> None:
    """Make every span reach a root, in one walk of the links.

    A file that nests spans in a circle, which no writer produces, still shows each of
    them: the link that closes the circle becomes a root. Each span has at most one span
    above it, so a walk follows links until it meets a span already settled, or one on
    its own path (a circle), and settles the path. Every span is settled once, so the
    cost is the number of spans, whatever the depth.
    """

    settled: set[str] = set()
    for start in span_items:
        path: dict[str, None] = {}
        at = start
        while at.key not in settled:
            path[at.key] = None
            above = at.parent_key
            if above is None:
                break
            if above in path:
                at.parent_key = None
                break
            at = spans[above]
        settled.update(path)


def _depths(span_items: list[Item], spans: dict[str, Item]) -> dict[str, int]:
    """How many spans are above each span, each worked out once: a span is one deeper than
    the span above it, which an earlier walk or this one has settled."""

    depth: dict[str, int] = {}
    for start in span_items:
        pending: list[Item] = []
        at: Item | None = start
        while at is not None and at.key not in depth:
            pending.append(at)
            at = spans[at.parent_key] if at.parent_key is not None else None
        base = depth[at.key] + 1 if at is not None else 0
        for item in reversed(pending):
            depth[item.key] = base
            base += 1
    return depth


_TABLES: LRUCache[tuple[str, str], Table] = LRUCache(maxsize=MAX_TABLES_KEPT)


def remembered(identity: str, fingerprint: str) -> Table | None:
    """The table built for content that has not changed since, or ``None``."""

    return _TABLES.get((identity, fingerprint))


def remember(identity: str, fingerprint: str, table: Table) -> None:
    _TABLES[(identity, fingerprint)] = table


# ── Filters and rows ─────────────────────────────────────────────────────────────────


# Status filter choices offered by the event-log views: every terminal record outcome plus
# ``in_progress`` for genuinely unfinished spans (``state == "unfinished"``, ``outcome is None``)
# and still-open browser reports (``type == "report"``, ``event == "open"``).
VIEW_OUTCOMES: Final[tuple[str, ...]] = (*event_log.OUTCOMES, "in_progress")


def parse_filter(params: dict[str, str]) -> Query:
    """The filters among *params*, as ``/api/event-log`` takes them (plus ``in_progress``
    for unfinished spans and open browser reports), or a ``ViewError``."""

    filters = {
        key: params[key]
        for key in ("kind", "tool", "name", "client", "cause", "min_ms")
        if key in params
    }
    try:
        query = parse_query(filters)
        outcomes = choices(params.get("outcome"), VIEW_OUTCOMES, "outcome")
    except QueryError as exc:
        raise ViewError(str(exc), "invalid_query") from exc
    if not outcomes:
        return query
    return replace(query, outcomes=outcomes)


def describe_filter(query: Query) -> dict[str, Any]:
    return {
        "kind": list(query.kinds),
        "outcome": list(query.outcomes),
        **({"tool": list(query.tools)} if query.tools else {}),
        "name": query.name,
        "client": query.client,
        "cause": query.cause,
        "min_ms": query.min_ms,
    }


def _filtering(query: Query) -> bool:
    return bool(
        query.kinds
        or query.outcomes
        or query.tools
        or query.name is not None
        or query.client is not None
        or query.cause is not None
        or query.min_ms is not None
    )


def _effective_status(item: Item) -> str | None:
    """Status filter value for *item*: ``"in_progress"`` for genuinely unfinished spans
    and still-open browser reports (``outcome is None``), otherwise its terminal ``outcome``."""

    if item.unfinished or (item.type == "report" and item.event == "open"):
        return "in_progress"
    return item.outcome


def _matches(query: Query, table: Table, item: Item) -> bool:
    record = {
        "kind": item.kind,
        "name": item.name,
        "outcome": _effective_status(item),
        "client": item.client,
        "attrs": item.attrs,
        "dur_ms": table.elapsed_ms(item),
    }
    if query.matches(record):
        return True
    if query.name is None:
        return False
    # Evaluate cheap predicates (kind, outcome, client, cause, min_ms) before parsing CLI semantics.
    if not replace(query, name=None).matches(record):
        return False
    semantics = event_log_semantics.describe_item(
        item.kind, item.name, item.attrs, caller=item.caller
    )
    searchable = " ".join(part for part in (semantics.cli, semantics.summary) if part)
    return query.name in searchable


def _state(item: Item) -> str:
    if item.type == "span":
        return "ended" if item.ended else "unfinished"
    return "report" if item.type == "report" else "mark"


def _row(table: Table, item: Item) -> dict[str, Any]:
    """*item* as the answers carry it."""

    traffic = table.traffic.get(item.key) or event_log.classify_traffic(
        item.kind, item.name, item.attrs
    )
    provider = event_log.classify_provider(item.kind, item.name, item.attrs)
    tool = item.tool or event_log.classify_tool(item.kind, item.name, item.attrs)
    semantics = event_log_semantics.describe_item(
        item.kind, item.name, item.attrs, caller=item.caller
    )
    # Keep wire payloads single-source (1.0x instead of 3.0x on large GraphQL batches):
    # ``attrs["args"]`` already carries every argument untruncated once, so omit duplicate
    # ``command`` and ``params["query"]`` copies from row JSON; the browser derives the
    # copyable command and GraphQL query block lazily on expand from ``attrs["args"]``.
    row_params = (
        {k: v for k, v in semantics.params.items() if k != "query"}
        if semantics.params is not None
        else None
    )
    row: dict[str, Any] = {
        "type": item.type,
        "key": item.key,
        "kind": item.kind,
        "traffic": traffic,
        **({"provider": provider} if provider is not None else {}),
        **({"tool": tool} if tool is not None else {}),
        "name": item.name,
        **({"cli": semantics.cli} if semantics.cli is not None else {}),
        **({"summary": semantics.summary} if semantics.summary is not None else {}),
        **({"params": row_params} if row_params else {}),
        **({"caller": item.caller} if item.caller is not None else {}),
        "start_ms": table.offset_ms(item),
        "dur_ms": item.dur_ms,
        "outcome": item.outcome,
        "state": _state(item),
        "client": item.client,
        "pid": item.pid,
        "span": item.span,
        "parent": item.parent_key,
        "attrs": item.attrs,
    }
    elapsed = table.elapsed_ms(item)
    row["elapsed_ms"] = None if elapsed is None else round(elapsed, 1)
    if item.unfinished:
        row["opens"] = item.opens
    if item.orphan:
        row["orphan"] = True
    if item.type == "report":
        row["event"] = item.event
    return row


def _above(table: Table, item: Item) -> list[dict[str, str]]:
    """The spans above *item*, from the outermost down, as their kinds and names."""

    chain: list[dict[str, str]] = []
    at = item
    while at.parent_key is not None and len(chain) < PATH_DEPTH:
        at = table.spans[at.parent_key]
        chain.append({"key": at.key, "kind": at.kind, "name": at.name})
    chain.reverse()
    return chain


def log_summary(table: Table) -> dict[str, Any]:
    """What the file holds, for the head of every answer."""

    def iso(moment: float) -> str:
        return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    return {
        "schema_version": event_log.SCHEMA_VERSION,
        # The words a filter chooses among: the writer's, plus ``in_progress`` for
        # genuinely unfinished spans and open browser reports, so a page names none of its own.
        "kinds": list(event_log.KINDS),
        "outcomes": list(VIEW_OUTCOMES),
        "traffic": list(event_log.TRAFFIC_CATEGORIES),
        # Where the distribution of times is cut, which the page offers as the least times.
        "edges_ms": list(LATENCY_EDGES_MS),
        "bytes": table.size,
        "records": table.records,
        "skipped": table.skipped,
        "spans": len(table.spans),
        "unfinished": sum(1 for item in table.spans.values() if not item.ended),
        "started": iso(table.first) if table.items else None,
        "ended": iso(table.last) if table.items else None,
        "extent_ms": round((table.last - table.first) * 1000, 1) if table.items else 0.0,
        "pids": table.pids,
    }


def _limit(value: str | None, default: int) -> int:
    if value is None or value == "":
        return default
    if not value.isascii() or not value.isdigit() or len(value) > 9:
        raise ViewError("limit must be a whole number", "invalid_query")
    number = int(value)
    if not 1 <= number <= MAX_LIMIT:
        raise ViewError(f"limit must be from 1 to {MAX_LIMIT}", "invalid_query")
    return number


def _offset(value: str | None) -> int:
    if value is None or value == "":
        return 0
    if not value.isascii() or not value.isdigit() or len(value) > 9:
        raise ViewError("offset must be a whole number", "invalid_query")
    return int(value)


# ── Timeline ─────────────────────────────────────────────────────────────────────────


def _kept(table: Table, query: Query) -> set[str] | None:
    """The keys of the spans a filtered timeline shows: those that match, and every span
    above one. ``None`` when nothing filters, which keeps everything."""

    if not _filtering(query):
        return None
    kept: set[str] = set()
    for item in table.spans.values():
        if not _matches(query, table, item):
            continue
        at: Item | None = item
        while at is not None and at.key not in kept:
            kept.add(at.key)
            at = table.spans.get(at.parent_key) if at.parent_key is not None else None
    return kept


def _counted(table: Table, kept: set[str] | None) -> dict[str, int]:
    """For each span, how many spans are below it that the filter shows.

    Held apart from the table, which requests share, so two filters read it at once.
    """

    below: dict[str, int] = defaultdict(int)
    # Deepest first, so each span's count is whole before its parent takes it.
    for item in sorted(table.spans.values(), key=lambda span: table.depth[span.key], reverse=True):
        if item.parent_key is None or (kept is not None and item.key not in kept):
            continue
        below[item.parent_key] += 1 + below[item.key]
    return below


ORDERS: Final = ("oldest", "newest")


def parse_order(raw: str | None) -> str:
    """``oldest`` (the default) or ``newest``, or a ``ViewError``."""

    if raw is None or raw == "":
        return ORDERS[0]
    if raw not in ORDERS:
        raise ViewError(f"order must be one of {', '.join(ORDERS)}; not {raw}", "invalid_query")
    return raw


def _focus(
    table: Table, key: str, siblings_of: Callable[[str | None], list[Item]]
) -> dict[str, Any]:
    """Where *key*'s row is, so a page can open down to it: each step from a root to the
    row, with the row's place among what its parent shows.

    A row the filter does not show is ``filtered``, and one the file does not hold is
    ``missing``; the page says which instead of guessing.
    """

    item = table.spans.get(key) or table.points.get(key)
    if item is None:
        return {"key": key, "found": False, "reason": "missing", "steps": []}
    chain: list[Item] = [item]
    while chain[-1].parent_key is not None:
        chain.append(table.spans[chain[-1].parent_key])
    chain.reverse()
    steps: list[dict[str, Any]] = []
    for step in chain:
        siblings = siblings_of(step.parent_key)
        place = next((index for index, sibling in enumerate(siblings) if sibling is step), None)
        if place is None:
            return {"key": key, "found": False, "reason": "filtered", "steps": []}
        steps.append({"parent": step.parent_key, "key": step.key, "index": place})
    return {"key": key, "found": True, "steps": steps}


def timeline(
    table: Table,
    query: Query,
    *,
    parent: str | None,
    offset: int,
    limit: int,
    order: str = "oldest",
    focus: str | None = None,
) -> dict[str, Any]:
    """The children of *parent*, or the roots, in time order, a page of them.

    Each row says how many spans sit directly under it and how many below, so the page
    can offer to open it. A filter keeps the matching spans and those above them, and a
    row's ``matched`` says which it is. *order* ``newest`` lists the roots last first (what
    a person who comes to a long log for its latest requests wants first); the spans under
    a span stay in time order, as a sequence of work reads.

    *focus* names a row, by its key, to find: the answer's ``focus`` gives each step from
    a root down to it with its place among its parent's rows, in this order and under
    this filter, so a page opens each parent at the page that holds the next step.
    """

    if parent is not None and parent not in table.spans:
        raise ViewError(
            "This span is not in this log.",
            "span_missing",
            status=404,
            detail=f"no span {parent} in this log",
        )
    kept = _kept(table, query)
    below = _counted(table, kept)

    def shown(item: Item) -> bool:
        if kept is None:
            return True
        if item.type == "span":
            return item.key in kept
        return _matches(query, table, item)

    def rows_under(above: str | None) -> list[Item]:
        rows = [item for item in table.children.get(above, []) if shown(item)]
        return rows[::-1] if above is None and order == "newest" else rows

    siblings = rows_under(parent)
    rows: list[dict[str, Any]] = []
    for item in siblings[offset : offset + limit]:
        row = _row(table, item)
        row["children"] = sum(1 for child in table.children.get(item.key, []) if shown(child))
        row["below"] = below.get(item.key, 0)
        row["matched"] = kept is None or _matches(query, table, item)
        rows.append(row)
    answer: dict[str, Any] = {
        "view": "timeline",
        "log": log_summary(table),
        "query": describe_filter(query),
        "order": order,
        "parent": parent,
        "total": len(siblings),
        "offset": offset,
        "limit": limit,
        "max_limit": MAX_LIMIT,
        "has_more": offset + limit < len(siblings),
        "rows": rows,
    }
    if focus is not None:
        answer["focus"] = _focus(table, focus, rows_under)
    return answer


# ── Latency ──────────────────────────────────────────────────────────────────────────


def _bucket(elapsed: float) -> int:
    for index, edge in enumerate(LATENCY_EDGES_MS):
        if elapsed < edge:
            return index
    return len(LATENCY_EDGES_MS)


def _histogram(times: list[float]) -> list[int]:
    counts = [0] * (len(LATENCY_EDGES_MS) + 1)
    for elapsed in times:
        counts[_bucket(elapsed)] += 1
    return counts


def _percentile(sorted_times: list[float], percent: float) -> float | None:
    """The nearest-rank percentile of a sorted list: the smallest time at least *percent*
    of the times do not exceed."""

    if not sorted_times:
        return None
    rank = max(1, math.ceil(percent / 100 * len(sorted_times)))
    return round(sorted_times[rank - 1], 1)


def _timed(table: Table, query: Query) -> list[tuple[float, Item]]:
    """Every span and report that took time and matches, each with its time."""

    timed: list[tuple[float, Item]] = []
    for item in table.items:
        if item.type == "mark":
            continue
        elapsed = table.elapsed_ms(item)
        if elapsed is not None and _matches(query, table, item):
            timed.append((elapsed, item))
    return timed


def slowest(table: Table, query: Query, *, limit: int) -> dict[str, Any]:
    """The longest spans and reports, with the distribution of every one's time.

    An unfinished span counts for as long as it had run when the log ended.
    """

    timed = _timed(table, query)
    ranked = sorted(timed, key=lambda pair: (-pair[0], pair[1].sort_key))
    items: list[dict[str, Any]] = []
    for _, item in ranked[:limit]:
        row = _row(table, item)
        row["path"] = _above(table, item)
        items.append(row)
    return {
        "view": "slowest",
        "log": log_summary(table),
        "query": describe_filter(query),
        "edges_ms": list(LATENCY_EDGES_MS),
        "histogram": _histogram([elapsed for elapsed, _ in timed]),
        "timed": len(timed),
        "limit": limit,
        "max_limit": MAX_LIMIT,
        "items": items,
    }


# ── By kind ──────────────────────────────────────────────────────────────────────────


def _outcome_of(item: Item) -> str:
    if item.unfinished:
        return "unfinished"
    return item.outcome or "none"


def time_statistics(times: list[float]) -> dict[str, Any]:
    """The median, 95th percentile (nearest rank), longest, and total of *times*, in ms.

    By kind uses it, and so does the GitHub plugin's request report, so a median means one
    thing in both.
    """

    ordered = sorted(times)
    return {
        "p50_ms": _percentile(ordered, 50),
        "p95_ms": _percentile(ordered, 95),
        "max_ms": round(ordered[-1], 1) if ordered else None,
        "total_ms": round(sum(ordered), 1),
    }


def by_kind(table: Table, query: Query) -> dict[str, Any]:
    """Per kind, and per name within it: how many, how they ended, and how long they took."""

    groups: dict[str, list[Item]] = defaultdict(list)
    for item in table.items:
        if _matches(query, table, item):
            groups[item.kind].append(item)
    order = [kind for kind in event_log.KINDS if kind in groups]
    order += sorted(kind for kind in groups if kind not in event_log.KINDS)
    everything: list[float] = []
    kinds: list[dict[str, Any]] = []
    for kind in order:
        members = groups[kind]
        times = [t for item in members if (t := table.elapsed_ms(item)) is not None]
        everything += times
        outcomes: dict[str, int] = {}
        for item in members:
            word = _outcome_of(item)
            outcomes[word] = outcomes.get(word, 0) + 1
        by_name: dict[str, list[Item]] = defaultdict(list)
        for item in members:
            by_name[item.name].append(item)
        names: list[dict[str, Any]] = []
        for name, named in by_name.items():
            named_times = [t for item in named if (t := table.elapsed_ms(item)) is not None]
            names.append(
                {
                    "name": name,
                    "count": len(named),
                    "failed": sum(
                        1 for item in named if item.unfinished or item.outcome in FAILURE_OUTCOMES
                    ),
                    **time_statistics(named_times),
                }
            )
        names.sort(key=lambda row: (-row["total_ms"], -row["count"], row["name"]))
        kinds.append(
            {
                "kind": kind,
                "count": len(members),
                "timed": len(times),
                "outcomes": dict(sorted(outcomes.items(), key=lambda pair: (-pair[1], pair[0]))),
                **time_statistics(times),
                "histogram": _histogram(times),
                "names": names[:NAMES_SHOWN],
                "names_more": max(0, len(names) - NAMES_SHOWN),
            }
        )
    return {
        "view": "kinds",
        "log": log_summary(table),
        "query": describe_filter(query),
        "edges_ms": list(LATENCY_EDGES_MS),
        "histogram": _histogram(everything),
        "kinds": kinds,
    }


# ── Errors ───────────────────────────────────────────────────────────────────────────


def _iso_ms(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _probe_latency_ms(attrs: Mapping[str, Any], dur_ms: float | None) -> float | None:
    """Best single latency figure in milliseconds for a reachability ``probe`` span."""

    connect_ms = _number(attrs.get("connect_ms"))
    if connect_ms is not None:
        return round(connect_ms, 1)
    addresses = attrs.get("addresses")
    if isinstance(addresses, list):
        attempt_times = [
            ms
            for entry in addresses
            if isinstance(entry, Mapping) and (ms := _number(entry.get("ms"))) is not None
        ]
        if attempt_times:
            return round(min(attempt_times), 1)
    dns_ms = _number(attrs.get("dns_ms"))
    if dns_ms is not None:
        return round(dns_ms, 1)
    return round(dur_ms, 1) if dur_ms is not None else None


def _connectivity_events(table: Table, kinds: tuple[str, ...]) -> list[dict[str, Any]]:
    """Correlated connectivity transitions and reachability probes (both reachable and
    failed), newest first, bounded to :data:`CONNECTIVITY_EVENTS_SHOWN`."""

    matched: list[Item] = []
    for item in table.items:
        if kinds and item.kind not in kinds:
            continue
        if (item.kind == "connectivity" and item.name == "connectivity.transition") or (
            item.kind == "probe" and item.ended
        ):
            matched.append(item)

    matched.sort(key=lambda item: item.sort_key, reverse=True)
    events: list[dict[str, Any]] = []
    for item in matched[:CONNECTIVITY_EVENTS_SHOWN]:
        attrs = item.attrs
        if item.kind == "connectivity":
            probe_reachable = attrs.get("probe_reachable")
            events.append(
                {
                    "kind": "connectivity",
                    "key": item.key,
                    "ts": _iso_ms(item.start),
                    "start_ms": table.offset_ms(item),
                    "event": _text(attrs.get("event")) or "state_changed",
                    "state": _text(attrs.get("state")) or "unknown",
                    "host": _text(attrs.get("host")),
                    "cause": _text(attrs.get("cause")),
                    "detail": _text(attrs.get("detail")),
                    "recovery_epoch": _whole(attrs.get("recovery_epoch")),
                    "probe_reachable": probe_reachable
                    if isinstance(probe_reachable, bool)
                    else None,
                    "probe_verdict": _text(attrs.get("probe_verdict")),
                    "probe_latency_ms": _number(attrs.get("probe_latency_ms")),
                }
            )
        else:
            verdict_raw = _text(attrs.get("verdict"))
            reachable = item.outcome == "ok" or verdict_raw == "reachable"
            verdict = verdict_raw or (
                "reachable" if reachable else _text(attrs.get("cause")) or "failed"
            )
            target = (
                _text(attrs.get("target")) or item.name.removeprefix("probe ").strip() or item.name
            )
            control_raw = attrs.get("control")
            control = (
                {
                    "target": _text(control_raw.get("target")),
                    "verdict": _text(control_raw.get("verdict")),
                }
                if isinstance(control_raw, Mapping)
                else None
            )
            events.append(
                {
                    "kind": "probe",
                    "key": item.key,
                    "ts": _iso_ms(item.start),
                    "start_ms": table.offset_ms(item),
                    "target": target,
                    "outcome": item.outcome or ("ok" if reachable else "failed"),
                    "reachable": reachable,
                    "verdict": verdict,
                    "latency_ms": _probe_latency_ms(attrs, item.dur_ms),
                    "dur_ms": item.dur_ms,
                    "dns_ms": _number(attrs.get("dns_ms")),
                    "via_proxy": attrs.get("via_proxy") is True,
                    "message": _text(attrs.get("message")),
                    "control": control,
                }
            )
    return events


def errors(table: Table, kinds: tuple[str, ...]) -> dict[str, Any]:
    """The failures grouped by cause, the page's reports apart, and the unfinished work.

    The grouping is ``/api/event-log/failures``'s, over the whole file rather than a
    window. A span with no ``end`` record is listed apart, longest first: it is work the
    log shows started and never finished, which no outcome says. ``cancelled`` and
    ``abandoned`` spans and routine ``git rev-parse --verify`` exit-1 existence checks are
    counted under ``not_failures`` rather than failures of the work. Correlated
    connectivity transitions and reachability probes (both reachable and failed) are
    surfaced in ``connectivity``, newest first.
    """

    tally = FailureTally(kinds=kinds, link=None)
    for item in table.items:
        if item.record is not None:
            tally.add(item.record, file=None, origin=item.key)
    unfinished = sorted(
        (
            (elapsed, item)
            for item in table.spans.values()
            if item.unfinished
            and (not kinds or item.kind in kinds)
            and (elapsed := table.elapsed_ms(item)) is not None
        ),
        key=lambda pair: (-pair[0], pair[1].sort_key),
    )
    unfinished_rows: list[dict[str, Any]] = []
    for _, item in unfinished[:UNFINISHED_SHOWN]:
        row = _row(table, item)
        row["path"] = _above(table, item)
        unfinished_rows.append(row)
    quiet: dict[str, int] = dict(tally.not_failures)
    for item in table.spans.values():
        if item.outcome in ("cancelled", "abandoned") and (not kinds or item.kind in kinds):
            quiet[item.outcome] = quiet.get(item.outcome, 0) + 1
    return {
        "view": "errors",
        "log": log_summary(table),
        "kinds": list(kinds),
        "failures": tally.total,
        "causes": _with_paths(tally.causes(), table),
        "connectivity": _connectivity_events(table, kinds),
        "probe": tally.probe,
        "page_reports": tally.page_reports(),
        "unfinished": {
            "total": len(unfinished),
            "shown": len(unfinished_rows),
            "rows": unfinished_rows,
        },
        "not_failures": dict(sorted(quiet.items())),
    }


def _with_paths(causes: list[dict[str, Any]], table: Table) -> list[dict[str, Any]]:
    """Each example's spans above it and CLI-first labels, from the span its ``key`` names:
    the timeline opens that key, and an example of another process never names this one's span."""

    for group in causes:
        for example in group["examples"]:
            span = table.spans.get(example.get("key", ""))
            if span is not None:
                example["path"] = _above(table, span)
                semantics = event_log_semantics.describe_item(
                    span.kind, span.name, span.attrs, caller=span.caller
                )
                if semantics.cli is not None:
                    example["cli"] = semantics.cli
                if semantics.summary is not None:
                    example["summary"] = semantics.summary
                if span.caller is not None:
                    example["caller"] = span.caller
    return causes


def parse_kinds(raw: str | None) -> tuple[str, ...]:
    """The kinds in a comma-separated list, or a ``ViewError``."""

    try:
        return choices(raw, event_log.KINDS, "kind")
    except QueryError as exc:
        raise ViewError(str(exc), "invalid_query") from exc


def parse_traffic(raw: str | None) -> tuple[str, ...]:
    """The traffic categories in a comma-separated list, or a ``ViewError``."""

    try:
        return choices(raw, event_log.TRAFFIC_CATEGORIES, "traffic")
    except QueryError as exc:
        raise ViewError(str(exc), "invalid_query") from exc


def parse_page(params: dict[str, str], *, default_limit: int) -> tuple[int, int]:
    """``(offset, limit)`` from *params*."""

    return _offset(params.get("offset")), _limit(params.get("limit"), default_limit)


__all__ = [
    "ALWAYS_NETWORK_KINDS",
    "CONNECTIVITY_EVENTS_SHOWN",
    "DEFAULT_SLOWEST_ROWS",
    "DEFAULT_TIMELINE_ROWS",
    "LATENCY_EDGES_MS",
    "MAX_LIMIT",
    "MAX_TABLES_KEPT",
    "MAX_VIEW_BYTES",
    "ORDERS",
    "VIEW_OUTCOMES",
    "Item",
    "Table",
    "ViewError",
    "build_table",
    "by_kind",
    "describe_filter",
    "errors",
    "filter_network",
    "filter_tool",
    "filter_traffic",
    "log_summary",
    "parse_filter",
    "parse_kinds",
    "parse_order",
    "parse_page",
    "parse_traffic",
    "remember",
    "remembered",
    "slowest",
    "time_statistics",
    "timeline",
]
