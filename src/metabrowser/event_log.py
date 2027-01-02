"""The structured event log: what the server did and how long it took, one JSON line each.

A served process writes every HTTP request, each background job wrapped in :func:`job`,
and every ``git`` and ``gh`` process it runs to completion to a JSON Lines file in the
user's state directory (:func:`log_directory`), with the time each took and how it
ended. A streaming ``git`` session (``spawn_git_process``), whose streams its caller
reads, is not a span of its own; the request that reads it is. The stderr log's
slow-request warning covers only requests; the work a page waits on after its request
has returned, such as a pull request's refresh or a comparison's listing, is recorded
only here. The specification is
``docs/project/specs/active/plan-2026-11-19-structured-event-log.md``, and
``docs/dev-realtime-debugging.md`` says how to read it.

**Spans.** Each unit of work is a span with an integer ``span`` ID, unique within its
process, and the ``parent`` span that was current where it started: a job started by a
request names the request, and a ``gh`` process the job ran names the job. The current
span lives in a context variable, so ``asyncio.create_task`` and ``asyncio.to_thread``
carry it into the work they start.

**Records.** A span writes an ``end`` record when it finishes, carrying its duration,
measured on the monotonic clock, and its ``outcome``. A job also writes a ``start``
record, because what started it and when is the fact that matters when it never ends;
a request or process does not, which keeps quick work to one line. Any span still open
:data:`OPEN_AFTER_MS` after it began writes an ``open`` record, and another each time its
age doubles, so work that never finishes is on disk within seconds of being late, and a
hung job costs a handful of lines rather than one per second. At shutdown each span
still open ends ``abandoned``. The record's fields are documented on :func:`record`.

**Cost.** With no log open, a span is one global read and returns a shared no-op span.
With one open, an ``end`` record is one ``json.dumps`` and one ``os.write`` to a file
opened ``O_APPEND``. Measured 2026-11-19 on one macOS machine at load average 8, Python
3.14.7, by timing the request middleware around an application that answers at once,
20,000 requests in each of seven rounds: 5.3 µs a request without a log and 28.5 µs
with one, so the log adds about 23 µs to a request: under 0.3% of the median request
(8.3 ms) of the pull request page measured at :data:`MAX_FILE_BYTES`, and under a tenth
of its quickest (0.3 ms).

**Bounds.** A file rolls to a new segment past :data:`MAX_FILE_BYTES`, and every roll and
every open deletes the oldest files in the directory until the rest fit in
:data:`MAX_TOTAL_BYTES`, so several servers sharing the directory share one bound; the
segment each running server writes is never deleted, so each adds at most one segment
to it (:func:`prune`). A line is at most :data:`MAX_LINE_BYTES`.

**Failures.** Logging never fails the work it records: a record that cannot be encoded is
dropped, text that cannot be encoded is escaped, and a write that fails or is short
pauses the log, which tries a fresh segment after :data:`RETRY_FIRST_S`, doubling to
:data:`RETRY_MAX_S`. A segment deleted while open is replaced within a watch interval.

**Privacy.** The log is the user's own, owner-only (``0700`` directory, ``0600`` files,
through :mod:`metabrowser.home`), and holds request paths, command arguments, and the
folders they name. It never holds a token or credential: sensitive ``gh`` headers and
fields (``Authorization``, ``Cookie``, ``X-Api-Key``, ``token``, ``password``, ``secret``)
are redacted, and every command argument and process text is passed through
:func:`redact_secrets` / :func:`redact`. Non-secret arguments (such as repository names,
pull request numbers, conditional ETags, and GraphQL queries) are recorded in full so
users can see the exact commands that ran.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import itertools
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from collections.abc import Awaitable, Callable, Coroutine, Generator, Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser.settings import SLOW_OPERATION_LOG_SECONDS

log = logging.getLogger(__name__)

# The version of the record's shape. A reader refuses a line with another version
# rather than guess; a change to a field's meaning, or a field removed, raises it.
SCHEMA_VERSION: Final = 1

Kind = Literal[
    "request",
    "job",
    "subprocess",
    "browser",
    "lifecycle",
    "loop",
    "probe",
    "connectivity",
]
EventType = Literal["start", "end", "open", "mark"]
Outcome = Literal["ok", "failed", "timeout", "cancelled", "abandoned", "never_completed"]
ProcessRole = Literal["served", "one_shot"]
Policy = Literal["enabled", "disabled", "suppressed", "startup_failed"]
PolicySource = Literal["default", "environment", "served_directory", "startup"]
WriterState = Literal["recording", "paused", "unavailable", "not_started"]
TrafficCategory = Literal["api", "git_sync", "tool", "local", "link"]
TRAFFIC_CATEGORIES: Final[tuple[str, ...]] = ("api", "git_sync", "tool", "local", "link")
KINDS: Final[tuple[str, ...]] = (
    "request",
    "job",
    "subprocess",
    "browser",
    "lifecycle",
    "loop",
    "probe",
    "connectivity",
)
EVENT_TYPES: Final[tuple[str, ...]] = ("start", "end", "open", "mark")
OUTCOMES: Final[tuple[str, ...]] = (
    "ok",
    "failed",
    "timeout",
    "cancelled",
    "abandoned",
    "never_completed",
)
# Terminal outcomes that represent a failure of the work itself (as opposed to ``cancelled``
# when a caller left or ``abandoned`` when the server stopped). Shared by ``ActivityMeter``,
# ``event_log_route.FailureTally``, and ``event_log_views``.
FAILURE_OUTCOMES: Final[tuple[str, ...]] = ("failed", "timeout", "never_completed")

# A span still open this long after it began writes an ``open`` record: the slow-request
# warning's threshold (``SLOW_OPERATION_LOG_SECONDS``), so "slow" means one thing in the
# stderr log and here.
OPEN_AFTER_MS: Final[float] = SLOW_OPERATION_LOG_SECONDS * 1000
# How often the watcher thread looks for late spans and pings the event loop. An open
# record is written at most this long after its span crossed a threshold.
WATCH_INTERVAL_S: Final[float] = 1.0
# One segment's size before it rolls. Two MiB is the size below which Metabrowser's own
# JSONL view parses a file whole (``_LARGE_FILE_BYTES`` in ``jsonl_view.py``), so every
# segment opens in Metabrowser without truncation. Measured 2026-11-19 on this machine:
# serving jlevy/metabrowser#600 from a cached clone, startup and the first minute of its
# page (with GitHub unreachable, so three refreshes timed out) wrote 278 records, 72 KB,
# about 270 bytes a record; a folder's README page wrote 90 records, 24.5 KB. A segment
# holds about 29 such pull request visits.
MAX_FILE_BYTES: Final[int] = 2 * 1024 * 1024
# Every segment in the directory together, across the servers that share it: sixteen
# segments, about 460 pull request visits at the size above.
MAX_TOTAL_BYTES: Final[int] = 32 * 1024 * 1024
# The longest line written. A record past it keeps its core fields and drops ``attrs``,
# saying how long they were. Measured 2026-12-27: the largest ``gh api graphql`` command
# Metabrowser runs (``pull_cores._batch_query(25)`` with its complete 732-line query
# document and 25 ``-F`` PR variables, 63 args) encodes to 33,732 bytes; 64 KiB leaves
# ~2x headroom so real ``gh`` and ``git`` invocations record every argument untruncated
# while still bounding pathological lines to 1/32 of ``MAX_FILE_BYTES``.
MAX_LINE_BYTES: Final[int] = 64 * 1024
# The longest text kept from a process's stderr or an error message: enough for gh's or
# Git's last error lines.
MAX_TEXT_CHARS: Final[int] = 600
# How far back recent_failures counts, and the most failures it remembers: a message
# can say a failure is one of many in the last hour. An hour of gh calls failing at the
# measured worst (one refresh every few seconds) is well under the kept count.
RECENT_WINDOW_S: Final[float] = 3600.0
RECENT_FAILURES_KEPT: Final[int] = 2048
# A record's name past this many characters is cut when the record is too long to keep
# whole (:data:`MAX_LINE_BYTES`), so the line that says so fits.
_FALLBACK_NAME_CHARS: Final = 200
# After a write fails, the log tries a fresh segment after this long, doubling to the
# most, so a full disk that clears or a directory recreated brings it back.
RETRY_FIRST_S: Final[float] = 1.0
RETRY_MAX_S: Final[float] = 60.0
# Where the log's files live below the state directory, and how they are named:
# ``events-<UTC start>-p<pid>-<segment>.jsonl``, so names sort by start, then segment.
EVENTS_DIRECTORY: Final = "events"
FILE_PREFIX: Final = "events-"
FILE_SUFFIX: Final = ".jsonl"
_FILE_NAME = re.compile(r"^events-(\d{8}T\d{6}Z)-p(\d{1,10})-(\d{3,6})\.jsonl$")
# The environment variable that turns the log off for a served process: 0, false, no,
# or off. The test suite sets it, so a server a test starts writes nothing in a home.
ENABLE_ENV: Final = "METABROWSER_EVENT_LOG"
_OFF: Final = frozenset({"0", "false", "no", "off"})
# The request header a page names its request by, which the request's record carries as
# its ``client``, and the work the request starts inherits (static/event-reports.js). A
# page's ID is ``<page>``, and each of its requests ``<page>-<n>``, so a filter on the
# page's ID finds all of them (``event_log_route``).
CLIENT_HEADER: Final = "x-metabrowser-client"
# What a client ID may be: letters, digits, and ``-_.:``, at most 64 characters, the
# longest the log route filters on. Anything else is not recorded.
_CLIENT_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# GitHub's token prefixes (ghp_, gho_, ghu_, ghs_, ghr_) and fine-grained tokens.
_TOKEN = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})\b")
# Strictly linear O(N): bounded RFC 3986 scheme length with negative lookbehind on
# scheme characters prevents repeated backtracking across hyphenated or dotted text.
# Still matches greedily to the last ``@`` before the host, as
# ``cache.lender.redact_userinfo`` reads a userinfo.
_URL_CREDENTIALS = re.compile(
    r"(?<![A-Za-z0-9+.-])([a-z][a-z0-9+.-]{0,31}://)[^/\s]+@",
    re.IGNORECASE,
)
# Match to end of line so multi-cookie ``Cookie``/``Set-Cookie`` headers (``a=1; b=2``)
# and comma-separated ``Authorization`` schemes (``Digest ...``, ``AWS4-HMAC-SHA256 ...``)
# are redacted in full.
_AUTH_HEADER = re.compile(r"(?i)\b((?:proxy-)?authorization|(?:set-)?cookie)(\s*[:=]\s*)[^\r\n]*")
_SCHEME_CREDENTIAL = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{4,}")
# Strictly linear O(N) secret-field redaction: scan each ``name[:=]value`` token once
# with a single maximal identifier match (no overlapping quantifiers) and redact when the
# identifier contains a secret keyword (including compound names such as ``access_token``,
# ``client_secret``, ``GITHUB_TOKEN``, ``X-CSRFToken``, ``x-api-key``, ``session_id``).
_KEY_VALUE_TOKEN = re.compile(r"(?<![\w-])([\w-]+)(\s*[:=]\s*)([^\s,;]+)")
_SECRET_KEY_NAME = re.compile(
    r"(?i)(?:token|password|passwd|secret|api[_-]?key|credential|private[_-]?key|session)"
)


def _redact_secret_field_match(match: re.Match[str]) -> str:
    if _SECRET_KEY_NAME.search(match.group(1)):
        return f"{match.group(1)}{match.group(2)}[redacted]"
    return match.group(0)


def client_id(raw: str | bytes | None) -> str | None:
    """*raw* as a client ID, or ``None`` when it is not one (:data:`CLIENT_HEADER`)."""

    if raw is None:
        return None
    text = raw.decode("latin-1") if isinstance(raw, bytes) else raw
    return text if _CLIENT_ID.fullmatch(text) else None


def redact_secrets(text: str) -> str:
    """*text* without tokens, URL credentials, auth headers, escape codes, or control chars.

    Never truncates *text* or inserts ellipses, so command arguments and queries stay
    complete while secrets are always stripped. Runs in strictly linear O(N) time.
    """

    cleaned = _ANSI.sub("", text)
    cleaned = _CONTROL.sub(" ", cleaned)
    cleaned = _TOKEN.sub("[token]", cleaned)
    if "://" in cleaned and "@" in cleaned:
        cleaned = _URL_CREDENTIALS.sub(r"\1[credentials]@", cleaned)
    has_kv = ":" in cleaned or "=" in cleaned
    if has_kv:
        cleaned = _AUTH_HEADER.sub(r"\1\2[redacted]", cleaned)
    cleaned = _SCHEME_CREDENTIAL.sub(r"\1 [redacted]", cleaned)
    if has_kv:
        cleaned = _KEY_VALUE_TOKEN.sub(_redact_secret_field_match, cleaned)
    return cleaned


def redact(text: str, *, limit: int | None = MAX_TEXT_CHARS) -> str:
    """*text* without tokens, URL credentials, escape codes, or control characters.

    When *limit* is given, keeps the end of a long text, where a process writes the error
    that explains it.
    """

    cleaned = redact_secrets(text).strip()
    if limit is not None and len(cleaned) > limit:
        cleaned = "…" + cleaned[-(limit - 1) :]
    return cleaned


def describe_error(exc: BaseException) -> str:
    """``Type: message``, redacted and bounded, for a record's ``error``."""

    message = str(exc)
    return redact(f"{type(exc).__name__}: {message}" if message else type(exc).__name__)


