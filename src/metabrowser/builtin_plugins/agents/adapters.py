"""The JSONL log adapters for coding-agent logs: Claude Code, Codex, Antigravity, Pi, and Gemini.

Importing this module registers the six adapters with Metabrowser's log-adapter
registry, in detection order. The ``agents`` manifest names it as ``[plugin] register``,
so plugin discovery imports it once; a process that parses agent logs without discovery
(a test, a script) imports it directly. It reaches Metabrowser only through
``metabrowser.plugin_api``; ``tests/test_agents_import_boundary.py`` pins that.

Each adapter is a parser class and a detector. The detectors are disjoint, so their
registration order decides nothing between them.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Self, cast

from prettyfmt import fmt_timedelta

from metabrowser.plugin_api import LogEvent, register_log_adapter


def _parse_json(line: str) -> dict[str, Any] | None:
    """Try to parse a line as a JSON object. Returns None on failure."""
    try:
        obj: Any = json.loads(line)
        if isinstance(obj, dict):
            return cast(dict[str, Any], obj)
    except (json.JSONDecodeError, ValueError):
        pass
    return None


@dataclass
class UsageStats:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    duration_s: float = 0.0
    model: str = ""
    provider: str = ""
    steps: int = 0
    tool_calls: int = 0
    cost_is_estimated: bool = False

    def __iadd__(self, other: UsageStats) -> Self:
        # Aggregate totals only; callers set identity/display fields such as
        # model and provider on the final record when that context is known.
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.cost_usd += other.cost_usd
        self.duration_s += other.duration_s
        self.steps += other.steps
        self.tool_calls += other.tool_calls
        return self


def sum_codex_usage(event: Any) -> UsageStats:
    usage = event.get("usage", {}) if isinstance(event, dict) else {}
    return UsageStats(
        input_tokens=_number_from_mapping(usage, "input_tokens"),
        output_tokens=_number_from_mapping(usage, "output_tokens"),
        cache_read_tokens=(
            _number_from_mapping(usage, "cached_input_tokens")
            or _number_from_mapping(usage, "cache_read_input_tokens")
        ),
        cache_write_tokens=_number_from_mapping(usage, "cache_creation_input_tokens"),
        provider="openai",
    )


def _number_from_mapping(value: Any, key: str) -> int:
    """Return an integer token count from a loosely-shaped usage mapping."""
    if not isinstance(value, dict):
        return 0
    raw = value.get(key, 0)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else 0


_TOOL_PARAM_KEYS = (
    "command",
    "CommandLine",
    "file_path",
    "Path",
    "TargetFile",
    "pattern",
    "prompt",
    "Prompt",
    "Role",
    "focus",
    "path",
    "query",
    "content",
)


def _format_tool_params(inp: dict[str, Any]) -> str:
    """Extract key tool input params for compact display."""
    key_params = [f"{k}={inp[k]!s}" for k in _TOOL_PARAM_KEYS if k in inp]
    return " ".join(key_params[:2]) if key_params else ""


def _tool_call_summary_parts(tool_name: str, inp: dict[str, Any]) -> list[dict[str, Any]]:
    """Build structured summary parts for a tool call event."""
    parts: list[dict[str, Any]] = [{"type": "label", "text": f"[call:{tool_name}]"}]
    count = 0
    for k in _TOOL_PARAM_KEYS:
        if k in inp and count < 2:
            parts.append({"type": "key", "text": f" {k}="})
            parts.append({"type": "value", "text": str(inp[k])})
            count += 1
    return parts


def _tool_result_preview(result_content: str | list[Any] | object) -> str:
    """Extract a text preview from tool result content."""
    if isinstance(result_content, str):
        return result_content.replace("\n", " ").strip()
    if isinstance(result_content, list):
        typed_list: list[Any] = cast(list[Any], result_content)
        texts: list[str] = []
        for item in typed_list:
            if isinstance(item, dict):
                b: dict[str, Any] = cast(dict[str, Any], item)
                text = b.get("text")
                texts.append(text if isinstance(text, str) else str(b))
            else:
                texts.append(str(item))
        return " ".join(texts).replace("\n", " ").strip()
    return str(result_content).replace("\n", " ").strip()


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _format_duration(duration_ms: float | None, duration_s: float | None) -> str:
    if duration_ms is not None:
        return f" duration={fmt_timedelta(duration_ms / 1000)}"
    if duration_s is not None:
        return f" duration={fmt_timedelta(duration_s)}"
    return ""


def _format_cost(cost_usd: float | None) -> str:
    if cost_usd is not None:
        return f" cost=${cost_usd:.2f}"
    return ""


# Conversation records in a Claude Code session transcript
# (``~/.claude/projects/<project>/<session>.jsonl``) share an envelope: ``sessionId``,
# ``uuid``, and ``parentUuid`` (``null`` on a first record) beside the record type.
_CLAUDE_CONVERSATION_TYPES = frozenset({"user", "assistant", "attachment", "system"})

# The transcript's other records: session metadata appended again and again through
# the file, queue operations, model call records, and file history. They carry no
# conversation, so the Log shows each as one compact line and the Raw view keeps the
# record. These are the types observed in Claude Code 2.1.3xx transcripts, listed in
# docs/project/research/research-2026-11-19-agent-home-visibility.md.
_CLAUDE_TRANSCRIPT_RECORD_TYPES = frozenset(
    {
        "agent-name",
        "api-request",
        "api-request-blob",
        "api-request-route",
        "api-request-shape",
        "atis-latch",
        "bridge-session",
        "call-started",
        "cost-state",
        "custom-title",
        "data-flow-records",
        "derived-from",
        "file-history-delta",
        "file-history-snapshot",
        "last-prompt",
        "mode",
        "permission-mode",
        "pr-link",
        "queue-operation",
        "relocated",
        "tools-used",
        "worktree-state",
    }
)


def _is_claude_transcript_record(event: dict[str, Any]) -> bool:
    """Whether a record has a Claude Code session transcript's shape.

    A current transcript opens with queue operations, attachments, and session
    metadata, and its first ``assistant`` record is usually past line 20, so detection
    reads the shape of any record rather than waiting for an ``assistant`` one.
    """
    if not isinstance(event.get("sessionId"), str):
        return False
    etype = event.get("type")
    # A list or mapping ``type`` is unhashable, so membership would raise.
    if not isinstance(etype, str):
        return False
    if etype in _CLAUDE_CONVERSATION_TYPES:
        return "uuid" in event and "parentUuid" in event
    return etype in _CLAUDE_TRANSCRIPT_RECORD_TYPES


def _claude_transcript_record_label(event: dict[str, Any], etype: str) -> str:
    """One compact line for a transcript record that carries no conversation.

    An attachment names its own type and a queue operation its operation. Other records
    name only their type, since some, such as ``api-request-blob``, hold a whole system
    prompt that a one-line summary would repeat.
    """
    if etype == "attachment":
        attachment = event.get("attachment")
        if isinstance(attachment, dict):
            subtype = cast(dict[str, Any], attachment).get("type")
            if isinstance(subtype, str) and subtype:
                return f"[attachment:{subtype}]"
        return "[attachment]"
    if etype == "queue-operation":
        operation = event.get("operation")
        if isinstance(operation, str) and operation:
            return f"[queue:{operation}]"
    if etype == "call-started":
        name = event.get("name")
        if isinstance(name, str) and name:
            return f"[call-started:{name}]"
        return "[call-started]"
    if etype == "api-request-route":
        # Never surface `credential` from api-request-route in the summary line.
        provider = event.get("provider")
        if isinstance(provider, str) and provider:
            return f"[api-request-route:{provider}]"
        return "[api-request-route]"
    return f"[{etype}]"


class ClaudeLogParser:
    """Parser for Claude Code JSONL: the ``--output-format stream-json`` stream and the
    session transcripts Claude Code keeps under ``~/.claude/projects``."""

    adapter_name: str = "claude"

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            return [
                LogEvent(
                    kind="raw",
                    summary=f"[raw] {line.strip()}",
                    adapter=self.adapter_name,
                    raw=line,
                )
            ]

        raw_etype = event.get("type", "unknown")
        etype = raw_etype if isinstance(raw_etype, str) and raw_etype else "unknown"
        raw_ts = event.get("timestamp")
        ts = raw_ts if isinstance(raw_ts, str) else None

        # System events
        if etype == "system":
            subtype = event.get("subtype", "")
            if subtype == "init":
                session_id = str(event.get("session_id") or "?")
                model = event.get("model", "?")
                tools: Any = event.get("tools", [])
                tool_count: int = len(cast(list[Any], tools)) if isinstance(tools, list) else 0
                return [
                    LogEvent(
                        kind="init",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary=f"[init] session={session_id[:8]} model={model} tools={tool_count}",
                        raw=event,
                    )
                ]
            # Skip noisy hook events
            if subtype in ("hook_started", "hook_response"):
                return []
            if _is_claude_transcript_record(event):
                # A transcript's system record repeats the conversation envelope, so
                # the line names its subtype and any message, and Raw keeps the rest.
                content = event.get("content")
                message = f" {content}" if isinstance(content, str) and content else ""
                return [
                    LogEvent(
                        kind="system",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        is_error=subtype == "api_error",
                        summary=f"[system:{subtype}]{message}",
                        raw=event,
                    )
                ]
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[system:{subtype}] {event!s}",
                    raw=event,
                )
            ]

        # Rate limit events — emit structured event. Claude Code only talks to
        # Anthropic directly, so provider is pinned to "anthropic".
        if etype == "rate_limit_event":
            info = event.get("rate_limit_info", {})
            info_dict: dict[str, Any] = cast(dict[str, Any], info) if isinstance(info, dict) else {}
            status = str(info_dict.get("status", "unknown"))
            limit_type = str(info_dict.get("rateLimitType", "unknown"))
            return [
                LogEvent(
                    kind="rate_limit",
                    adapter=self.adapter_name,
                    provider="anthropic",
                    timestamp=ts,
                    is_error=status == "blocked",
                    summary=f"[rate_limit:{status}] type={limit_type}",
                    raw=event,
                )
            ]

        # Assistant messages (contain tool_use and text blocks)
        if etype == "assistant":
            return self._parse_assistant(event, ts)

        # User messages (contain tool_result blocks)
        if etype == "user":
            return self._parse_user(event, ts)

        # Result (session completion)
        if etype == "result":
            return self._parse_result(event, ts)

        if etype == "attachment" or etype in _CLAUDE_TRANSCRIPT_RECORD_TYPES:
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=_claude_transcript_record_label(event, etype),
                    raw=event,
                )
            ]

        return [
            LogEvent(
                kind=etype,
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[{etype}] {event!s}",
                raw=event,
            )
        ]

    def flush(self) -> list[LogEvent]:
        return []

    def _parse_assistant(self, event: dict[str, Any], ts: str | None) -> list[LogEvent]:
        message = event.get("message")
        content: Any = (
            cast(dict[str, Any], message).get("content", []) if isinstance(message, dict) else []
        )
        if not isinstance(content, list):
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[text] {content!s}",
                    raw=event,
                )
            ]

        blocks: list[Any] = cast(list[Any], content)
        events: list[LogEvent] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            b: dict[str, Any] = cast(dict[str, Any], block)
            btype: Any = b.get("type")
            if btype == "tool_use":
                raw_name = b.get("name")
                tool_name: str = raw_name if isinstance(raw_name, str) and raw_name else "?"
                inp: Any = b.get("input", {})
                inp_dict: dict[str, Any] = (
                    cast(dict[str, Any], inp) if isinstance(inp, dict) else {}
                )
                param_str = _format_tool_params(inp_dict) if isinstance(inp, dict) else str(inp)
                parts = (
                    _tool_call_summary_parts(tool_name, inp_dict) if isinstance(inp, dict) else None
                )
                events.append(
                    LogEvent(
                        kind="tool_call",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary=f"[call:{tool_name}] {param_str}",
                        summary_parts=parts,
                        raw=event,
                    )
                )
            elif btype == "text":
                text_val = b.get("text")
                if isinstance(text_val, str) and text_val.strip():
                    events.append(
                        LogEvent(
                            kind="text",
                            adapter=self.adapter_name,
                            timestamp=ts,
                            summary=f"[text] {text_val}",
                            raw=event,
                        )
                    )
            elif btype == "thinking":
                thinking_text = b.get("thinking")
                if isinstance(thinking_text, str) and thinking_text.strip():
                    events.append(
                        LogEvent(
                            kind="thinking",
                            adapter=self.adapter_name,
                            timestamp=ts,
                            summary=f"[thinking] {thinking_text}",
                            raw=event,
                        )
                    )

        if not events:
            # If all blocks were thinking-only, suppress entirely
            content_dicts: list[dict[str, Any]] = [
                cast(dict[str, Any], cb) for cb in blocks if isinstance(cb, dict)
            ]
            if all(cd.get("type") == "thinking" for cd in content_dicts):
                return []
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[assistant] {blocks!s}",
                    raw=event,
                )
            ]
        return events

    def _parse_user(self, event: dict[str, Any], ts: str | None) -> list[LogEvent]:
        message = event.get("message")
        content: Any = (
            cast(dict[str, Any], message).get("content", []) if isinstance(message, dict) else []
        )
        if not isinstance(content, list):
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[user] {content!s}",
                    raw=event,
                )
            ]

        user_blocks: list[Any] = cast(list[Any], content)
        events: list[LogEvent] = []
        for block in user_blocks:
            if not isinstance(block, dict):
                continue
            blk: dict[str, Any] = cast(dict[str, Any], block)
            if blk.get("type") == "tool_result":
                is_error: bool = blk.get("is_error", False)
                result_content: Any = blk.get("content", "")
                if isinstance(result_content, str):
                    size = len(result_content)
                elif isinstance(result_content, list):
                    rc_list: list[Any] = cast(list[Any], result_content)
                    size = sum(len(str(rc)) for rc in rc_list)
                else:
                    size = len(str(result_content))
                preview = _tool_result_preview(cast("str | list[Any] | object", result_content))
                error_str = " ERROR" if is_error else ""
                events.append(
                    LogEvent(
                        kind="tool_result",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary=f"[result]{error_str} {preview}",
                        summary_parts=[
                            {"type": "label", "text": f"[result]{error_str}"},
                            {"type": "value", "text": f" {preview}"},
                            {"type": "omitted", "text": f" ({size} chars)"},
                        ],
                        is_error=is_error,
                        raw=event,
                    )
                )

        if not events:
            # A transcript's prompt arrives as text blocks; show their text rather
            # than the block list's repr.
            texts = [
                cast(dict[str, Any], b).get("text")
                for b in user_blocks
                if isinstance(b, dict) and cast(dict[str, Any], b).get("type") == "text"
            ]
            prompt = " ".join(t for t in texts if isinstance(t, str) and t.strip())
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[user] {prompt}" if prompt else f"[user] {user_blocks!s}",
                    raw=event,
                )
            ]
        return events

    def _parse_result(self, event: dict[str, Any], ts: str | None) -> list[LogEvent]:
        is_error = bool(event.get("is_error", False))
        cost_usd = _finite_number(event.get("cost_usd"))
        if cost_usd is None:
            cost_usd = _finite_number(event.get("total_cost_usd"))
        duration_ms = _finite_number(event.get("duration_ms"))
        duration_s = _finite_number(event.get("duration_s"))
        if duration_s is None:
            duration_s = _finite_number(event.get("session_duration_seconds"))

        cost_str = _format_cost(cost_usd)
        dur_str = _format_duration(duration_ms, duration_s)

        dur_s = None
        if duration_ms is not None:
            dur_s = duration_ms / 1000
        elif duration_s is not None:
            dur_s = float(duration_s)

        if is_error:
            error_msg = event.get("error", "")
            return [
                LogEvent(
                    kind="result",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[FAIL]{cost_str}{dur_str} {error_msg!s}",
                    is_error=True,
                    is_done=True,
                    cost_usd=cost_usd,
                    duration_s=dur_s,
                    raw=event,
                )
            ]
        return [
            LogEvent(
                kind="result",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[DONE]{cost_str}{dur_str}",
                is_done=True,
                cost_usd=cost_usd,
                duration_s=dur_s,
                raw=event,
            )
        ]


# ── Gemini CLI parser ────────────────────────────────────────────


class GeminiLogParser:
    """Parser for Gemini CLI stream-json JSONL output with delta coalescing."""

    adapter_name: str = "gemini"

    def __init__(self) -> None:
        self._delta_buf: list[str] = []
        self._delta_ts: str | None = None

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            # Non-JSON noise — skip common Gemini stderr noise silently
            stripped = line.strip()
            if self._is_noise(stripped):
                return []
            return self._flush_then(
                LogEvent(
                    kind="raw",
                    summary=f"[raw] {stripped}",
                    adapter=self.adapter_name,
                    raw=line,
                )
            )

        raw_etype = event.get("type", "unknown")
        etype = raw_etype if isinstance(raw_etype, str) and raw_etype else "unknown"
        raw_ts = event.get("timestamp")
        ts = raw_ts if isinstance(raw_ts, str) else None

        # Init event
        if etype == "init":
            session_id = str(event.get("session_id") or "?")
            model = event.get("model", "?")
            return self._flush_then(
                LogEvent(
                    kind="init",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[init] session={session_id[:8]} model={model}",
                    raw=event,
                )
            )

        # Message events — may be delta chunks
        if etype == "message":
            return self._parse_message(event, ts)

        # Tool use (top-level in Gemini)
        if etype == "tool_use":
            raw_tool_name = event.get("tool_name")
            tool_name: str = (
                raw_tool_name if isinstance(raw_tool_name, str) and raw_tool_name else "?"
            )
            params: Any = event.get("parameters", {})
            params_dict: dict[str, Any] = (
                cast(dict[str, Any], params) if isinstance(params, dict) else {}
            )
            param_str = (
                _format_tool_params(params_dict) if isinstance(params, dict) else str(params)
            )
            parts = (
                _tool_call_summary_parts(tool_name, params_dict)
                if isinstance(params, dict)
                else None
            )
            return self._flush_then(
                LogEvent(
                    kind="tool_call",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[call:{tool_name}] {param_str}",
                    summary_parts=parts,
                    raw=event,
                )
            )

        # Tool result (top-level in Gemini)
        if etype == "tool_result":
            tool_id = str(event.get("tool_id") or "?")
            status = str(event.get("status") or "?")
            output = event.get("output", "")
            size = len(output) if isinstance(output, str) else len(str(output))
            is_error = status != "success"
            error_str = f" {status.upper()}" if is_error else ""
            preview = _tool_result_preview(output)
            return self._flush_then(
                LogEvent(
                    kind="tool_result",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[result:{tool_id}]{error_str} {preview}",
                    summary_parts=[
                        {"type": "label", "text": f"[result:{tool_id}]{error_str}"},
                        {"type": "value", "text": f" {preview}"},
                        {"type": "omitted", "text": f" ({size} chars)"},
                    ],
                    is_error=is_error,
                    raw=event,
                )
            )

        # Result (session completion)
        if etype == "result":
            return self._flush_then(*self._parse_result(event, ts))

        return self._flush_then(
            LogEvent(
                kind=etype,
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[{etype}] {event!s}",
                raw=event,
            )
        )

    def flush(self) -> list[LogEvent]:
        """Flush any buffered delta chunks."""
        if not self._delta_buf:
            return []
        text = "".join(self._delta_buf)
        self._delta_buf.clear()
        ts = self._delta_ts
        self._delta_ts = None
        if not text.strip():
            return []
        return [
            LogEvent(
                kind="text",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[text] {text}",
                raw={"_coalesced": True, "text": text},
            )
        ]

    def _flush_then(self, *events: LogEvent) -> list[LogEvent]:
        """Flush pending deltas then append the given events."""
        result = self.flush()
        result.extend(events)
        return result

    def _parse_message(self, event: dict[str, Any], ts: str | None) -> list[LogEvent]:
        role = event.get("role", "")
        content = event.get("content", "")
        is_delta = event.get("delta", False)

        # User messages (prompt) — show as-is
        if role == "user":
            return self._flush_then(
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[user] {content!s}",
                    raw=event,
                )
            )

        # Assistant delta chunks — accumulate
        if is_delta and role == "assistant":
            if not self._delta_buf:
                self._delta_ts = ts
            self._delta_buf.append(content if isinstance(content, str) else str(content))
            return []

        # Non-delta assistant message
        return self._flush_then(
            LogEvent(
                kind="text",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[text] {content!s}",
                raw=event,
            )
        )

    def _parse_result(self, event: dict[str, Any], ts: str | None) -> list[LogEvent]:
        status = str(event.get("status") or "")
        is_error = status != "success"
        raw_stats = event.get("stats")
        stats: dict[str, Any] = (
            cast(dict[str, Any], raw_stats) if isinstance(raw_stats, dict) else {}
        )
        duration_ms = _finite_number(stats.get("duration_ms"))
        cost_usd = None

        dur_str = _format_duration(duration_ms, None)
        cost_str = _format_cost(cost_usd)

        dur_s = duration_ms / 1000 if duration_ms is not None else None

        # Token summary
        total_tokens = stats.get("total_tokens")
        tool_calls = stats.get("tool_calls")
        extra = ""
        if isinstance(total_tokens, int) and not isinstance(total_tokens, bool):
            extra += f" tokens={total_tokens:,}"
        if tool_calls is not None:
            extra += f" tools={tool_calls}"

        if is_error:
            error_msg = event.get("error", status)
            return [
                LogEvent(
                    kind="result",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[FAIL]{cost_str}{dur_str}{extra} {error_msg!s}",
                    is_error=True,
                    is_done=True,
                    cost_usd=cost_usd,
                    duration_s=dur_s,
                    raw=event,
                )
            ]
        return [
            LogEvent(
                kind="result",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[DONE]{cost_str}{dur_str}{extra}",
                is_done=True,
                cost_usd=cost_usd,
                duration_s=dur_s,
                raw=event,
            )
        ]

    @staticmethod
    def _is_noise(line: str) -> bool:
        """Return True for Gemini stderr noise that should be suppressed."""
        error_signals = (
            "Attempt ",
            "failed with status",
            "Error:",
            "ApiError:",
            "FATAL",
            "WARN",
            "error:",
            "fatal:",
        )
        return not any(sig in line for sig in error_signals)


def _extract_pi_thinking_events(
    event: dict[str, Any], timestamp: str | None = None
) -> list[LogEvent]:
    """Extract thinking and text blocks from a Pi ``message_final`` or ``message_end``.

    For ``message_final``: content is in ``assistantMessageEvent.partial.content``.
    For ``message_end``: content is in ``message.content``.
    Returns ``LogEvent(kind="thinking")`` for thinking blocks and
    ``LogEvent(kind="text")`` for text blocks.
    """
    # Try message_final structure first, then message_end structure.
    ame = event.get("assistantMessageEvent")
    partial = (
        cast(dict[str, Any], ame).get("partial") if isinstance(ame, dict) else None
    ) or event.get("partial")
    msg = event.get("message")
    raw_content: Any = (
        cast(dict[str, Any], partial).get("content", [])
        if isinstance(partial, dict)
        else (cast(dict[str, Any], msg).get("content", []) if isinstance(msg, dict) else [])
    )
    content: list[Any] = cast(list[Any], raw_content) if isinstance(raw_content, list) else []

    events: list[LogEvent] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        b: dict[str, Any] = cast(dict[str, Any], block)
        btype: Any = b.get("type", "")
        if btype == "thinking":
            thinking_text = b.get("thinking")
            if isinstance(thinking_text, str) and thinking_text.strip():
                events.append(
                    LogEvent(
                        kind="thinking",
                        summary=f"[thinking] {thinking_text}",
                        adapter="pi",
                        timestamp=timestamp,
                        raw=event,
                    )
                )
        elif btype == "text":
            text = b.get("text")
            if isinstance(text, str) and text.strip():
                events.append(
                    LogEvent(
                        kind="text",
                        summary=f"[pi] {text}",
                        adapter="pi",
                        timestamp=timestamp,
                        raw=event,
                    )
                )
    return events


# ── Pi CLI parser ────────────────────────────────────────────────


class PiLogParser:
    """Parser for Pi CLI JSON mode (``--mode json``) JSONL output.

    Pi emits events: ``agent_start``, ``turn_start``, ``message_start``,
    ``message_update``, ``message_end``, ``tool_execution_start``,
    ``tool_execution_update``, ``tool_execution_end``, ``turn_end``,
    ``agent_end``.
    """

    adapter_name: str = "pi"

    @staticmethod
    def _extract_timestamp(event: dict[str, Any]) -> str | None:
        """Extract an ISO timestamp from a Pi event.

        Pi uses ISO strings on ``session`` events and epoch-ms integers
        inside the nested ``message`` object on other events.
        """
        # Top-level ISO string (session events)
        ts = event.get("timestamp")
        if isinstance(ts, str):
            return ts
        # Nested message.timestamp (epoch ms)
        msg = event.get("message")
        if isinstance(msg, dict):
            msg_ts = _finite_number(cast(dict[str, Any], msg).get("timestamp"))
            if msg_ts is not None:
                try:
                    return datetime.fromtimestamp(msg_ts / 1000, tz=UTC).isoformat()
                except (OverflowError, OSError, ValueError):
                    return None
        return None

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            if line.strip():
                return [LogEvent(kind="raw", summary=f"[raw] {line.strip()}", adapter="pi")]
            return []

        raw_etype = event.get("type", "")
        etype = raw_etype if isinstance(raw_etype, str) else ""
        ts = self._extract_timestamp(event)

        if etype == "session":
            session_id = str(event.get("id") or "?")
            return [
                LogEvent(
                    kind="init",
                    summary=f"[init] session={session_id[:8]}",
                    adapter="pi",
                    timestamp=ts,
                    raw=event,
                )
            ]

        if etype == "agent_start":
            model = event.get("model", "unknown")
            return [
                LogEvent(
                    kind="init",
                    summary=f"[init] model={model}",
                    adapter="pi",
                    timestamp=ts,
                    raw=event,
                )
            ]

        if etype == "tool_execution_start":
            raw_tool = event.get("toolName") or event.get("tool") or event.get("name")
            tool: str = raw_tool if isinstance(raw_tool, str) and raw_tool else "?"
            args: Any = event.get("args", {})
            args_dict: dict[str, Any] = cast(dict[str, Any], args) if isinstance(args, dict) else {}
            param_str = _format_tool_params(args_dict) if isinstance(args, dict) else str(args)
            parts = _tool_call_summary_parts(tool, args_dict) if isinstance(args, dict) else None
            return [
                LogEvent(
                    kind="tool_call",
                    summary=f"[call:{tool}] {param_str}",
                    summary_parts=parts,
                    adapter="pi",
                    timestamp=ts,
                    raw=event,
                )
            ]

        if etype == "tool_execution_end":
            tool = event.get("toolName", event.get("tool", event.get("name", "?")))
            is_error = event.get("isError", False)
            result_data: Any = event.get("result", {})
            result_content: str = (
                cast(dict[str, Any], result_data).get("content", "")
                if isinstance(result_data, dict)
                else ""
            )
            preview = _tool_result_preview(result_content)
            size = len(preview)
            error_str = " ERROR" if is_error else ""
            return [
                LogEvent(
                    kind="tool_result",
                    summary=f"[result:{tool}]{error_str} {preview}",
                    summary_parts=[
                        {"type": "label", "text": f"[result:{tool}]{error_str}"},
                        {"type": "value", "text": f" {preview}"},
                        {"type": "omitted", "text": f" ({size} chars)"},
                    ],
                    is_error=is_error,
                    adapter="pi",
                    timestamp=ts,
                    raw=event,
                )
            ]

        if etype == "message_update":
            content = str(event.get("content", ""))
            if content:
                return [
                    LogEvent(
                        kind="text",
                        summary=f"[pi] {content}",
                        adapter="pi",
                        timestamp=ts,
                        raw=event,
                    )
                ]
            return []

        if etype == "message_final":
            return _extract_pi_thinking_events(event, ts)

        if etype == "agent_end":
            return [
                LogEvent(
                    kind="result",
                    summary="[pi] agent finished",
                    adapter="pi",
                    timestamp=ts,
                    is_done=True,
                    raw=event,
                )
            ]

        if etype == "message_end":
            return _extract_pi_thinking_events(event, ts)

        if etype in ("turn_start", "turn_end", "message_start", "tool_execution_update"):
            return []

        return [
            LogEvent(
                kind="system",
                summary=f"[pi] {etype or 'unknown'}: {line.strip()[:80]}",
                adapter="pi",
                raw=event,
            )
        ]

    def flush(self) -> list[LogEvent]:
        return []


# ── Plugin adapter registration ──────────────────────────────────────────


# Domain-specific adapters are registered by plugins.


# ── Codex parser (codex-cli 0.124.0 flat envelope) ──────────────


class CodexLogParser:
    """Parser for codex-cli 0.124.0 JSONL output.

    codex-cli 0.124.0 uses a flat top-level ``type`` envelope with these
    events: ``thread.started``, ``turn.started``,
    ``item.started``/``item.updated``/``item.completed`` (each with an
    ``item.item_type`` of ``agent_message`` / ``reasoning`` /
    ``command_execution`` / ``file_change`` / ``mcp_tool_call`` /
    ``web_search`` / ``todo_list``), ``turn.completed`` (success
    terminal; carries ``usage`` inline), ``turn.failed`` (failure
    terminal), and intermediate ``error`` events (in-process reconnects,
    not terminal).
    """

    adapter_name: str = "codex"

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            return [
                LogEvent(
                    kind="raw",
                    summary=f"[raw] {line.strip()}",
                    adapter=self.adapter_name,
                    raw=line,
                )
            ]

        etype = event.get("type", "unknown")
        ts = event.get("timestamp")

        if etype == "thread.started":
            thread_id = str(event.get("thread_id", "?"))
            return [
                LogEvent(
                    kind="init",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[init] thread={thread_id[:8]}",
                    raw=event,
                )
            ]

        if etype == "turn.started":
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary="[turn.started]",
                    raw=event,
                )
            ]

        if etype in ("item.started", "item.updated", "item.completed"):
            return self._parse_item(event, etype, ts)

        if etype == "turn.completed":
            return self._parse_terminal(event, ts, is_error=False)

        if etype == "turn.failed":
            return self._parse_terminal(event, ts, is_error=True)

        if etype == "error":
            # Intermediate reconnect noise — flag but don't mark terminal.
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    is_error=False,
                    summary=f"[reconnect] {event.get('message', '')}",
                    raw=event,
                )
            ]

        return [
            LogEvent(
                kind=etype if isinstance(etype, str) else "unknown",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[{etype}] {event}",
                raw=event,
            )
        ]

    def flush(self) -> list[LogEvent]:
        return []

    def _parse_item(self, event: dict[str, Any], etype: str, ts: str | None) -> list[LogEvent]:
        item_raw: Any = event.get("item")
        if not isinstance(item_raw, dict):
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[{etype}] {event}",
                    raw=event,
                )
            ]
        item = cast(dict[str, Any], item_raw)
        item_type = str(item.get("item_type", "unknown"))

        # Only surface completed items for the main timeline; started/updated
        # produce a lot of streaming noise that the compactor can drop later.
        if etype != "item.completed":
            return []

        if item_type == "reasoning":
            text = str(item.get("text", ""))
            if not text.strip():
                return []
            return [
                LogEvent(
                    kind="thinking",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[thinking] {text}",
                    raw=event,
                )
            ]

        if item_type == "agent_message":
            text = str(item.get("text", ""))
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[text] {text}",
                    raw=event,
                )
            ]

        if item_type == "command_execution":
            cmd = str(item.get("command", "?"))
            return [
                LogEvent(
                    kind="tool_call",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[call:exec] {cmd}",
                    raw=event,
                )
            ]

        if item_type == "file_change":
            path_value = str(item.get("path", "?"))
            return [
                LogEvent(
                    kind="tool_call",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[call:file_change] {path_value}",
                    raw=event,
                )
            ]

        if item_type == "mcp_tool_call":
            name = str(item.get("tool_name", "?"))
            return [
                LogEvent(
                    kind="tool_call",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[call:mcp:{name}]",
                    raw=event,
                )
            ]

        if item_type == "web_search":
            query = str(item.get("query", "?"))
            return [
                LogEvent(
                    kind="tool_call",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[call:web_search] {query}",
                    raw=event,
                )
            ]

        return [
            LogEvent(
                kind="tool_call",
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[call:{item_type}]",
                raw=event,
            )
        ]

    def _parse_terminal(
        self, event: dict[str, Any], ts: str | None, *, is_error: bool
    ) -> list[LogEvent]:
        stats = sum_codex_usage(event)
        if is_error:
            error_info: Any = event.get("error", {})
            message = (
                str(cast(dict[str, Any], error_info).get("message", ""))
                if isinstance(error_info, dict)
                else str(error_info)
            )
            summary = f"[result] FAIL {message}"
        else:
            usage = event.get("usage", {})
            input_tokens = _number_from_mapping(usage, "input_tokens")
            output_tokens = _number_from_mapping(usage, "output_tokens")
            cache_read_tokens = _number_from_mapping(usage, "cached_input_tokens")
            if not cache_read_tokens:
                cache_read_tokens = _number_from_mapping(usage, "cache_read_input_tokens")
            input_tokens = stats.input_tokens or input_tokens
            output_tokens = stats.output_tokens or output_tokens
            cache_read_tokens = stats.cache_read_tokens or cache_read_tokens
            summary = (
                f"[result] DONE input={input_tokens} "
                f"output={output_tokens} "
                f"cached={cache_read_tokens}"
            )
        return [
            LogEvent(
                kind="result",
                adapter=self.adapter_name,
                timestamp=ts,
                is_error=is_error,
                is_done=True,
                summary=summary,
                raw=event,
            )
        ]


# ── Codex rollout parser (``~/.codex/sessions``) ─────────────────

# Each line of a typed Codex rollout is ``{timestamp, ordinal?, type, payload}``, and
# these are its record types. The typed envelope arrived in Codex about 2025-12; the
# older single-document and untyped rollouts are not read here.
_CODEX_ROLLOUT_RECORD_TYPES = frozenset(
    {
        "compacted",
        "event_msg",
        "inter_agent_communication_metadata",
        "response_item",
        "session_meta",
        "token_usage_record",
        "turn_context",
        "world_state",
    }
)

# ``item_completed`` items that repeat a ``response_item`` the Log already shows: the
# messages, reasoning, tool output, and compactions. The other items (commands, file
# changes, MCP calls, web searches) are the operations a script run by Codex's ``exec``
# tool performed, which no ``response_item`` records, so the Log shows those.
_CODEX_REPEATED_ITEM_TYPES = frozenset(
    {"AgentMessage", "ContextCompaction", "FunctionCallOutput", "Reasoning", "UserMessage"}
)


def _is_codex_rollout_record(event: dict[str, Any]) -> bool:
    """Whether a record has a typed Codex rollout envelope."""
    etype = event.get("type")
    return (
        isinstance(etype, str)
        and etype in _CODEX_ROLLOUT_RECORD_TYPES
        and isinstance(event.get("payload"), dict)
    )


def _codex_text(content: Any) -> str:
    """Join the ``text`` of a rollout content list, or return a string as it is."""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    texts: list[str] = []
    for part in cast(list[Any], content):
        if isinstance(part, dict):
            text = cast(dict[str, Any], part).get("text")
            if isinstance(text, str) and text.strip():
                texts.append(text.strip())
    return " ".join(texts)


def _codex_duration_s(value: Any) -> float | None:
    """Seconds from a rollout ``{secs, nanos}`` duration, or ``None``."""
    if not isinstance(value, dict):
        return None
    duration = cast(dict[str, Any], value)
    secs = duration.get("secs")
    nanos = duration.get("nanos", 0)
    if (
        isinstance(secs, bool)
        or isinstance(nanos, bool)
        or not isinstance(secs, int)
        or not isinstance(nanos, int)
    ):
        return None
    return secs + nanos / 1e9


def _codex_usage_summary(usage: Any) -> str:
    """``[usage] input=… output=… cached=… reasoning=…`` from a rollout usage mapping."""
    return (
        f"[usage] input={_number_from_mapping(usage, 'input_tokens')} "
        f"output={_number_from_mapping(usage, 'output_tokens')} "
        f"cached={_number_from_mapping(usage, 'cached_input_tokens')} "
        f"reasoning={_number_from_mapping(usage, 'reasoning_output_tokens')}"
    )


class CodexRolloutParser:
    """Parser for the rollout files Codex keeps under ``~/.codex/sessions``.

    ``response_item`` records are the conversation: messages, reasoning summaries, tool
    calls, and their output. ``event_msg`` records add turn boundaries, metering, and
    each ``item_completed`` operation that ``_CODEX_REPEATED_ITEM_TYPES`` does not list.

    Metering is shown once per model response. A ``token_usage_record`` is followed by a
    ``token_count`` whose last usage repeats it, so once a file has written a usage
    record the ``token_count`` lines are skipped; rollouts older than usage records show
    their ``token_count`` usage instead.
    """

    adapter_name: str = "codex-rollout"

    def __init__(self) -> None:
        self._saw_usage_record = False

    def _event(
        self, kind: str, summary: str, ts: str | None, raw: dict[str, Any], **fields: Any
    ) -> LogEvent:
        return LogEvent(
            kind=kind,
            adapter=self.adapter_name,
            provider="openai",
            timestamp=ts,
            summary=summary,
            raw=raw,
            **fields,
        )

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            return [
                LogEvent(
                    kind="raw",
                    summary=f"[raw] {line.strip()}",
                    adapter=self.adapter_name,
                    raw=line,
                )
            ]
        etype = str(event.get("type", "unknown"))
        ts_value = event.get("timestamp")
        ts = ts_value if isinstance(ts_value, str) else None
        payload_value = event.get("payload")
        payload = cast(dict[str, Any], payload_value) if isinstance(payload_value, dict) else {}

        if etype == "session_meta":
            fields = [
                f"{label}={value}"
                for label, value in (
                    ("thread", str(payload.get("id", ""))[:8]),
                    ("cli", payload.get("cli_version")),
                    ("originator", payload.get("originator")),
                )
                if isinstance(value, str) and value
            ]
            return [self._event("init", " ".join(["[init]", *fields]), ts, event)]
        if etype == "turn_context":
            fields = [
                f"{key}={payload[key]}"
                for key in ("model", "effort")
                if isinstance(payload.get(key), str)
            ]
            return [self._event("system", " ".join(["[turn_context]", *fields]), ts, event)]
        if etype == "token_usage_record":
            self._saw_usage_record = True
            return [self._event("usage", _codex_usage_summary(payload.get("usage")), ts, event)]
        if etype == "response_item":
            return self._parse_response_item(payload, ts, event)
        if etype == "event_msg":
            return self._parse_event_msg(payload, ts, event)
        return [self._event("system", f"[{etype}]", ts, event)]

    def flush(self) -> list[LogEvent]:
        return []

    def _parse_response_item(
        self, payload: dict[str, Any], ts: str | None, event: dict[str, Any]
    ) -> list[LogEvent]:
        ptype = str(payload.get("type", "unknown"))
        if ptype == "message":
            role = str(payload.get("role", "?"))
            text = _codex_text(payload.get("content"))
            if role == "assistant":
                return [self._event("text", f"[text] {text}", ts, event)] if text else []
            if role == "user":
                return [self._event("text", f"[user] {text}", ts, event)]
            # Developer and system messages are injected instructions, not conversation.
            return [self._event("system", f"[{role}]", ts, event)]
        if ptype == "reasoning":
            # Reasoning is encrypted; only its summaries, when written, are readable.
            text = _codex_text(payload.get("summary"))
            return [self._event("thinking", f"[thinking] {text}", ts, event)] if text else []
        if ptype in ("function_call", "custom_tool_call"):
            name = str(payload.get("name", "?"))
            raw_input = payload.get("arguments" if ptype == "function_call" else "input")
            arguments: Any = raw_input
            if ptype == "function_call" and isinstance(raw_input, str):
                try:
                    arguments = json.loads(raw_input)
                except ValueError:
                    arguments = raw_input
            if isinstance(arguments, dict):
                inp = cast(dict[str, Any], arguments)
                return [
                    self._event(
                        "tool_call",
                        f"[call:{name}] {_format_tool_params(inp)}",
                        ts,
                        event,
                        summary_parts=_tool_call_summary_parts(name, inp),
                    )
                ]
            preview = str(arguments or "").replace("\n", " ").strip()
            return [self._event("tool_call", f"[call:{name}] {preview}", ts, event)]
        if ptype in ("function_call_output", "custom_tool_call_output"):
            output: Any = payload.get("output", "")
            preview = _tool_result_preview(cast("str | list[Any] | object", output))
            size = len(output) if isinstance(output, str) else len(preview)
            return [
                self._event(
                    "tool_result",
                    f"[result] {preview}",
                    ts,
                    event,
                    summary_parts=[
                        {"type": "label", "text": "[result]"},
                        {"type": "value", "text": f" {preview}"},
                        {"type": "omitted", "text": f" ({size} chars)"},
                    ],
                )
            ]
        if ptype == "agent_message":
            text = _codex_text(payload.get("content"))
            return [self._event("text", f"[agent_message] {text}", ts, event)]
        return [self._event("system", f"[{ptype}]", ts, event)]

    def _parse_event_msg(
        self, payload: dict[str, Any], ts: str | None, event: dict[str, Any]
    ) -> list[LogEvent]:
        ptype = str(payload.get("type", "unknown"))
        if ptype == "token_count":
            info = payload.get("info")
            if self._saw_usage_record or not isinstance(info, dict):
                return []
            usage = cast(dict[str, Any], info).get("last_token_usage")
            return [self._event("usage", _codex_usage_summary(usage), ts, event)]
        if ptype == "task_started":
            return [self._event("system", "[turn.started]", ts, event)]
        if ptype in ("task_complete", "turn_aborted"):
            duration_ms = payload.get("duration_ms")
            duration_s = (
                duration_ms / 1000
                if isinstance(duration_ms, int) and not isinstance(duration_ms, bool)
                else None
            )
            first_token_ms = payload.get("time_to_first_token_ms")
            if ptype == "task_complete":
                summary = "[result] DONE" + _format_duration(None, duration_s)
                if isinstance(first_token_ms, int) and not isinstance(first_token_ms, bool):
                    summary += f" first_token={fmt_timedelta(first_token_ms / 1000)}"
            else:
                summary = f"[result] ABORTED {payload.get('reason', '')}".rstrip()
            # A person interrupting a turn is a choice, not a failure.
            failed = ptype == "turn_aborted" and payload.get("reason") != "interrupted"
            return [
                self._event(
                    "result",
                    summary,
                    ts,
                    event,
                    is_error=failed,
                    is_done=True,
                    duration_s=duration_s,
                )
            ]
        if ptype == "item_completed":
            item = payload.get("item")
            if isinstance(item, dict):
                return self._parse_item(cast(dict[str, Any], item), ts, event)
            return []
        if ptype == "thread_settings_applied":
            settings_value = payload.get("thread_settings")
            settings = (
                cast(dict[str, Any], settings_value) if isinstance(settings_value, dict) else {}
            )
            fields = [
                f"{label}={settings[key]}"
                for key, label in (("model", "model"), ("reasoning_effort", "effort"))
                if isinstance(settings.get(key), str)
            ]
            return [self._event("system", " ".join(["[thread_settings]", *fields]), ts, event)]
        return [self._event("system", f"[{ptype}]", ts, event)]

    def _parse_item(
        self, item: dict[str, Any], ts: str | None, event: dict[str, Any]
    ) -> list[LogEvent]:
        itype = str(item.get("type", "unknown"))
        if itype in _CODEX_REPEATED_ITEM_TYPES:
            return []
        duration_s = _codex_duration_s(item.get("duration"))
        if itype == "CommandExecution":
            command: Any = item.get("command", "?")
            if isinstance(command, list):
                argv = [str(part) for part in cast(list[Any], command)]
                # Codex runs each command as ``<shell> -lc <script>``; show the script.
                if len(argv) == 3 and argv[1] in ("-c", "-lc"):
                    argv = argv[2:]
                command = " ".join(argv)
            exit_code = item.get("exit_code")
            summary = f"[call:command] {command}"
            if isinstance(exit_code, int):
                summary += f" exit={exit_code}"
            return [
                self._event(
                    "tool_call",
                    summary,
                    ts,
                    event,
                    is_error=isinstance(exit_code, int) and exit_code != 0,
                    duration_s=duration_s,
                )
            ]
        if itype == "FileChange":
            changes = item.get("changes")
            paths = list(cast(dict[str, Any], changes)) if isinstance(changes, dict) else []
            summary = "[call:file_change]"
            if paths:
                more = f" (+{len(paths) - 1} more)" if len(paths) > 1 else ""
                summary += f" {paths[0]}{more}"
            return [self._event("tool_call", summary, ts, event)]
        if itype == "McpToolCall":
            name = f"mcp:{item.get('server', '?')}.{item.get('tool', '?')}"
            result = item.get("result")
            failed = (
                isinstance(result, dict) and cast(dict[str, Any], result).get("isError") is True
            )
            return [
                self._event(
                    "tool_call", f"[call:{name}]", ts, event, is_error=failed, duration_s=duration_s
                )
            ]
        if itype == "WebSearch":
            return [
                self._event("tool_call", f"[call:web_search] {item.get('query', '')}", ts, event)
            ]
        if itype == "Extension":
            return [
                self._event("tool_call", f"[call:extension:{item.get('kind', '?')}]", ts, event)
            ]
        if itype == "SubAgentActivity":
            return [self._event("system", f"[subagent:{item.get('kind', '?')}]", ts, event)]
        return [self._event("system", f"[item:{itype}]", ts, event)]


# ── Antigravity transcript parser ────────────────────────────────

_ANTIGRAVITY_RECORD_TYPES = frozenset(
    {
        "USER_INPUT",
        "PLANNER_RESPONSE",
        "GENERIC",
        "SYSTEM_MESSAGE",
        "CHECKPOINT",
        "ERROR_MESSAGE",
    }
)


_ANTIGRAVITY_PREVIEW_CHARS = 300


def _antigravity_preview(value: Any, limit: int = _ANTIGRAVITY_PREVIEW_CHARS) -> str:
    """Compact single-line preview for Antigravity Log view rows."""
    text = _tool_result_preview(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


class AntigravityLogParser:
    """Parser for Antigravity JSONL transcripts (``transcript.jsonl`` / ``transcript_full.jsonl``)."""

    adapter_name: str = "antigravity"

    def parse_line(self, line: str) -> list[LogEvent]:
        event = _parse_json(line)
        if event is None:
            return [
                LogEvent(
                    kind="raw",
                    summary=f"[raw] {line.strip()[:_ANTIGRAVITY_PREVIEW_CHARS]}",
                    adapter=self.adapter_name,
                    raw=line,
                )
            ]

        raw_etype = event.get("type", "unknown")
        etype = raw_etype if isinstance(raw_etype, str) and raw_etype else "unknown"
        raw_ts = event.get("created_at")
        ts = raw_ts if isinstance(raw_ts, str) else None
        raw_status = event.get("status")
        status = raw_status if isinstance(raw_status, str) else ""
        step_index = event.get("step_index")

        if etype == "USER_INPUT":
            content = event.get("content")
            preview = _antigravity_preview(content) if isinstance(content, str) else ""
            return [
                LogEvent(
                    kind="text",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[user] {preview}".rstrip(),
                    raw=event,
                )
            ]

        if etype == "PLANNER_RESPONSE":
            events: list[LogEvent] = []
            base_raw: dict[str, Any] = {
                "step_index": step_index,
                "type": etype,
                **({"created_at": ts} if ts is not None else {}),
            }
            thinking = event.get("thinking")
            if isinstance(thinking, str) and thinking.strip():
                events.append(
                    LogEvent(
                        kind="thinking",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary=f"[thinking] {_antigravity_preview(thinking)}",
                        raw={**base_raw, "thinking": thinking},
                    )
                )
            content = event.get("content")
            if isinstance(content, str) and content.strip():
                events.append(
                    LogEvent(
                        kind="text",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary=f"[text] {_antigravity_preview(content)}",
                        raw={**base_raw, "content": content},
                    )
                )
            raw_calls = event.get("tool_calls")
            if isinstance(raw_calls, list):
                for raw_tc in cast(list[Any], raw_calls):
                    if not isinstance(raw_tc, dict):
                        continue
                    tc = cast(dict[str, Any], raw_tc)
                    raw_name = tc.get("name")
                    tool_name = raw_name if isinstance(raw_name, str) and raw_name else "?"
                    raw_args = tc.get("args")
                    args_dict = cast(dict[str, Any], raw_args) if isinstance(raw_args, dict) else {}
                    param_str = _antigravity_preview(_format_tool_params(args_dict))
                    parts = _tool_call_summary_parts(tool_name, args_dict)
                    for part in parts:
                        if part.get("type") == "value" and isinstance(part.get("text"), str):
                            part["text"] = _antigravity_preview(part["text"])
                    events.append(
                        LogEvent(
                            kind="tool_call",
                            adapter=self.adapter_name,
                            timestamp=ts,
                            summary=f"[call:{tool_name}] {param_str}".rstrip(),
                            summary_parts=parts,
                            raw={**base_raw, "tool_call": tc},
                        )
                    )
            inp = _number_from_mapping(event, "input_tokens")
            out = _number_from_mapping(event, "output_tokens")
            cache_read = _number_from_mapping(event, "cache_read_tokens")
            if inp or out or cache_read:
                model = event.get("model")
                model_prefix = f"model={model} " if isinstance(model, str) and model else ""
                events.append(
                    LogEvent(
                        kind="usage",
                        adapter=self.adapter_name,
                        provider="google",
                        timestamp=ts,
                        summary=f"[usage] {model_prefix}in={inp} out={out} cache={cache_read}",
                        raw={
                            **base_raw,
                            **({"model": model} if isinstance(model, str) and model else {}),
                            "input_tokens": inp,
                            "output_tokens": out,
                            "cache_read_tokens": cache_read,
                        },
                    )
                )
            if not events:
                events.append(
                    LogEvent(
                        kind="text",
                        adapter=self.adapter_name,
                        timestamp=ts,
                        summary="[planner]",
                        raw=event,
                    )
                )
            return events

        if etype == "GENERIC":
            err = event.get("error")
            content = event.get("content")
            exit_code = event.get("exit_code")
            is_error = status == "ERROR" or (isinstance(err, str) and bool(err))
            preview = _antigravity_preview(err if isinstance(err, str) and err else (content or ""))
            suffix = (
                f" exit={exit_code}"
                if isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code != 0
                else ""
            )
            error_str = " ERROR" if is_error else ""
            size = len(content) if isinstance(content, str) else len(preview)
            return [
                LogEvent(
                    kind="tool_result",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[result]{error_str}{suffix} {preview}".rstrip(),
                    summary_parts=[
                        {"type": "label", "text": f"[result]{error_str}{suffix}"},
                        {"type": "value", "text": f" {preview}"},
                        {"type": "omitted", "text": f" ({size} chars)"},
                    ],
                    is_error=is_error,
                    raw=event,
                )
            ]

        if etype == "ERROR_MESSAGE":
            err = event.get("error") or event.get("content") or ""
            return [
                LogEvent(
                    kind="result",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"[ERROR] {_antigravity_preview(err)}".rstrip(),
                    is_error=True,
                    raw=event,
                )
            ]

        if etype in ("SYSTEM_MESSAGE", "CHECKPOINT"):
            content = event.get("content")
            preview = _antigravity_preview(content) if isinstance(content, str) else ""
            label = f"[{etype.lower()}]"
            return [
                LogEvent(
                    kind="system",
                    adapter=self.adapter_name,
                    timestamp=ts,
                    summary=f"{label} {preview}".rstrip(),
                    raw=event,
                )
            ]

        return [
            LogEvent(
                kind=etype,
                adapter=self.adapter_name,
                timestamp=ts,
                summary=f"[{etype}]",
                raw=event,
            )
        ]

    def flush(self) -> list[LogEvent]:
        return []


def _is_antigravity_event(event: dict[str, Any]) -> bool:
    """An Antigravity step record (``transcript.jsonl`` / ``transcript_full.jsonl``)."""
    step_index = event.get("step_index")
    if isinstance(step_index, bool) or not isinstance(step_index, int):
        return False
    etype = event.get("type")
    if not isinstance(etype, str) or etype not in _ANTIGRAVITY_RECORD_TYPES:
        return False
    return isinstance(event.get("source"), str)


# ── Auto-detection ───────────────────────────────────────────────


def _is_codex_exec_event(event: dict[str, Any]) -> bool:
    """A ``codex exec --json`` stream event (codex-cli 0.124.0 flat envelope)."""
    etype = event.get("type", "")
    if etype == "thread.started" and "thread_id" in event:
        return True
    if etype in ("turn.started", "turn.completed", "turn.failed"):
        return True
    return etype in ("item.started", "item.updated", "item.completed") and isinstance(
        event.get("item"), dict
    )


def _is_claude_stream_event(event: dict[str, Any]) -> bool:
    """A Claude Code session transcript record or ``stream-json`` event."""
    if _is_claude_transcript_record(event):
        return True
    etype = event.get("type", "")
    if etype == "system" and event.get("subtype") in ("init", "hook_started", "hook_response"):
        return True
    message = event.get("message")
    return (
        etype == "assistant"
        and isinstance(message, dict)
        and isinstance(cast(dict[str, Any], message).get("content"), list)
    )


def _is_pi_event(event: dict[str, Any]) -> bool:
    etype = event.get("type", "")
    if etype == "session" and "version" in event and "cwd" in event:
        return True
    return etype in (
        "agent_start",
        "tool_execution_start",
        "tool_execution_end",
        "tool_execution_update",
    )


def _is_gemini_event(event: dict[str, Any]) -> bool:
    etype = event.get("type", "")
    if etype == "init" and "session_id" in event and "model" in event:
        return True
    if etype == "message" and "role" in event:
        return True
    return etype == "tool_use" and "tool_name" in event


def _is_gemini_banner(line: str) -> bool:
    """Gemini CLI writes a plain-text banner before its first JSON event."""
    return line.strip().startswith(("YOLO mode", "Both GOOGLE_API_KEY"))


# Registered in detection order. Their detectors are disjoint.
register_log_adapter("claude", detector=_is_claude_stream_event, parser_factory=ClaudeLogParser)
register_log_adapter(
    "codex-rollout", detector=_is_codex_rollout_record, parser_factory=CodexRolloutParser
)
register_log_adapter("codex", detector=_is_codex_exec_event, parser_factory=CodexLogParser)
register_log_adapter(
    "antigravity", detector=_is_antigravity_event, parser_factory=AntigravityLogParser
)
register_log_adapter("pi", detector=_is_pi_event, parser_factory=PiLogParser)
register_log_adapter(
    "gemini",
    detector=_is_gemini_event,
    parser_factory=GeminiLogParser,
    line_detector=_is_gemini_banner,
)