def stderr_tail(data: bytes) -> str:
    """The end of a process's stderr, decoded and redacted."""

    return redact(data[-4 * MAX_TEXT_CHARS :].decode("utf-8", errors="replace"))


# Rolling window & rate settings for the in-memory activity meter served by ``GET /api/health``:
# 24 ten-second buckets (240 s / 4 m total window, matching the 24-bar popover meter 1:1)
# and a 10 s rolling transfer-speed window (1 bucket), zero disk I/O, always active even
# when the JSONL log is off. Keeping bucket, speed, and total intervals as explicit
# constants lets future UI settings tune them cleanly.
ACTIVITY_BUCKET_S: Final[int] = 10
ACTIVITY_RATE_WINDOW_S: Final[int] = 10
ACTIVITY_WINDOW_S: Final[int] = 240
ACTIVITY_IN_FLIGHT_NAMES_LIMIT: Final[int] = 8
# Git subprocess names that always perform upstream network I/O rather than local repository reads.
_UPSTREAM_GIT_NAMES: Final[frozenset[str]] = frozenset(
    {"git fetch", "git ls-remote", "git clone", "git pull", "git push"}
)
# Subcommands of ``git remote`` that contact the remote server (as opposed to local
# metadata reads/writes such as ``get-url``, ``set-url``, ``add``, ``remove``, or ``-v``).
_UPSTREAM_GIT_REMOTE_SUBCOMMANDS: Final[frozenset[str]] = frozenset({"prune", "update", "show"})
# Background job names / method suffixes that drive remote Git wire transport (``git fetch`` /
# mirror store sync) so they classify as ``"git_sync"`` even while queued or failed before
# spawning a child ``git`` subprocess.
_GIT_SYNC_JOB_NAMES: Final[frozenset[str]] = frozenset(
    {
        "git.fetch_into_store",
        "checkout_store.CheckoutStore._acquire_job",
        "mirror_refresh.StoreSession._refresh_job",
        "mirror_refresh.MirrorSession._refresh_job",
        "mirror_refresh.StoreSession._follow",
        "mirror_refresh.MirrorSession._follow",
    }
)
_GIT_SYNC_JOB_SUFFIXES: Final[tuple[str, ...]] = (
    "._refresh_job",
    "._acquire_job",
    "._follow",
)
# Request path prefixes excluded from request-span logging and ActivityMeter counting so
# polling health or inspecting live logs never creates self-observation feedback loops.
_QUIET_HEALTH_PREFIXES: Final[tuple[str, ...]] = (
    "/api/health",
    "/api/event-log/view",
)


def _nonneg_int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _is_upstream_git_remote(attrs: Mapping[str, Any]) -> bool:
    """Whether a ``git remote`` subprocess contacts the remote server.

    ``git remote prune``, ``git remote update``, and ``git remote show`` (without ``-n``)
    hit the remote; ``git remote -v``, ``get-url``, ``set-url``, ``add``, ``remove``,
    ``rename``, and bare ``git remote`` only read or edit local config. When ``args`` is
    absent (e.g. a synthetic span), treat it as upstream.
    """

    args = attrs.get("args")
    if not isinstance(args, list):
        return True
    rest = [a for a in args[1:] if isinstance(a, str)]
    sub = next((a for a in rest if not a.startswith("-")), None)
    if sub not in _UPSTREAM_GIT_REMOTE_SUBCOMMANDS:
        return False
    return not (sub == "show" and ("-n" in rest or "--no-query" in rest))


def classify_traffic(
    kind: str,
    name: str,
    attrs: Mapping[str, Any] | None = None,
) -> TrafficCategory:
    """Classify an event-log span or record into a provider-agnostic traffic category.

    Single source of truth shared by :class:`ActivityMeter`,
    :mod:`metabrowser.event_log_views`, and ``/api/event-log/view/*``:

    - Honors explicit ``attrs["traffic"]`` first so future forge/service plugins
      (GitLab, Bitbucket, HTTP API clients) plug straight in without string matching.
    - ``probe`` and ``connectivity`` records -> ``"link"``.
    - Explicit ``attrs["service"]`` -> ``"api"``.
    - Upstream ``git`` wire transport (``git fetch``, ``git clone``, ``git ls-remote``,
      ``git pull``, ``git push``, remote-querying ``git remote prune/update/show``, or
      ``git.fetch_into_store``) -> ``"git_sync"``.
    - Remote forge/service API calls (``gh ...``, ``glab ...``, or non-git subprocesses
      carrying ``network=True`` or ``host``) -> ``"api"``.
    - Everything else (loopback ``/api/*`` HTTP requests, local ``git`` CLI reads, local
      background jobs, ``browser``, ``loop``, ``lifecycle``) -> ``"local"``.
    """

    meta = attrs if attrs is not None else {}
    explicit = meta.get("traffic")
    if explicit == "api":
        return "api"
    if explicit == "git_sync":
        return "git_sync"
    if explicit == "tool":
        return "tool"
    if explicit == "local":
        return "local"
    if explicit == "link":
        return "link"
    if kind in ("probe", "connectivity"):
        return "link"
    service = meta.get("service")
    if isinstance(service, str) and service:
        return "api"
    if kind == "subprocess":
        if name in _UPSTREAM_GIT_NAMES or (name == "git remote" and _is_upstream_git_remote(meta)):
            return "git_sync"
        if name == "git" or name.startswith("git "):
            if meta.get("network") is True:
                return "git_sync"
            tool = meta.get("tool")
            return "tool" if isinstance(tool, str) and tool else "local"
        if (
            name == "gh"
            or name.startswith("gh ")
            or name == "glab"
            or name.startswith("glab ")
            or meta.get("network") is True
            or (isinstance(meta.get("host"), str) and bool(meta["host"]))
        ):
            return "api"
        tool = meta.get("tool")
        if isinstance(tool, str) and tool:
            return "tool"
        return "local"
    if kind == "job":
        if (
            name in _GIT_SYNC_JOB_NAMES
            or name.endswith(_GIT_SYNC_JOB_SUFFIXES)
            or (name.startswith("git.") and "network" in meta)
        ):
            return "git_sync"
        if meta.get("network") is True:
            return "api"
        if "network" in meta and not name.endswith(".observe"):
            return "api"
        host = meta.get("host")
        if isinstance(host, str) and host:
            return "api"
    return "local"


def classify_provider(
    kind: str,
    name: str,
    attrs: Mapping[str, Any] | None = None,
) -> str | None:
    """Identify the optional service/tool provider for a span (e.g. ``"github"``, ``"git"``)."""

    del kind
    meta = attrs if attrs is not None else {}
    for key in ("provider", "service"):
        explicit = meta.get(key)
        if isinstance(explicit, str) and explicit:
            return explicit
    if name == "gh" or name.startswith("gh "):
        return "github"
    if name == "glab" or name.startswith("glab "):
        return "gitlab"
    if name == "git" or name.startswith("git ") or name == "git.fetch_into_store":
        return "git"
    host = meta.get("host")
    if isinstance(host, str) and host:
        lowered = host.lower()
        if lowered == "github.com" or lowered.endswith(".github.com"):
            return "github"
        if lowered == "gitlab.com" or lowered.endswith(".gitlab.com"):
            return "gitlab"
    return None


def classify_tool(
    kind: str,
    name: str,
    attrs: Mapping[str, Any] | None = None,
) -> str | None:
    """Identify the CLI tool tag for a span or record (e.g. ``"fdu"``, ``"rg"``, ``"gh"``, ``"git"``).

    Honors explicit ``attrs["tool"]`` first; for legacy ``gh``/``git`` subprocess records
    recorded without ``attrs["tool"]``, falls back to the subprocess program basename so
    ``?tool=gh`` and ``?tool=git`` work seamlessly across older and newer segments.
    """

    meta = attrs if attrs is not None else {}
    explicit = meta.get("tool")
    if isinstance(explicit, str) and explicit:
        return explicit
    if kind == "subprocess":
        program = name.split(" ", 1)[0].strip()
        base = os.path.basename(program) if program else ""
        if base in ("gh", "git"):
            return base
    return None


def is_network_subprocess(name: str, attrs: Mapping[str, Any]) -> bool:
    """Whether a ``subprocess`` span performs upstream network I/O rather than local CLI work.

    Delegates to :func:`classify_traffic` so :class:`ActivityMeter` and
    :mod:`metabrowser.event_log_views` agree on every subprocess.
    """

    return classify_traffic("subprocess", name, attrs) in ("api", "git_sync")


def is_network_job(name: str, attrs: Mapping[str, Any]) -> bool:
    """Whether a ``job`` span belongs to an origin/remote refresh workflow.

    Delegates to :func:`classify_traffic` so :mod:`metabrowser.event_log_views` agrees
    with ``traffic=`` filtering and ``filter=network`` on every remote refresh job.
    """

    return classify_traffic("job", name, attrs) in ("api", "git_sync")


def _has_explicit_traffic_or_service(attrs: Mapping[str, Any]) -> bool:
    explicit = attrs.get("traffic")
    if explicit in TRAFFIC_CATEGORIES:
        return True
    service = attrs.get("service")
    return isinstance(service, str) and bool(service)


def _span_category(kind: str, name: str, attrs: Mapping[str, Any]) -> TrafficCategory | None:
    """Classify a span for :class:`ActivityMeter` through :func:`classify_traffic`.

    Honors explicit ``attrs["traffic"]`` and ``attrs["service"]`` on every span kind so
    non-subprocess API plugins (e.g. HTTP clients) plug directly into MenuMeters, while
    keeping untagged parent ``job`` wrappers (``RefreshCoordinator`` and
    ``git.fetch_into_store``) and local ``subprocess`` reads returning ``None`` so leaf
    subprocesses are never double-counted and local ``git`` reads stay out of remote bars.
    """

    traffic = classify_traffic(kind, name, attrs)
    if _has_explicit_traffic_or_service(attrs):
        return traffic
    if kind == "request":
        return traffic
    if kind == "probe":
        return traffic
    if kind == "subprocess":
        return traffic if traffic in ("api", "git_sync", "tool") else None
    return None


def _span_bytes(category: TrafficCategory, attrs: Mapping[str, Any]) -> tuple[int, int]:
    """Extract ``(bytes_in, bytes_out)`` from a span's recorded attributes."""

    if category == "local":
        bytes_in = _nonneg_int(attrs.get("req_bytes")) or _nonneg_int(attrs.get("request_bytes"))
        bytes_out = _nonneg_int(attrs.get("bytes")) or _nonneg_int(attrs.get("response_body_bytes"))
        return bytes_in, bytes_out
    if "response_body_bytes" in attrs:
        bytes_in = _nonneg_int(attrs.get("response_body_bytes"))
    elif "stdout_bytes" in attrs:
        bytes_in = _nonneg_int(attrs.get("stdout_bytes"))
    else:
        bytes_in = _nonneg_int(attrs.get("bytes"))
    bytes_out = (
        _nonneg_int(attrs.get("request_bytes"))
        or _nonneg_int(attrs.get("req_bytes"))
        or _nonneg_int(attrs.get("stdin_bytes"))
    )
    return bytes_in, bytes_out


class ActivityMeter:
    """In-memory rolling bucket counter (:data:`ACTIVITY_WINDOW_S` / :data:`ACTIVITY_BUCKET_S`)
    for remote API, Git Sync, external CLI Tools, Error, and Local server activity.

    Uses a Tier 5 leaf :class:`threading.Lock` (never held across ``await`` or I/O),
    performs zero disk writes, and stays active even when ``METABROWSER_EVENT_LOG=0``.
    Each bucket holds
    ``[api_ok, git_sync_ok, error_count, local_count, bytes_in, bytes_out, tool_ok]``
    (``tool_ok`` appended at index 6 so 6-tuple readers degrade cleanly).
    """

    def __init__(
        self,
        *,
        window_s: int = ACTIVITY_WINDOW_S,
        bucket_s: int = ACTIVITY_BUCKET_S,
        rate_window_s: int = ACTIVITY_RATE_WINDOW_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if bucket_s <= 0 or window_s <= 0 or window_s % bucket_s != 0:
            raise ValueError("window_s must be a positive multiple of bucket_s")
        if rate_window_s <= 0 or rate_window_s > window_s:
            raise ValueError("rate_window_s must be positive and <= window_s")
        self._lock = threading.Lock()
        self._bucket_s = bucket_s
        self._rate_window_s = rate_window_s
        self._window_s = window_s
        self._count = window_s // bucket_s
        self._clock = clock
        self._buckets: list[list[int]] = [[0, 0, 0, 0, 0, 0, 0] for _ in range(self._count)]
        self._tool_buckets: list[dict[str, list[int]]] = [{} for _ in range(self._count)]
        self._head_slot: int | None = None
        self._next_token = 1
        self._in_flight: dict[int, tuple[TrafficCategory, str, str | None]] = {}

    def _advance_locked(self, slot: int) -> None:
        if self._head_slot is None:
            self._head_slot = slot
            return
        delta = slot - self._head_slot
        if delta <= 0:
            return
        if delta >= self._count:
            self._buckets = [[0, 0, 0, 0, 0, 0, 0] for _ in range(self._count)]
            self._tool_buckets = [{} for _ in range(self._count)]
        else:
            del self._buckets[:delta]
            self._buckets.extend([0, 0, 0, 0, 0, 0, 0] for _ in range(delta))
            del self._tool_buckets[:delta]
            self._tool_buckets.extend({} for _ in range(delta))
        self._head_slot = slot

    def _record_locked(
        self,
        category: TrafficCategory,
        *,
        outcome: str,
        bytes_in: int,
        bytes_out: int,
        tool: str | None = None,
    ) -> None:
        slot = int(self._clock() // self._bucket_s)
        self._advance_locked(slot)
        bucket = self._buckets[-1]
        is_failure = outcome in FAILURE_OUTCOMES
        if category == "api":
            if outcome == "ok":
                bucket[0] += 1
            elif is_failure:
                bucket[2] += 1
        elif category == "git_sync":
            if outcome == "ok":
                bucket[1] += 1
            elif is_failure:
                bucket[2] += 1
        elif category == "tool":
            if outcome == "ok":
                bucket[6] += 1
            elif is_failure:
                bucket[2] += 1
        elif category == "link":
            # Healthy connectivity probes do not invent a 4th steady-traffic bar color;
            # failed or timed-out probes surface in Red Errors. Cancelled/abandoned
            # probes are not failures.
            if is_failure:
                bucket[2] += 1
        else:
            if is_failure:
                bucket[2] += 1
            else:
                bucket[3] += 1
        if bytes_in > 0:
            bucket[4] += bytes_in
        if bytes_out > 0:
            bucket[5] += bytes_out
        if tool and (outcome == "ok" or is_failure or bytes_in > 0):
            tool_map = self._tool_buckets[-1]
            counts = tool_map.get(tool)
            if counts is None:
                counts = [0, 0, 0]
                tool_map[tool] = counts
            if outcome == "ok":
                counts[0] += 1
            elif is_failure:
                counts[1] += 1
            if bytes_in > 0:
                counts[2] += bytes_in

    def enter(self, category: TrafficCategory, name: str, *, tool: str | None = None) -> int:
        """Mark one *category* operation named *name* as in flight; returns its token."""

        clean_tool = tool if tool else None
        with self._lock:
            token = self._next_token
            self._next_token += 1
            self._in_flight[token] = (category, name, clean_tool)
            return token

    def leave(
        self,
        token: int,
        *,
        outcome: str = "ok",
        bytes_in: int = 0,
        bytes_out: int = 0,
        tool: str | None = None,
    ) -> None:
        """Complete an in-flight operation and increment the current :data:`ACTIVITY_BUCKET_S` bucket."""

        with self._lock:
            entry = self._in_flight.pop(token, None)
            if entry is None:
                return
            resolved_tool = tool if tool else entry[2]
            self._record_locked(
                entry[0],
                outcome=outcome,
                bytes_in=max(0, bytes_in),
                bytes_out=max(0, bytes_out),
                tool=resolved_tool,
            )

    def record(
        self,
        category: TrafficCategory,
        *,
        outcome: str = "ok",
        bytes_in: int = 0,
        bytes_out: int = 0,
        tool: str | None = None,
    ) -> None:
        """Record a completed operation that was not entered as in flight."""

        clean_tool = tool if tool else None
        with self._lock:
            self._record_locked(
                category,
                outcome=outcome,
                bytes_in=max(0, bytes_in),
                bytes_out=max(0, bytes_out),
                tool=clean_tool,
            )

    def snapshot_with_clock(self) -> tuple[dict[str, Any], int, int]:
        """Return ``(snapshot, head_slot, slot_offset_ms)`` under one lock acquisition."""

        with self._lock:
            now = self._clock()
            slot = int(now // self._bucket_s)
            offset_ms = round((now - slot * self._bucket_s) * 1000)
            offset_ms = max(0, min(self._bucket_s * 1000 - 1, offset_ms))
            self._advance_locked(slot)
            buckets = [list(bucket) for bucket in self._buckets]
            api_names: list[str] = []
            git_sync_names: list[str] = []
            tool_names: list[str] = []
            local_names: list[str] = []
            by_tool: dict[str, int] = {}
            for cat, name, tool in self._in_flight.values():
                if cat == "api":
                    api_names.append(name)
                elif cat == "git_sync":
                    git_sync_names.append(name)
                elif cat == "tool":
                    tool_names.append(name)
                elif cat == "local":
                    local_names.append(name)
                if tool:
                    by_tool[tool] = by_tool.get(tool, 0) + 1
            names = [*api_names, *git_sync_names, *tool_names, *local_names][
                :ACTIVITY_IN_FLIGHT_NAMES_LIMIT
            ]
            tool_totals: dict[str, list[int]] = {}
            for tool_map in self._tool_buckets:
                for tid, counts in tool_map.items():
                    agg = tool_totals.get(tid)
                    if agg is None:
                        tool_totals[tid] = [counts[0], counts[1], counts[2]]
                    else:
                        agg[0] += counts[0]
                        agg[1] += counts[1]
                        agg[2] += counts[2]
            tools = {
                tid: {"ok": counts[0], "errors": counts[1], "bytes_in": counts[2]}
                for tid, counts in sorted(tool_totals.items())
            }
            snap = {
                "bucket_s": self._bucket_s,
                "rate_window_s": self._rate_window_s,
                "window_s": self._window_s,
                "in_flight": {
                    "api": len(api_names),
                    "git_sync": len(git_sync_names),
                    "tool": len(tool_names),
                    "local": len(local_names),
                    "by_tool": dict(sorted(by_tool.items())[:ACTIVITY_IN_FLIGHT_NAMES_LIMIT]),
                    "names": names,
                },
                "tools": tools,
                "buckets": buckets,
            }
            return snap, slot, offset_ms

    def snapshot(self) -> dict[str, Any]:
        """Return the JSON-serializable activity ring snapshot, oldest bucket first."""

        return self.snapshot_with_clock()[0]

    def reset(self, *, clock: Callable[[], float] | None = None) -> None:
        """Reset all buckets and in-flight state (for tests)."""

        with self._lock:
            if clock is not None:
                self._clock = clock
            self._buckets = [[0, 0, 0, 0, 0, 0, 0] for _ in range(self._count)]
            self._tool_buckets = [{} for _ in range(self._count)]
            self._head_slot = None
            self._in_flight.clear()


_activity_meter: ActivityMeter = ActivityMeter()


def activity_snapshot() -> dict[str, Any]:
    """Current rolling activity snapshot from the process-wide :class:`ActivityMeter`."""

    return _activity_meter.snapshot()


def activity_snapshot_with_clock() -> tuple[dict[str, Any], int, int]:
    """Current rolling activity snapshot plus ``(head_slot, slot_offset_ms)``."""

    return _activity_meter.snapshot_with_clock()


def enter_activity(category: TrafficCategory, name: str, *, tool: str | None = None) -> int:
    """Register an in-flight activity directly on the process-wide :class:`ActivityMeter`."""

    return _activity_meter.enter(category, name, tool=tool)


def leave_activity(
    token: int,
    *,
    outcome: str = "ok",
    bytes_in: int = 0,
    bytes_out: int = 0,
    tool: str | None = None,
) -> None:
    """Complete a direct :func:`enter_activity` token on the process-wide meter."""

    _activity_meter.leave(token, outcome=outcome, bytes_in=bytes_in, bytes_out=bytes_out, tool=tool)


def reset_activity_meter(*, clock: Callable[[], float] | None = None) -> ActivityMeter:
    """Reset the process-wide :class:`ActivityMeter` (optionally replacing its clock for tests)."""

    _activity_meter.reset(clock=clock)
    return _activity_meter


def _span_tool(attrs: Mapping[str, Any]) -> str | None:
    tool = attrs.get("tool")
    return tool if isinstance(tool, str) and tool else None


def _start_meter_span(target: Span) -> None:
    category = _span_category(target.kind, target.name, target.attrs)
    if category is not None:
        target._meter_category = category
        target._meter_token = _activity_meter.enter(
            category, target.name, tool=_span_tool(target.attrs)
        )


def _finish_meter_span(target: Span, outcome: Outcome) -> None:
    token = target._meter_token
    category = target._meter_category or _span_category(target.kind, target.name, target.attrs)
    target._meter_token = None
    target._meter_category = None
    tool = _span_tool(target.attrs)
    if category is None:
        if token is not None:
            _activity_meter.leave(token, outcome=outcome, tool=tool)
        return
    bytes_in, bytes_out = _span_bytes(category, target.attrs)
    if token is not None:
        _activity_meter.leave(
            token, outcome=outcome, bytes_in=bytes_in, bytes_out=bytes_out, tool=tool
        )
    else:
        _activity_meter.record(
            category, outcome=outcome, bytes_in=bytes_in, bytes_out=bytes_out, tool=tool
        )


class Span:
    """One unit of work being timed. Ended once; a second end changes nothing."""

    __slots__ = (
        "_ended",
        "_meter_category",
        "_meter_token",
        "_next_open_ms",
        "_stopped",
        "attrs",
        "client",
        "id",
        "kind",
        "min_ms",
        "name",
        "parent",
        "started",
        "started_wall",
    )

    def __init__(
        self,
        span_id: int,
        parent: int | None,
        kind: Kind,
        name: str,
        attrs: dict[str, Any],
        *,
        client: str | None,
        min_ms: float,
    ) -> None:
        self.id = span_id
        self.parent = parent
        self.kind = kind
        self.name = name
        self.attrs = attrs
        self.client = client
        self.min_ms = min_ms
        self.started = time.perf_counter()
        self.started_wall = time.time()
        self._next_open_ms = OPEN_AFTER_MS
        self._stopped: float | None = None
        self._ended = False
        self._meter_category: TrafficCategory | None = None
        self._meter_token: int | None = None

    @property
    def ended(self) -> bool:
        return self._ended

    def age_ms(self, now: float | None = None) -> float:
        if self._stopped is not None:
            return (self._stopped - self.started) * 1000
        return ((time.perf_counter() if now is None else now) - self.started) * 1000

    def stop(self) -> None:
        """Stop the span's clock: its duration ends here, however much later it ends.

        Work that reads what the span's work returned, to add it to the span's record,
        stops the clock first, so the reading is not counted as the work's time: a ``gh``
        span reads GitHub's answer after gh exits (``builtin_plugins/github/gh.py``).
        """

        if self._stopped is None:
            self._stopped = time.perf_counter()

    def set(self, **attrs: Any) -> None:
        """Add *attrs* to what the span's end record carries."""

        self.attrs.update(attrs)

    def note_failure(self, state: str, message: str | None = None) -> None:
        """Say the work failed although its code returns normally, as a job that records
        its own failure does: its end is ``failed`` rather than ``ok``, with *state*."""

        self.attrs["failure"] = state
        if message:
            self.attrs["failure_message"] = redact(message)

    def end(self, outcome: Outcome = "ok", **attrs: Any) -> None:
        """Finish the span with *outcome*, writing its end record."""

        sink = _sink
        if self._ended:
            return
        self._ended = True
        if attrs:
            self.attrs.update(attrs)
        if outcome == "ok" and "failure" in self.attrs:
            outcome = "failed"
        if sink is not None and self.id:
            sink.finish(self, outcome)
        else:
            _finish_meter_span(self, outcome)


class _NullSpan(Span):
    """What a span is with no log open: every method does nothing."""

    def __init__(self) -> None:
        super().__init__(0, None, "lifecycle", "", {}, client=None, min_ms=0)
        self._ended = True

    def set(self, **attrs: Any) -> None:
        return None

    def note_failure(self, state: str, message: str | None = None) -> None:
        return None

    def stop(self) -> None:
        return None

    def end(self, outcome: Outcome = "ok", **attrs: Any) -> None:
        return None


NULL_SPAN: Final[Span] = _NullSpan()
_CURRENT: ContextVar[Span | None] = ContextVar("metabrowser_event_span", default=None)


def current() -> Span:
    """The span the calling code runs inside, or :data:`NULL_SPAN`."""

    return _CURRENT.get() or NULL_SPAN


def enabled() -> bool:
    """Whether this process writes an event log."""

    return _sink is not None


def begin(
    kind: Kind,
    name: str,
    *,
    attrs: Mapping[str, Any] | None = None,
    client: str | None = None,
    announce: bool = False,
    min_ms: float = 0.0,
    parent: Span | None = None,
) -> Span:
    """Start a span; the caller ends it with :meth:`Span.end`.

    *announce* writes a ``start`` record now, as a job does. *min_ms* drops the end
    record of a span quicker than it, and its open records still go out. *parent*
    defaults to the current span. *client* defaults to the parent's, so the job a
    page's request starts, and the processes the job runs, carry the request's client
    ID; a job that another request joins keeps the first one's.
    """

    sink = _sink
    if sink is None:
        return NULL_SPAN
    above = parent if parent is not None else _CURRENT.get()
    span = Span(
        next(sink.ids),
        above.id if above is not None and above.id else None,
        kind,
        name,
        dict(attrs) if attrs else {},
        client=client if client is not None or above is None else above.client,
        min_ms=min_ms,
    )
    sink.started(span, announce=announce)
    return span


@contextlib.contextmanager
def within(span: Span) -> Generator[Span]:
    """Make *span* current for the block, so the work started in it names it as parent."""

    if span is NULL_SPAN:
        yield span
        return
    token = _CURRENT.set(span)
    try:
        yield span
    finally:
        _CURRENT.reset(token)


@contextlib.contextmanager
def span(
    kind: Kind,
    name: str,
    *,
    attrs: Mapping[str, Any] | None = None,
    announce: bool = False,
    min_ms: float = 0.0,
) -> Generator[Span]:
    """Time the block as a span, current inside it, and end it by how the block ended.

    A block that ends the span itself, with an outcome it knows better, keeps that one.
    Otherwise a return is ``ok``, a cancellation ``cancelled``, a ``TimeoutError``
    ``timeout``, and any other exception ``failed`` with the exception described.
    """

    if _sink is None:
        meter_span = Span(
            0,
            None,
            kind,
            name,
            dict(attrs) if attrs else {},
            client=None,
            min_ms=min_ms,
        )
        _start_meter_span(meter_span)
        token = _CURRENT.set(meter_span)
        try:
            yield meter_span
        except BaseException as exc:
            outcome, extra = _outcome_of(exc)
            meter_span.end(outcome, **extra)
            raise
        else:
            meter_span.end("ok")
        finally:
            _CURRENT.reset(token)
        return
    started = begin(kind, name, attrs=attrs, announce=announce, min_ms=min_ms)
    token = _CURRENT.set(started)
    try:
        yield started
    except BaseException as exc:
        outcome, extra = _outcome_of(exc)
        started.end(outcome, **extra)
        raise
    else:
        started.end("ok")
    finally:
        _CURRENT.reset(token)


def _outcome_of(exc: BaseException) -> tuple[Outcome, dict[str, Any]]:
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled", {}
    if isinstance(exc, TimeoutError):
        return "timeout", {"error": describe_error(exc)}
    return "failed", {"error": describe_error(exc)}


def job[T](
    work: Awaitable[T], name: str, *, attrs: Mapping[str, Any] | None = None
) -> Coroutine[Any, Any, T]:
    """*work* as a background job: a span that writes its start when the job first runs
    and ends with it.

    Wrap the coroutine handed to ``asyncio.create_task``. The job's parent is the span
    current here, usually the request that started it; work the job starts names the
    job. A task cancelled before its first step runs nothing, so it leaves no span open.
    With no log open, *work* is awaited as it is.
    """

    if _sink is None and asyncio.iscoroutine(work):
        return work
    parent = _CURRENT.get()

    async def run() -> T:
        started = begin("job", name, attrs=attrs, announce=True, parent=parent)
        if started is NULL_SPAN:
            return await work
        token = _CURRENT.set(started)
        try:
            result = await work
        except BaseException as exc:
            outcome, extra = _outcome_of(exc)
            started.end(outcome, **extra)
            raise
        finally:
            _CURRENT.reset(token)
        started.end("ok")
        return result

    return run()


def job_name(work: Callable[..., Any]) -> str:
    """A job's name from the function it runs: ``module.qualified_name``."""

    function = getattr(work, "func", work)
    module = getattr(function, "__module__", "") or ""
    qualified = getattr(function, "__qualname__", None) or type(function).__name__
    # A function defined inside another is named for itself, not the path to it.
    qualified = qualified.rpartition("<locals>.")[2]
    return f"{module.rpartition('.')[2]}.{qualified}" if module else qualified


def mark(kind: Kind, name: str, **attrs: Any) -> None:
    """Write a ``mark`` record: a fact with no duration, such as a server starting."""

    sink = _sink
    if sink is not None:
        sink.write(sink.record("mark", kind, name, attrs=attrs))


def report(
    event: EventType,
    name: str,
    *,
    client: str | None,
    dur_ms: float | None,
    outcome: Outcome | None,
    attrs: Mapping[str, Any],
) -> bool:
    """Write a ``browser`` record of what a page reported; whether a log took it.

    The record has no span: the page timed the work, and its ``client`` ties it to the
    server's records of the page's requests. The caller validates and bounds what the
    page sent (``event_log_reports``).
    """

    sink = _sink
    if sink is None:
        return False
    sink.write(
        sink.record(
            event,
            "browser",
            name,
            client=client,
            outcome=outcome,
            dur_ms=dur_ms,
            attrs=attrs,
        )
    )
    return True


@dataclass(frozen=True, slots=True)
class RecentFailure:
    """A span that failed naming a cause, kept for :func:`recent_failures`: when
    (monotonic), its kind and cause, and the ``host`` and ``address`` it recorded."""

    at: float
    kind: str
    cause: str
    host: str | None
    address: str | None


def _recent(
    causes: Iterable[str] | None,
    kind: str,
    window_s: float,
    host: Callable[[str | None], bool] | None,
) -> list[RecentFailure]:
    sink = _sink
    if sink is None:
        return []
    wanted = None if causes is None else frozenset(causes)
    since = time.monotonic() - window_s
    return [
        f
        for f in sink.failures()
        if f.at >= since
        and f.kind == kind
        and (wanted is None or f.cause in wanted)
        and (host is None or host(f.host))
    ]


def recent_failures(
    *,
    causes: Iterable[str] | None = None,
    kind: str = "subprocess",
    window_s: float = RECENT_WINDOW_S,
    host: Callable[[str | None], bool] | None = None,
) -> int:
    """How many *kind* spans failed with one of *causes* in the last *window_s* seconds,
    counting only those whose recorded host *host* accepts, when it is given.

    The count is this process's, since its log opened; with no log open it is 0. The
    default counts processes, one per failed gh or git call, so a job and the call it
    failed on are not counted twice.
    """

    return len(_recent(causes, kind, window_s, host))


def recent_failed_addresses(
    *,
    causes: Iterable[str] | None = None,
    kind: str = "subprocess",
    window_s: float = RECENT_WINDOW_S,
    host: Callable[[str | None], bool] | None = None,
) -> tuple[str, ...]:
    """The addresses the failures :func:`recent_failures` counts were to, newest first."""

    found = [f.address for f in reversed(_recent(causes, kind, window_s, host)) if f.address]
    return tuple(dict.fromkeys(found))


@dataclass(frozen=True, slots=True)
class OpenSpan:
    """A span this process has not ended yet, as the log route reports it."""

    span: int
    parent: int | None
    kind: str
    name: str
    age_ms: float
    attrs: dict[str, Any]
    client: str | None = None


def open_spans() -> list[OpenSpan]:
    """The spans this process has started and not ended, oldest first."""

    sink = _sink
    return [] if sink is None else sink.open_now()


def current_file() -> Path | None:
    """The file this process writes now, or ``None`` with no log open."""

    sink = _sink
    return None if sink is None else sink.path


class EventLog:
    """One process's writer: the open file, the open spans, and the watcher thread."""

    def __init__(
        self,
        directory: Path,
        home: Path,
        *,
        max_file_bytes: int = MAX_FILE_BYTES,
        max_total_bytes: int = MAX_TOTAL_BYTES,
        watch_interval_s: float = WATCH_INTERVAL_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.directory = directory
        self._home = home
        self._relative = directory.relative_to(home).as_posix()
        self._max_file_bytes = max_file_bytes
        self._max_total_bytes = max_total_bytes
        self._watch_interval_s = watch_interval_s
        self._clock = clock
        self.ids = itertools.count(1)
        self._pid = os.getpid()
        stamp = datetime.fromtimestamp(clock(), UTC).strftime("%Y%m%dT%H%M%SZ")
        self._base = f"{FILE_PREFIX}{stamp}-p{self._pid}"
        self._segment = -1
        self._fd: int | None = None
        self._size = 0
        self.path: Path | None = None
        self._write_lock = threading.Lock()
        self._open_lock = threading.Lock()
        self._open: dict[int, Span] = {}
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ping: Span | None = None
        # The recent failures that named a cause, for recent_failures. Bounded, so a long
        # outage costs a fixed amount of memory.
        self._failures: collections.deque[RecentFailure] = collections.deque(
            maxlen=RECENT_FAILURES_KEPT
        )
        self._closed = False
        self._retry_s = RETRY_FIRST_S
        self._retry_at = 0.0
        self._last_error: str | None = None
        self._roll()

    # ── writing ─────────────────────────────────────────────────

    def record(
        self,
        event: EventType,
        kind: str,
        name: str,
        *,
        span: Span | None = None,
        outcome: Outcome | None = None,
        dur_ms: float | None = None,
        attrs: Mapping[str, Any] | None = None,
        wall: float | None = None,
        client: str | None = None,
    ) -> dict[str, Any]:
        """One record. Its fields, in order:

        ``v`` the schema version; ``ts`` when it was written, UTC to the millisecond;
        ``event`` (``start``, ``end``, ``open``, ``mark``); ``kind``; ``name``; ``span``
        and ``parent`` IDs; ``client``, the browser's ID for the request it sent, or
        for the page, on a ``browser`` record; ``dur_ms``, monotonic, which on an
        ``open`` record is the age so far; ``outcome`` on an end; ``pid``; and
        ``attrs``, the kind's own detail.
        """

        moment = self._clock() if wall is None else wall
        out: dict[str, Any] = {
            "v": SCHEMA_VERSION,
            "ts": datetime.fromtimestamp(moment, UTC).isoformat(timespec="milliseconds")[:-6] + "Z",
            "event": event,
            "kind": kind,
            "name": name,
        }
        if span is not None:
            out["span"] = span.id
            if span.parent is not None:
                out["parent"] = span.parent
            if span.client is not None:
                out["client"] = span.client
        elif client is not None:
            out["client"] = client
        if dur_ms is not None:
            out["dur_ms"] = round(dur_ms, 1)
        if outcome is not None:
            out["outcome"] = outcome
        out["pid"] = self._pid
        if attrs:
            out["attrs"] = dict(attrs)
        return out

    @staticmethod
    def _encode(record: Mapping[str, Any]) -> bytes:
        """*record* as one line. Text Python cannot encode, such as a lone surrogate from
        output decoded with ``surrogateescape``, is written as its escape."""

        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str)
        data = line.encode("utf-8", errors="backslashreplace") + b"\n"
        if len(data) > MAX_LINE_BYTES:
            trimmed = {key: value for key, value in record.items() if key != "attrs"}
            trimmed["name"] = str(trimmed.get("name", ""))[:_FALLBACK_NAME_CHARS]
            if isinstance(trimmed.get("client"), str):
                trimmed["client"] = trimmed["client"][:_FALLBACK_NAME_CHARS]
            trimmed["attrs"] = {"dropped_bytes": len(data)}
            line = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"), default=str)
            data = line.encode("utf-8", errors="backslashreplace") + b"\n"
        return data

    def write(self, record: Mapping[str, Any]) -> None:
        """Append *record*. Never raises: logging must not fail the work it records."""

        try:
            data = self._encode(record)
        except Exception as exc:  # a value json cannot write, such as a cycle
            log.debug("event log dropped a record it could not encode: %s", exc)
            return
        with self._write_lock:
            self._append(data)

    def _descriptor(self) -> int | None:
        """The open segment's descriptor, read afresh: a roll replaces or clears it."""

        return self._fd

    def _append(self, data: bytes) -> None:
        """Append one encoded line; the caller holds the write lock."""

        if self._fd is None and not self._retry_due():
            return
        if self._fd is None or (self._size and self._size + len(data) > self._max_file_bytes):
            self._roll()
        fd = self._descriptor()
        if fd is None:  # the roll could not open the next segment
            self._failed()
            return
        try:
            written = os.write(fd, data)
        except OSError as exc:
            # A full disk or a removed directory pauses the log, never the server.
            log.warning("event log paused: could not write %s: %s", self.path, exc)
            self._failed(describe_error(exc))
            return
        if written != len(data):
            log.warning("event log paused: %s took %d of %d bytes", self.path, written, len(data))
            self._failed(f"short write: {written} of {len(data)} bytes")
            return
        self._size += len(data)
        self._retry_s = RETRY_FIRST_S
        self._retry_at = 0.0
        self._last_error = None

    def _failed(self, error: str | None = None) -> None:
        """Close the segment and try a fresh one after the backoff; the caller holds the
        write lock. Until then :attr:`path` is ``None``, so the route names no file."""

        self._close_file()
        self.path = None
        if error is not None:
            self._last_error = redact(error)
        self._retry_at = time.monotonic() + self._retry_s
        self._retry_s = min(self._retry_s * 2, RETRY_MAX_S)

    def health_state(self) -> tuple[WriterState, str | None, str | None, float | None]:
        """``(writer, segment, last_error, retry_in_s)`` under the write lock.

        Reads only in-memory state; never probes the disk or opens a segment.
        """

        with self._write_lock:
            if self._closed:
                return "not_started", None, None, None
            if self._fd is not None and self.path is not None:
                return "recording", self.path.name, self._last_error, None
            retry_in_s = (
                round(max(0.0, self._retry_at - time.monotonic()), 1)
                if self._retry_at > 0.0
                else None
            )
            return "paused", None, self._last_error, retry_in_s

    def _retry_due(self) -> bool:
        return not self._closed and time.monotonic() >= self._retry_at

    def check_file(self) -> None:
        """Start a fresh segment when this one's name is gone from the directory, as
        when another process's prune or a person deleted it: writing on would land in a
        file no reader can find. The watcher calls this every interval."""

        with self._write_lock:
            fd = self._fd
            if fd is None or self._closed:
                return
            try:
                unlinked = os.fstat(fd).st_nlink == 0
            except OSError:
                unlinked = True
            if unlinked:
                log.info("event log: %s was removed; starting a fresh segment", self.path)
                self._roll()
                if self._fd is None:
                    self._failed()

    def close_from_signal_handler(self) -> None:
        """What :meth:`close` writes, from a handler that stops the process on the spot.

        A signal handler runs between two bytecodes of the main thread, which may hold
        either lock, so each is only tried: when one is held, the records it guards are
        left unwritten rather than deadlocking the stop. Nothing here logs or imports.
        """

        self._closed = True
        if not self._write_lock.acquire(blocking=False):
            return
        try:
            remaining: list[Span] = []
            if self._open_lock.acquire(blocking=False):
                try:
                    remaining = sorted(self._open.values(), key=lambda s: s.started)
                    self._open.clear()
                finally:
                    self._open_lock.release()
            for s in remaining:
                if s.kind == "loop" or s._ended:
                    continue
                s._ended = True
                self._append(
                    self._encode(
                        self.record(
                            "end",
                            s.kind,
                            s.name,
                            span=s,
                            outcome="abandoned",
                            dur_ms=s.age_ms(),
                            attrs=s.attrs,
                        )
                    )
                )
            self._append(self._encode(self.record("mark", "lifecycle", "server.stop")))
            self._close_file()
        finally:
            self._write_lock.release()

    def _roll(self) -> None:
        from metabrowser import home as home_module

        self._close_file()
        self._segment += 1
        name = f"{self._base}-{self._segment:03d}{FILE_SUFFIX}"
        try:
            self._fd = home_module.open_private_file(
                self._home,
                f"{self._relative}/{name}",
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND,
            )
        except (OSError, home_module.PrivateStorageError) as exc:
            log.warning("event log paused: could not create %s: %s", name, exc)
            self._fd = None
            self.path = None
            self._last_error = describe_error(exc)
            return
        self.path = self.directory / name
        self._size = 0
        self._last_error = None
        prune(self.directory, self._max_total_bytes, keep=self.path)

    def _close_file(self) -> None:
        if self._fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._fd)
            self._fd = None

    # ── spans ───────────────────────────────────────────────────

    def started(self, span: Span, *, announce: bool) -> None:
        _start_meter_span(span)
        with self._open_lock:
            self._open[span.id] = span
        if announce:
            self.write(
                self.record(
                    "start",
                    span.kind,
                    span.name,
                    span=span,
                    attrs=span.attrs,
                    wall=span.started_wall,
                )
            )

    def finish(self, span: Span, outcome: Outcome) -> None:
        _finish_meter_span(span, outcome)
        cause = span.attrs.get("cause")
        if outcome != "ok" and isinstance(cause, str):
            host, address = span.attrs.get("host"), span.attrs.get("address")
            self._failures.append(
                RecentFailure(
                    time.monotonic(),
                    span.kind,
                    cause,
                    host if isinstance(host, str) else None,
                    address if isinstance(address, str) else None,
                )
            )
        with self._open_lock:
            self._open.pop(span.id, None)
        duration = span.age_ms()
        if duration < span.min_ms:
            return
        self.write(
            self.record(
                "end",
                span.kind,
                span.name,
                span=span,
                outcome=outcome,
                dur_ms=duration,
                attrs=span.attrs,
            )
        )

    def failures(self) -> list[RecentFailure]:
        """The failures kept for recent_failures, oldest first."""

        return list(self._failures)

    def open_now(self) -> list[OpenSpan]:
        now = time.perf_counter()
        with self._open_lock:
            spans = sorted(self._open.values(), key=lambda s: s.started)
        return [
            OpenSpan(
                s.id, s.parent, s.kind, s.name, round(s.age_ms(now), 1), dict(s.attrs), s.client
            )
            for s in spans
        ]

    def check_open(self, now: float | None = None) -> None:
        """Write an ``open`` record for each span past its next threshold."""

        moment = time.perf_counter() if now is None else now
        with self._open_lock:
            late = [s for s in self._open.values() if s.age_ms(moment) >= s._next_open_ms]
            for s in late:
                while s._next_open_ms <= s.age_ms(moment):
                    s._next_open_ms *= 2
        for s in sorted(late, key=lambda item: item.started):
            self.write(
                self.record("open", s.kind, s.name, span=s, dur_ms=s.age_ms(moment), attrs=s.attrs)
            )

    # ── the watcher ─────────────────────────────────────────────

    def watch(self) -> None:
        """Start the thread that writes open records and pings the event loop."""

        if self._watcher is not None:
            return
        self._watcher = threading.Thread(
            target=self._watch, name="metabrowser-event-log", daemon=True
        )
        self._watcher.start()

    def watch_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Ping *loop* every interval; a turn it takes too long to run is a ``loop`` span."""

        self._loop = loop

    def _watch(self) -> None:
        while not self._stop.wait(self._watch_interval_s):
            try:
                self._ping_loop()
                self.check_file()
                self.check_open()
            except Exception:  # pragma: no cover - the watcher must outlive a bad record
                log.exception("event log watcher failed")

    def _ping_loop(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or self._ping is not None:
            return
        ping = Span(
            next(self.ids),
            None,
            "loop",
            "event_loop.turn",
            {},
            client=None,
            min_ms=OPEN_AFTER_MS,
        )
        self._ping = ping
        with self._open_lock:
            self._open[ping.id] = ping

        def pong() -> None:
            self._ping = None
            ping.end("ok")

        try:
            loop.call_soon_threadsafe(pong)
        except RuntimeError:  # the loop closed between the check and the call
            self._ping = None
            with self._open_lock:
                self._open.pop(ping.id, None)

    def close(self) -> None:
        """End every open span ``abandoned``, write the stop mark, and close the file."""

        self._stop.set()
        watcher = self._watcher
        if watcher is not None and watcher is not threading.current_thread():
            watcher.join(timeout=2 * self._watch_interval_s)
        self._closed = True
        with self._open_lock:
            remaining = sorted(self._open.values(), key=lambda s: s.started)
        for s in remaining:
            if s.kind == "loop" or s._ended:
                with self._open_lock:
                    self._open.pop(s.id, None)
                continue
            # Through this log, not the process's: a log being replaced, or installed
            # for a test, ends its own spans.
            s._ended = True
            self.finish(s, "abandoned")
        self.write(self.record("mark", "lifecycle", "server.stop"))
        with self._write_lock:
            self._close_file()


_sink: EventLog | None = None


def enabled_by_environment(environ: Mapping[str, str] | None = None) -> bool:
    """Whether :data:`ENABLE_ENV` leaves the log on: anything but 0, false, no, or off."""

    variables = os.environ if environ is None else environ
    return variables.get(ENABLE_ENV, "").strip().lower() not in _OFF


def log_directory(environ: Mapping[str, str] | None = None) -> tuple[Path, Path]:
    """``(state home, events directory)``: where the log lives, without creating it.

    The state home is ``METABROWSER_STATE_DIR``, or ``$XDG_STATE_HOME/metabrowser``, or
    ``~/.local/state/metabrowser``: the XDG directory for logs and history, which a
    reboot keeps and a cache clear does not touch.
    """

    from metabrowser.home import state_directory

    home = state_directory(environ)
    return home, home / EVENTS_DIRECTORY


@dataclass(frozen=True, slots=True)
class HealthSnapshot:
    """Immutable snapshot of this process's event-log policy and live writer health.

    Separates process role, effective policy and its source, live writer state, the
    currently open segment (never saved files), and any known interruption held by the
    writer. Reads only in-memory state under ``_write_lock``; never probes disk.
    """

    role: ProcessRole
    policy: Policy
    policy_source: PolicySource
    writer: WriterState
    segment: str | None = None
    reason: str | None = None
    last_error: str | None = None
    retry_in_s: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "policy": self.policy,
            "policy_source": self.policy_source,
            "writer": self.writer,
            "segment": self.segment,
            "reason": self.reason,
            "last_error": self.last_error,
            "retry_in_s": self.retry_in_s,
        }


@dataclass(frozen=True, slots=True)
class _ProcessState:
    role: ProcessRole = "one_shot"
    policy: Policy = "enabled"
    policy_source: PolicySource = "default"
    off_reason: str | None = None
    startup_error: str | None = None


# Atomic immutable snapshot of process role, policy, source, and startup failure.
_state = _ProcessState()
# The folder served and the events directory, both resolved, when the folder holds the
# directory without being inside it: what a request's target is judged against by
# :func:`quiet_request`.
_quiet: tuple[Path, Path] | None = None


def off_reason() -> str | None:
    """Why this server writes no event log, in words a page can say, or ``None``."""

    return _state.off_reason


def health() -> HealthSnapshot:
    """This process's event-log policy and live writer health, without probing disk."""

    state = _state
    sink = _sink
    if sink is not None:
        writer, segment, last_error, retry_in_s = sink.health_state()
        return HealthSnapshot(
            role="served",
            policy="enabled",
            policy_source="default",
            writer=writer,
            segment=segment,
            reason=None,
            last_error=last_error,
            retry_in_s=retry_in_s,
        )
    if state.role == "served":
        return HealthSnapshot(
            role="served",
            policy=state.policy,
            policy_source=state.policy_source,
            writer="unavailable" if state.policy == "startup_failed" else "not_started",
            segment=None,
            reason=state.off_reason,
            last_error=state.startup_error,
            retry_in_s=None,
        )
    if not enabled_by_environment():
        return HealthSnapshot(
            role="one_shot",
            policy="disabled",
            policy_source="environment",
            writer="not_started",
            segment=None,
            reason=f"{ENABLE_ENV} turns it off",
            last_error=None,
            retry_in_s=None,
        )
    return HealthSnapshot(
        role="one_shot",
        policy="enabled",
        policy_source="default",
        writer="not_started",
        segment=None,
        reason=None,
        last_error=None,
        retry_in_s=None,
    )


def quiet_request(path: str, query: str) -> bool:
    """Whether a request should be excluded from request-span logging and ActivityMeter.

    Health polling (``/api/health``) and live log inspection (``/api/event-log/view/*``)
    are always excluded so polling the activity chart or opening the network popover never
    creates self-observation feedback loops.

    A server whose folder holds the events directory (``metab ~``, the folder above the
    state directory) shows the log as it shows any file. Recording each request for a
    segment into that segment would change it, which the page shows, which asks again; so
    a request whose target (the ``path`` it names, or ``/raw/<path>`` or ``/view/<path>``
    for a file) is inside the events directory writes no record, and every other request
    is recorded as usual. Only a server in that position pays for the lookup.
    """

    if any(path == prefix or path.startswith(f"{prefix}/") for prefix in _QUIET_HEALTH_PREFIXES):
        return True
    quiet = _quiet
    if quiet is None:
        return False
    root, events = quiet
    targets = list(urllib.parse.parse_qs(query).get("path", []))
    for prefix in ("/raw/", "/view/"):
        if path.startswith(prefix):
            targets.append(path[len(prefix) :])
    for target in targets:
        try:
            resolved = Path(os.path.realpath(root / target.lstrip("/")))
        except (OSError, ValueError):
            continue
        if resolved == events or resolved.is_relative_to(events):
            return True
    return False


def open_log(
    *,
    served: str,
    version: str,
    served_directory: Path | None = None,
    environ: Mapping[str, str] | None = None,
    **options: Any,
) -> EventLog | None:
    """Open this process's log and start its watcher, or say why not and return None.

    A log that cannot be opened is a warning: the server serves without one, and
    :func:`off_reason` says why. A server whose folder (*served_directory*) is the events
    directory, or inside it, opens none: it would record each request for the files it shows
    into one of them, which changes them, which the page shows, which asks again, and a
    process that records nothing says so, as a warning and in the page's Details. A server
    whose folder holds the directory, such as ``metab ~``, records as usual, except the
    requests for what is inside the directory (:func:`quiet_request`).
    """

    global _sink, _quiet, _state
    from metabrowser import home as home_module

    if _sink is not None:
        return _sink
    _quiet = None
    if not enabled_by_environment(environ):
        _state = _ProcessState(
            role="served",
            policy="disabled",
            policy_source="environment",
            off_reason=f"{ENABLE_ENV} turns it off",
        )
        return None
    try:
        state, directory = log_directory(environ)
        if served_directory is not None:
            root, events = served_directory.resolve(), directory.resolve()
            if root == events or root.is_relative_to(events):
                reason = (
                    "the folder this server shows is the event log's own, and recording "
                    "its requests would change the files on screen"
                )
                _state = _ProcessState(
                    role="served",
                    policy="suppressed",
                    policy_source="served_directory",
                    off_reason=reason,
                )
                log.warning("serving without an event log: %s", reason)
                return None
            if events.is_relative_to(root):
                _quiet = (root, events)
        home_module.ensure_storage_root(state)
        home_module.ensure_private_directory(state, EVENTS_DIRECTORY)
        sink = EventLog(directory, state, **options)
    except (OSError, ValueError, home_module.PrivateStorageError) as exc:
        _quiet = None
        _state = _ProcessState(
            role="served",
            policy="startup_failed",
            policy_source="startup",
            off_reason="it could not be opened",
            startup_error=describe_error(exc),
        )
        log.warning("serving without an event log: %s", exc)
        return None
    if sink.path is None:
        _quiet = None
        _state = _ProcessState(
            role="served",
            policy="startup_failed",
            policy_source="startup",
            off_reason="it could not be opened",
            startup_error=sink._last_error,
        )
        return None
    _sink = sink
    _state = _ProcessState(role="served", policy="enabled", policy_source="default")
    mark("lifecycle", "server.start", served=served, version=version)
    sink.watch()
    return sink


def watch_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Have the open log ping *loop*, so a blocked event loop is on record."""

    sink = _sink
    if sink is not None:
        sink.watch_loop(loop)


def close_log() -> None:
    """Close this process's log, if it has one."""

    global _sink, _quiet, _state
    _quiet = None
    _state = _ProcessState()
    sink = _sink
    _sink = None
    if sink is None:
        return
    sink.close()


def close_from_signal_handler() -> None:
    """End open spans ``abandoned`` and mark the stop, from a stopping signal handler."""

    global _sink
    sink = _sink
    if sink is None:
        return
    _sink = None
    sink.close_from_signal_handler()


@contextlib.contextmanager
def installed(sink: EventLog) -> Generator[EventLog]:
    """Use *sink* as this process's log for the block: for tests and measurements."""

    global _sink
    previous = _sink
    _sink = sink
    try:
        yield sink
    finally:
        _sink = previous


# ── files ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class LogFile:
    """One segment in the directory."""

    name: str
    bytes: int
    modified: float
    pid: int
    started: str
    segment: int


def parse_file_name(name: str) -> tuple[str, int, int] | None:
    """``(UTC start, pid, segment)`` from a segment's name, or None for another file."""

    match = _FILE_NAME.match(name)
    if match is None:
        return None
    return match.group(1), int(match.group(2)), int(match.group(3))


def list_files(directory: Path) -> list[LogFile]:
    """The segments in *directory*, newest first; none when it does not exist."""

    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError:
        return []
    files: list[LogFile] = []
    for entry in entries:
        parsed = parse_file_name(entry.name)
        if parsed is None:
            continue
        try:
            status = entry.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        if not entry.is_file(follow_symlinks=False):
            continue
        started, pid, segment = parsed
        files.append(LogFile(entry.name, status.st_size, status.st_mtime, pid, started, segment))
    files.sort(key=lambda f: (f.modified, f.name), reverse=True)
    return files


def _alive(pid: int) -> bool:
    """Whether a process with *pid* runs now. A process of another user counts; a pid
    reused since is taken as alive, which only keeps one more segment."""

    if pid == os.getpid():
        return True
    if os.name != "posix":  # pragma: no cover - served processes run on macOS and Linux
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OverflowError, ValueError):
        return False
    except OSError:  # PermissionError: it exists and is someone else's
        return True
    return True


def _writing_now(files: list[LogFile]) -> set[str]:
    """The segment each live process writes: the newest of each writer, named by its
    start and pid, whose process still runs."""

    newest: dict[tuple[str, int], LogFile] = {}
    for f in files:
        held = newest.get((f.started, f.pid))
        if held is None or f.segment > held.segment:
            newest[(f.started, f.pid)] = f
    return {f.name for f in newest.values() if _alive(f.pid)}


def prune(directory: Path, max_total_bytes: int, *, keep: Path | None = None) -> list[str]:
    """Delete the oldest segments until the rest fit in *max_total_bytes*; their names.

    The segment each live server writes is kept, however old: an idle server's file has
    the oldest time, and deleting it would leave that server writing to a name no reader
    finds. So the bound holds for closed segments, and each running server adds at most
    one segment, :data:`MAX_FILE_BYTES`, to it.
    """

    files = list_files(directory)
    total = sum(f.bytes for f in files)
    removed: list[str] = []
    live = _writing_now(files)
    for old in reversed(files):
        if total <= max_total_bytes:
            break
        if (keep is not None and old.name == keep.name) or old.name in live:
            continue
        with contextlib.suppress(FileNotFoundError):
            (directory / old.name).unlink()
            removed.append(old.name)
        total -= old.bytes
    return removed


@dataclass(frozen=True, slots=True)
class ParsedLines:
    """Records parsed from a segment alongside counts of foreign-version lines."""

    records: list[dict[str, Any]]
    skipped_other_version: int
    foreign_versions: dict[str, int]


def parse_lines_with_stats(data: bytes) -> ParsedLines:
    """Parse records in *data*, counting lines whose ``v`` differs from :data:`SCHEMA_VERSION`.

    Malformed or torn lines are skipped silently, as a killed process leaves one. A valid
    JSON object with a ``v`` field other than :data:`SCHEMA_VERSION` is counted in
    ``skipped_other_version`` and tallied by version string in ``foreign_versions``.
    """

    records: list[dict[str, Any]] = []
    skipped = 0
    foreign: dict[str, int] = {}
    for raw in data.splitlines():
        if not raw.strip():
            continue
        try:
            decoded = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if not isinstance(decoded, dict):
            continue
        version = decoded.get("v")
        if isinstance(version, int) and not isinstance(version, bool) and version == SCHEMA_VERSION:
            records.append(decoded)
        elif "v" in decoded:
            skipped += 1
            key = (
                str(version)[:32]
                if isinstance(version, (int, float, str, bool)) or version is None
                else type(version).__name__
            )
            foreign[key] = foreign.get(key, 0) + 1
    return ParsedLines(
        records=records,
        skipped_other_version=skipped,
        foreign_versions=dict(sorted(foreign.items())),
    )


def parse_lines(data: bytes) -> Iterable[dict[str, Any]]:
    """The records in *data*, skipping a torn last line and lines of another version.

    A line no JSON reader will take is skipped as a torn one is: text that is not UTF-8,
    an integer of more than Python's 4,300 digits (a ``ValueError``), or arrays nested past
    the recursion limit (a ``RecursionError``), which a file the log did not write can hold.
    """

    return parse_lines_with_stats(data).records


__all__ = [
    "ACTIVITY_BUCKET_S",
    "ACTIVITY_IN_FLIGHT_NAMES_LIMIT",
    "ACTIVITY_RATE_WINDOW_S",
    "ACTIVITY_WINDOW_S",
    "CLIENT_HEADER",
    "ENABLE_ENV",
    "EVENTS_DIRECTORY",
    "EVENT_TYPES",
    "FAILURE_OUTCOMES",
    "KINDS",
    "MAX_FILE_BYTES",
    "MAX_LINE_BYTES",
    "MAX_TEXT_CHARS",
    "RECENT_FAILURES_KEPT",
    "RECENT_WINDOW_S",
    "MAX_TOTAL_BYTES",
    "NULL_SPAN",
    "OPEN_AFTER_MS",
    "OUTCOMES",
    "RETRY_FIRST_S",
    "RETRY_MAX_S",
    "SCHEMA_VERSION",
    "TRAFFIC_CATEGORIES",
    "WATCH_INTERVAL_S",
    "ActivityMeter",
    "EventLog",
    "HealthSnapshot",
    "LogFile",
    "OpenSpan",
    "ParsedLines",
    "Policy",
    "PolicySource",
    "ProcessRole",
    "RecentFailure",
    "Span",
    "TrafficCategory",
    "WriterState",
    "activity_snapshot",
    "activity_snapshot_with_clock",
    "begin",
    "classify_provider",
    "classify_tool",
    "classify_traffic",
    "client_id",
    "close_log",
    "current",
    "current_file",
    "describe_error",
    "enabled",
    "enabled_by_environment",
    "enter_activity",
    "health",
    "is_network_job",
    "is_network_subprocess",
    "leave_activity",
    "off_reason",
    "quiet_request",
    "installed",
    "job",
    "job_name",
    "list_files",
    "log_directory",
    "mark",
    "recent_failed_addresses",
    "recent_failures",
    "report",
    "reset_activity_meter",
    "open_log",
    "open_spans",
    "parse_file_name",
    "parse_lines",
    "parse_lines_with_stats",
    "prune",
    "redact",
    "redact_secrets",
    "span",
    "stderr_tail",
    "watch_loop",
    "within",
]
