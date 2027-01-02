"""Fail the build when CLI goldens drift from registered routes and declared behavior.

Every data surface the browser consumes should be reachable from ``metab`` and
pinned by a golden transcript. A table nobody checks is worse than no table, so
this reads the route table in the parity registry
(``docs/project/architecture/arch-parity-registry.md``) and compares it to what the
code actually registers. Kind coverage is read from executable console
blocks, so mentioning a kind in surrounding prose cannot satisfy the gate.

Gap rows were permitted while the debt was paid down, and are not any more:
every registered surface is either covered by a transcript or exempt with a
reason. A new route or kind arrives with its golden or the build fails.

User-visible functional aspects are an explicit architecture registry because source
scanning cannot infer product semantics. The checker validates every declared owner,
tier, command, and evidence file; review remains responsible for declaring a new aspect.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from devtools import tryscript_blocks

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_DOC = REPO_ROOT / "docs/project/architecture/arch-parity-registry.md"
BUILTIN_PLUGINS = REPO_ROOT / "src/metabrowser/builtin_plugins"
SOURCE_ROOT = REPO_ROOT / "src/metabrowser"
GOLDEN_DIR = REPO_ROOT / "tests/golden"

_STATUSES = frozenset({"covered", "exempt"})
_FUNCTIONAL_TIERS = frozenset({"data", "interaction", "paint-exempt"})
_INTERACTION_SYMBOL = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
# Modes that issue a route without naming it on the command line, mapped to the
# routes each one can actually issue. The mapping matters: crediting a mode for
# a surface it never touches is the same false evidence as crediting prose.
# `--api` is absent because it always names its route, so a row claiming it must
# show the route in a command. `--walk` and `--diff` are absent for the opposite
# reason: they reach their models through the library and issue no request at
# all, which is the model-versus-wire gap this check exists to close.
_INDIRECT_MODES: dict[str, tuple[str, ...]] = {
    "check": ("/api/tree", "/api/recent", "/api/index/progress"),
}
# Subcommands that answer from a model no route serves, mapped to the module that owns it. A
# data row may name that module as its owner, with `owned-model` as its input, when its
# command runs the subcommand: the model is then reached through `metab` and pinned by a golden
# as a route is, though `api` cannot issue it. AGENTS.md prefers a route, so a subcommand
# enters this table only where a route would be dishonest: `open` reads TARGET in a
# client process that must start no server, and `doctor` checks the setup a server
# needs, which the app runs when no server can start.
_MODEL_MODES: dict[str, str] = {
    "open": "cli/present.py",
    "doctor": "cli/doctor.py",
    "updates": "cli/updates.py",
    # Operator configuration exists before any server; a request must not raise its budget.
    "config": "cli/commands/config_cmd.py",
    # Bundled agent skill management operates on local skill directories before any server.
    "skill": "cli/skill.py",
}


@dataclass(frozen=True, slots=True)
class ParityRow:
    surface: str
    status: str
    cli: str
    evidence: str


@dataclass(frozen=True, slots=True)
class FunctionalParityRow:
    aspect: str
    tier: str
    owner: str
    data_inputs: str
    command: str
    evidence: str


@dataclass(frozen=True, slots=True)
class InteractionSessionContract:
    loaded_owners: frozenset[str]
    functions: tuple[InteractionFunctionCoverage, ...]
    problem: str | None = None


@dataclass(frozen=True, slots=True)
class InteractionFunctionCoverage:
    owner: str
    symbol: str
    start_offset: int
    end_offset: int
    executed: bool


@dataclass(frozen=True, slots=True)
class GoldenCommand:
    command: str
    output: tuple[str, ...]
    status: int


def _console_commands(golden: str) -> list[GoldenCommand]:
    """The commands tryscript runs in a transcript, with their output and exit status.

    Found the way tryscript finds them (``devtools/tryscript_blocks.py``), so a block it
    does not run, such as one whose fence is indented, is not evidence here either.
    """

    try:
        blocks = tryscript_blocks.blocks(golden)
    except tryscript_blocks.ParseError:
        return []  # A malformed transcript runs no commands and supplies no evidence.
    return [
        GoldenCommand(
            command=block.command,
            output=tuple(line.strip() for line in block.output),
            status=block.status,
        )
        for block in blocks
    ]


def _command_parts(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


_ENVIRONMENT_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)


def _metab_parts(command: str) -> list[str]:
    """The words of a ``metab`` command, after any leading environment assignments.

    A transcript sets per-command state such as ``METABROWSER_CACHE_DIR=$PWD/home`` this way,
    because tryscript's frontmatter cannot name the sandbox path. Only assignments are
    skipped, so another program behind them is still not ``metab``.
    """

    parts = _command_parts(command)
    while parts and _ENVIRONMENT_ASSIGNMENT.fullmatch(parts[0]):
        parts = parts[1:]
    return parts if parts and parts[0] == "metab" else []


def _route_token_matches(token: str, surface: str) -> bool:
    if token == surface:
        return True
    return token.startswith(surface) and len(token) > len(surface) and token[len(surface)] in "/?"


_ROOT_VALUE_OPTIONS = frozenset({"--color", "--cache-dir", "--config-dir", "--log-level"})
_SUBCOMMAND_VALUE_OPTIONS = frozenset(
    {
        "-C",
        "--root",
        "--data",
        "--format",
        "--ref",
        "--checkout",
        "--index-timeout",
        "--plugins-dir",
        "--backend",
        "--backend-token-env",
        "--backend-token-file",
        "--instance",
        "--token-env",
        "--token-file",
        "--id",
        "--env",
        "--color",
        "--cache-dir",
        "--config-dir",
        "--log-level",
        "--path",
        "--port",
        "--host",
        "--limit",
        "--max-depth",
        "--max-files",
        "--type",
        "--age",
        "--min-size",
        "--older-than",
        "--source",
        "--store",
        "--detail",
        "--patch",
        "--open-in",
        "--app-bundle-id",
        "--app-version",
        "--app-min-cli",
        "--ssh-options",
        "--zone",
        "--project",
        "--dir",
    }
)


def _cli_mentions_subcommand(cli: str, name: str) -> bool:
    for span in re.findall(r"`([^`]+)`", cli):
        tokens = span.split()
        if not tokens:
            continue
        first = tokens[1] if tokens[0] == "metab" and len(tokens) > 1 else tokens[0]
        if first == name:
            return True
    return False


def _subcommand_and_arg(parts: list[str]) -> tuple[str | None, str | None]:
    """Return ``(subcommand, first_positional_arg)`` for a tokenized ``metab`` command."""

    index = 1
    while index < len(parts):
        token = parts[index]
        if token in _ROOT_VALUE_OPTIONS:
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        subcommand = token
        index += 1
        while index < len(parts):
            arg = parts[index]
            if arg == "--":
                return subcommand, parts[index + 1] if index + 1 < len(parts) else None
            if arg in _SUBCOMMAND_VALUE_OPTIONS:
                index += 2
                continue
            if arg.startswith("-"):
                index += 1
                continue
            return subcommand, arg
        return subcommand, None
    return None, None


def _command_exercises(command: str, surface: str, cli: str) -> bool:
    """Whether one metab command reaches exactly the declared route shape."""

    parts = _metab_parts(command)
    if not parts:
        return False
    subcommand, primary_arg = _subcommand_and_arg(parts)
    if (
        subcommand == "api"
        and _cli_mentions_subcommand(cli, "api")
        and primary_arg is not None
        and _route_token_matches(primary_arg, surface)
    ):
        return True
    if subcommand == "show" and _cli_mentions_subcommand(cli, "show") and primary_arg is not None:
        if surface == "/api/file" and not _route_token_matches(primary_arg, "/commit"):
            return True
        if surface == "/api/plugin/diff/comparison" and _route_token_matches(
            primary_arg, "/commit"
        ):
            return True
        if surface in {
            "/view",
            "/tree",
            "/commit",
            "/pull",
            "/pulls",
            "/issues",
            "/issue",
            "/stack",
        } and _route_token_matches(primary_arg, surface):
            return True
    for mode, surfaces in _INDIRECT_MODES.items():
        if subcommand == mode and _cli_mentions_subcommand(cli, mode) and surface in surfaces:
            return True
    return False


# One command of an in-process transcript, as ``tests/golden_harness.py`` ``block`` writes it.
# ``block`` also refuses a stream that holds this, because nothing here can tell them apart.
IN_PROCESS_COMMAND: Final = re.compile(r"^# (.+)\nexit: (\S+)\n--- stdout ---$", re.MULTILINE)


def _route_evidence_commands(name: str, text: str) -> list[GoldenCommand]:
    """The commands of one golden a parity row names: a tryscript or an in-process ``.txt``.

    Some route invocations are shown honestly only in process, such as a refresh that
    completes with a fake ``gh``. ``devtools/check_goldens.py`` fails a ``.txt`` no test
    compares, so a row cannot cite a stale one, and the harness that writes one refuses
    output shaped like a command, so every header here is a command that ran. Route
    evidence reads a command and its exit status, so the output is not collected here.
    An exit that is not a number is how a transcript writes a process that was killed,
    which is not success.
    """

    if not name.endswith(".txt"):
        return _console_commands(text)
    return [
        GoldenCommand(command=found[1], output=(), status=0 if found[2] == "0" else 1)
        for found in IN_PROCESS_COMMAND.finditer(text)
    ]


def _exercises(
    commands: list[GoldenCommand], surface: str, cli: str, *, successful_only: bool
) -> bool:
    """Whether a transcript attempts, or successfully runs, a route surface."""

    return any(
        (not successful_only or command.status == 0)
        and _command_exercises(command.command, surface, cli)
        for command in commands
    )


def registered_surfaces() -> set[str]:
    """Every ``/api/`` route registered anywhere in the package, plus plugin hooks."""

    surfaces: set[str] = set()
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        # The path may sit on the line after `Route(` when the registration is
        # wrapped, which a pattern anchored to `Route("` misses entirely.
        for route in re.findall(r'Route\(\s*"([^"]+)"', path.read_text(encoding="utf-8")):
            # Browser routes are surfaces too: `/view/<path>`, `/commit/<rev>`, `/pull/<n>`, and
            # `/stack/<n>` are the addresses a reader lands on, and the four-layer model this
            # check enforces starts at the route. Enumerating only `/api/` left them
            # ungoverned even after --show learned to resolve them.
            if route.startswith(
                (
                    "/api/",
                    "/view",
                    "/tree",
                    "/commit",
                    "/pull",
                    "/issue",
                    "/stack",
                    "/raw",
                    "/_debug",
                )
            ):
                # Route patterns carry placeholders; the table documents the shape.
                surfaces.add(route.split("{", 1)[0].rstrip("/"))
    for manifest_path in sorted(BUILTIN_PLUGINS.glob("*/manifest.toml")):
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        name = manifest["plugin"]["name"]
        for hook in manifest.get("data_hook", []):
            surfaces.add(f"/api/plugin/{name}/{hook['route']}")
    return surfaces


def registered_kinds() -> set[str]:
    """Every built-in kind declared or consumed by a manifest view."""

    kinds: set[str] = set()
    for manifest_path in sorted(BUILTIN_PLUGINS.glob("*/manifest.toml")):
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        for rule in manifest.get("kind", []):
            kinds.add(rule["id"])
        # Core fallbacks such as text, binary, folder, and unknown-jsonl are
        # assigned imperatively, then consumed by manifest-declared views.
        # Reading both tables keeps those registered kinds in the same gate.
        for view in manifest.get("view", []):
            kinds.add(view["kind"])
    return kinds


def golden_kinds() -> set[str]:
    """Kind ids emitted by a successful ``metab show`` transcript command."""

    kinds: set[str] = set()
    for path in sorted(GOLDEN_DIR.glob("*.tryscript.md")):
        for command in _console_commands(path.read_text(encoding="utf-8")):
            parts = _metab_parts(command.command)
            subcommand, _arg = _subcommand_and_arg(parts)
            if command.status != 0 or subcommand != "show":
                continue
            for line in command.output:
                match = re.fullmatch(r"kind: ([a-z0-9][a-z0-9-]*)", line)
                if match is not None:
                    kinds.add(match.group(1))
    return kinds


# The registry's two checked tables: the header each starts with and its column count.
_ROUTE_HEADER = "| Surface | Status |"
_FUNCTIONAL_HEADER = "| Aspect | Tier |"
_TABLE_COLUMNS = {_ROUTE_HEADER: 4, _FUNCTIONAL_HEADER: 6}


def parity_rows(doc: str) -> list[ParityRow]:
    """Rows of the parity table, which is the one whose header names Surface."""

    rows: list[ParityRow] = []
    in_table = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.startswith(_ROUTE_HEADER):
            in_table = True
            continue
        if in_table:
            if not stripped.startswith("|"):
                break
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) != 4 or set(cells[0]) <= {"-", " "}:
                continue
            rows.append(
                ParityRow(
                    surface=cells[0].strip("`"),
                    status=cells[1],
                    cli=cells[2],
                    evidence=cells[3],
                )
            )
    return rows


def stray_table_rows(doc: str) -> list[str]:
    """Rows of a checked table found outside it, which the table's parser never reads.

    A table ends at its first line that is not a row, so a blank line inside one, as a
    merge once left in the functional table, silently drops every row after it from the
    check (review A of #527, A19). Each such row is named with its line number.
    """

    problems: list[str] = []
    header: str | None = None
    in_table = False
    for number, line in enumerate(doc.splitlines(), start=1):
        stripped = line.strip()
        started = next((each for each in _TABLE_COLUMNS if stripped.startswith(each)), None)
        if started is not None:
            header, in_table = started, True
            continue
        if not stripped.startswith("|"):
            in_table = False
            continue
        if in_table or header is None:
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) == _TABLE_COLUMNS[header] and not set(cells[0]) <= {"-", " "}:
            problems.append(
                f"line {number}: a row of the table under {header!r} sits outside it, "
                f"so the check never reads it: {cells[0]}"
            )
    return problems


def functional_parity_rows(doc: str) -> list[FunctionalParityRow]:
    """Rows of the checked user-visible functional-aspect table."""

    rows: list[FunctionalParityRow] = []
    in_table = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.startswith(_FUNCTIONAL_HEADER):
            in_table = True
            continue
        if in_table:
            if not stripped.startswith("|"):
                break
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) != 6 or set(cells[0]) <= {"-", " "}:
                continue
            rows.append(
                FunctionalParityRow(
                    aspect=cells[0].strip("`"),
                    tier=cells[1],
                    owner=cells[2],
                    data_inputs=cells[3],
                    command=cells[4].strip("`"),
                    evidence=cells[5],
                )
            )
    return rows


def _canonical_source_owner(owner: str) -> tuple[str | None, str | None]:
    """Resolve one declared owner and require its canonical path under source."""

    source_root = SOURCE_ROOT.resolve()
    candidate = (source_root / owner).resolve()
    try:
        relative = candidate.relative_to(source_root).as_posix()
    except ValueError:
        return None, "escapes the production source root"
    if relative != owner:
        return None, f"must use canonical path {relative!r}"
    if not candidate.is_file():
        return None, "does not exist"
    return relative, None


def _source_owner_reference(owner: str) -> tuple[str, str | None, str | None]:
    """Split ``path#function`` without treating a function name as a path."""

    if "#" not in owner:
        return owner, None, None
    if owner.count("#") != 1:
        return owner, None, "must contain at most one '#function' qualifier"
    path, symbol = owner.split("#", 1)
    if not path:
        return owner, None, "must name a source path before '#function'"
    if _INTERACTION_SYMBOL.fullmatch(symbol) is None:
        return path, None, f"has invalid interaction function {symbol!r}"
    return path, symbol, None


def _coverage_owner(url: str) -> str | None:
    """Map one executed V8 script URL to a canonical production owner."""

    if url.startswith("file:"):
        parsed = urlsplit(url)
        candidate = Path(url2pathname(unquote(parsed.path)))
    elif ":" in url.split("/", 1)[0]:
        return None
    else:
        candidate = Path(url)
        if not candidate.is_absolute():
            candidate = REPO_ROOT / candidate
    resolved = candidate.resolve()
    source_root = SOURCE_ROOT.resolve()
    try:
        owner = resolved.relative_to(source_root).as_posix()
    except ValueError:
        return None
    return owner if resolved.is_file() else None


def _read_coverage_owners(coverage_dir: Path) -> InteractionSessionContract:
    """Read checker-controlled file and function execution from V8 coverage."""

    owners: set[str] = set()
    functions: dict[tuple[str, str, int, int], bool] = {}
    coverage_files = sorted(coverage_dir.glob("coverage-*.json"))
    if not coverage_files:
        return InteractionSessionContract(frozenset(), (), "Node emitted no V8 coverage")
    try:
        for path in coverage_files:
            payload = json.loads(path.read_text(encoding="utf-8"))
            for script in payload.get("result", []):
                owner = _coverage_owner(script.get("url", ""))
                if owner is None:
                    continue
                source = (SOURCE_ROOT / owner).read_text(encoding="utf-8")
                source_length = len(source.encode("utf-16-le")) // 2
                # V8 offsets are UTF-16 code units. Requiring the executed
                # top-level range to span the source file prevents a session
                # from crediting arbitrary VM source merely by assigning it a
                # production filename.
                exact_top_level_execution = any(
                    scope.get("startOffset") == 0
                    and scope.get("endOffset") == source_length
                    and scope.get("count", 0) > 0
                    for function in script.get("functions", [])
                    for scope in function.get("ranges", [])
                )
                if not exact_top_level_execution:
                    continue
                owners.add(owner)
                for function in script.get("functions", []):
                    symbol = function.get("functionName")
                    ranges = function.get("ranges", [])
                    if not isinstance(symbol, str) or not symbol or not ranges:
                        continue
                    primary = ranges[0]
                    start_offset = primary.get("startOffset")
                    end_offset = primary.get("endOffset")
                    count = primary.get("count", 0)
                    if (
                        not isinstance(start_offset, int)
                        or isinstance(start_offset, bool)
                        or not isinstance(end_offset, int)
                        or isinstance(end_offset, bool)
                        or not isinstance(count, int)
                        or isinstance(count, bool)
                        or start_offset < 0
                        or end_offset <= start_offset
                        or end_offset > source_length
                    ):
                        continue
                    key = (owner, symbol, start_offset, end_offset)
                    functions[key] = functions.get(key, False) or count > 0
    except (AttributeError, json.JSONDecodeError, OSError, TypeError) as exc:
        return InteractionSessionContract(frozenset(), (), f"could not read V8 coverage: {exc}")
    function_coverage = tuple(
        InteractionFunctionCoverage(
            owner=owner,
            symbol=symbol,
            start_offset=start_offset,
            end_offset=end_offset,
            executed=executed,
        )
        for (owner, symbol, start_offset, end_offset), executed in sorted(functions.items())
    )
    return InteractionSessionContract(frozenset(owners), function_coverage)


# Breaks a hung session; it is not a speed budget. A session needs well under a second
# of CPU (markdown-functional-session.js: 0.2 s), but on a heavily loaded host it waits
# for that CPU: 11-23 s of wall time at load average ~170, and 30 s failed `make verify`
# while two verifies overlapped with unrelated work. A deadlock never finishes, so a
# generous bound loses nothing.
_SESSION_DEADLOCK_TIMEOUT_S = 300
# Concurrent Node DOM session workers in _check_functional_parity.
_INTERACTION_SESSION_WORKERS: Final = 4


def _interaction_session_path(command_parts: list[str]) -> tuple[Path | None, str | None]:
    """Validate an interaction command shape and resolve its session script path."""

    session_name = command_parts[1] if len(command_parts) == 2 else ""
    session_root = (REPO_ROOT / "tests/dom").resolve()
    session_path = (REPO_ROOT / session_name).resolve() if session_name else None
    session_is_contained = False
    if session_path is not None:
        try:
            session_path.relative_to(session_root)
            session_is_contained = True
        except ValueError:
            pass
    if (
        len(command_parts) != 2
        or command_parts[0] != "node"
        or not session_name.endswith(".js")
        or session_path is None
        or not session_is_contained
        or session_name != session_path.relative_to(REPO_ROOT.resolve()).as_posix()
    ):
        return None, "interaction command must be exactly 'node tests/dom/<session>.js'"
    if not session_path.is_file():
        return None, f"interaction session {session_name!r} does not exist"
    return session_path, None


def _interaction_session_contract(command_parts: list[str]) -> InteractionSessionContract:
    """Execute one exact Node session and derive owners from V8 coverage."""

    with tempfile.TemporaryDirectory(prefix="metabrowser-parity-") as directory:
        coverage_dir = Path(directory)
        environment = os.environ.copy()
        environment["NODE_V8_COVERAGE"] = str(coverage_dir)
        try:
            result = subprocess.run(
                command_parts,
                cwd=REPO_ROOT,
                check=False,
                capture_output=True,
                text=True,
                timeout=_SESSION_DEADLOCK_TIMEOUT_S,
                env=environment,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return InteractionSessionContract(frozenset(), (), f"could not execute session: {exc}")
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
            return InteractionSessionContract(
                frozenset(),
                (),
                f"session exited {result.returncode}: {detail}",
            )
        return _read_coverage_owners(coverage_dir)


def _check_functional_parity(doc: str) -> list[str]:
    """Validate executable evidence for user-visible functional semantics."""

    rows = functional_parity_rows(doc)
    if not rows:
        return ["the functional UI parity table is missing from the parity registry"]

    problems: list[str] = []
    seen: set[str] = set()
    registered = registered_surfaces()
    route_rows = {row.surface: row for row in parity_rows(doc)}
    unique_sessions: dict[str, list[str]] = {}
    for row in rows:
        if row.tier != "interaction" or not row.command or row.command == "—":
            continue
        if row.command in unique_sessions:
            continue
        command_parts = _command_parts(row.command)
        session_path, session_problem = _interaction_session_path(command_parts)
        if session_path is not None and session_problem is None:
            unique_sessions[row.command] = command_parts

    session_contracts: dict[str, InteractionSessionContract] = {}
    if len(unique_sessions) == 1:
        ((command, parts),) = unique_sessions.items()
        session_contracts[command] = _interaction_session_contract(parts)
    elif unique_sessions:
        workers = min(_INTERACTION_SESSION_WORKERS, len(unique_sessions))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                command: pool.submit(_interaction_session_contract, parts)
                for command, parts in unique_sessions.items()
            }
            for command, future in futures.items():
                session_contracts[command] = future.result()
    # The modules of `_MODEL_MODES` that an `owned-model` data row names.
    modelled: set[str] = set()
    for row in rows:
        if row.aspect in seen:
            problems.append(f"functional aspect {row.aspect!r} is listed more than once")
        seen.add(row.aspect)
        if row.tier not in _FUNCTIONAL_TIERS:
            problems.append(
                f"{row.aspect}: tier {row.tier!r} is not one of {sorted(_FUNCTIONAL_TIERS)}"
            )
            continue
        data_inputs = [
            part.strip().strip("`") for part in row.data_inputs.split(",") if part.strip()
        ]
        model_owned = row.tier == "data" and data_inputs == ["owned-model"]
        if row.tier == "data":
            if data_inputs not in (["owned-route"], ["owned-model"]):
                problems.append(
                    f"{row.aspect}: data semantics must declare 'owned-route' or "
                    "'owned-model' as their input"
                )
        elif row.tier == "paint-exempt":
            if data_inputs != ["local-only"]:
                problems.append(
                    f"{row.aspect}: paint behavior must declare the canonical 'local-only' input"
                )
        elif not data_inputs or data_inputs == ["—"]:
            problems.append(f"{row.aspect}: interaction must declare its data inputs")
        elif "local-only" in data_inputs and data_inputs != ["local-only"]:
            problems.append(f"{row.aspect}: 'local-only' cannot launder or accompany route inputs")
        else:
            for data_input in data_inputs:
                transport_exempt = data_input.startswith("transport-exempt:")
                surface = (
                    data_input.removeprefix("transport-exempt:") if transport_exempt else data_input
                )
                if transport_exempt and data_input != "transport-exempt:/api/events":
                    problems.append(
                        f"{row.aspect}: transport exemption is limited to "
                        "'transport-exempt:/api/events'"
                    )
                    continue
                if surface == "local-only":
                    continue
                if not surface.startswith("/"):
                    problems.append(
                        f"{row.aspect}: malformed data input {data_input!r}; use a route, "
                        "'local-only', or 'transport-exempt:/api/events'"
                    )
                    continue
                if surface not in registered:
                    problems.append(f"{row.aspect}: data input route {surface!r} is not registered")
                    continue
                route_row = route_rows.get(surface)
                if route_row is None:
                    problems.append(f"{row.aspect}: data input route {surface!r} has no parity row")
                elif transport_exempt:
                    if route_row.status != "exempt" or "streaming" not in route_row.evidence:
                        problems.append(
                            f"{row.aspect}: transport-exempt input {surface!r} must name a "
                            "streaming route exemption"
                        )
                elif route_row.status != "covered":
                    problems.append(
                        f"{row.aspect}: data input route {surface!r} is not route-parity covered"
                    )
        owners = [part.strip().strip("`") for part in row.owner.split(",") if part.strip()]
        canonical_source_owners: list[tuple[str, str]] = []
        if not owners or row.owner == "—":
            problems.append(f"{row.aspect}: name the production owner")
        elif model_owned:
            if len(owners) != 1 or owners[0] not in _MODEL_MODES.values():
                problems.append(
                    f"{row.aspect}: an owned model must name exactly one module of "
                    f"{sorted(_MODEL_MODES.values())}"
                )
            else:
                modelled.add(owners[0])
                _canonical, problem = _canonical_source_owner(owners[0])
                if problem is not None:
                    problems.append(f"{row.aspect}: model owner {owners[0]!r} {problem}")
        elif row.tier == "data" and (len(owners) != 1 or not owners[0].startswith("/")):
            problems.append(
                f"{row.aspect}: data semantics must name exactly one registered route owner"
            )
        else:
            for owner in owners:
                if owner.startswith("/"):
                    if owner not in registered:
                        problems.append(f"{row.aspect}: route owner {owner!r} is not registered")
                    if row.tier == "interaction":
                        problems.append(
                            f"{row.aspect}: interaction owner {owner!r} must be a "
                            "production source function"
                        )
                else:
                    source_owner, symbol, reference_problem = _source_owner_reference(owner)
                    if reference_problem is not None:
                        problems.append(f"{row.aspect}: source owner {owner!r} {reference_problem}")
                        continue
                    canonical, problem = _canonical_source_owner(source_owner)
                    if problem is not None:
                        problems.append(f"{row.aspect}: source owner {source_owner!r} {problem}")
                    elif row.tier == "interaction" and symbol is None:
                        problems.append(
                            f"{row.aspect}: interaction source owner {source_owner!r} must name "
                            "an executed function as 'path.js#functionName'"
                        )
                    elif canonical is not None and symbol is not None:
                        canonical_source_owners.append((canonical, symbol))
        if row.tier == "paint-exempt":
            if row.command != "—":
                problems.append(f"{row.aspect}: a paint exemption cannot claim a CLI command")
            if not row.evidence or row.evidence == "—":
                problems.append(f"{row.aspect}: a paint exemption needs a specific reason")
            test_paths = [
                value
                for value in re.findall(r"`([^`]+)`", row.evidence)
                if value.startswith("tests/")
            ]
            if not test_paths:
                problems.append(f"{row.aspect}: a paint exemption needs focused test evidence")
            for test_path in test_paths:
                if not (REPO_ROOT / test_path).is_file():
                    problems.append(f"{row.aspect}: paint evidence {test_path!r} does not exist")
            continue
        if not row.command or row.command == "—":
            problems.append(f"{row.aspect}: covered behavior needs a CLI command")
            continue
        # A data command may start with environment assignments, as a transcript's does.
        command_parts = (
            _metab_parts(row.command) if row.tier == "data" else _command_parts(row.command)
        )
        if row.tier == "data" and not command_parts:
            problems.append(f"{row.aspect}: data semantics must run through metab")
        if model_owned:
            modes = [mode for mode, module in _MODEL_MODES.items() if owners == [module]]
            subcommand, _arg = _subcommand_and_arg(command_parts)
            if subcommand == "api":
                problems.append(
                    f"{row.aspect}: a model owned by a subcommand cannot be shown by `api`"
                )
            if not modes or subcommand not in modes:
                problems.append(
                    f"{row.aspect}: data command does not run the subcommand that owns "
                    f"{', '.join(owners)!r}"
                )
        elif row.tier == "data":
            subcommand, api_value = _subcommand_and_arg(command_parts)
            for owner in (value for value in owners if value.startswith("/")):
                if (
                    subcommand != "api"
                    or api_value is None
                    or not _route_token_matches(api_value, owner)
                ):
                    problems.append(
                        f"{row.aspect}: data command does not name route owner {owner!r}"
                    )
        if row.tier == "interaction":
            session_path, session_problem = _interaction_session_path(command_parts)
            if session_problem is not None or session_path is None:
                problems.append(f"{row.aspect}: {session_problem}")
            else:
                contract = session_contracts[row.command]
                if contract.problem:
                    problems.append(
                        f"{row.aspect}: interaction session contract invalid: {contract.problem}"
                    )
                for owner, symbol in canonical_source_owners:
                    if owner not in contract.loaded_owners:
                        problems.append(
                            f"{row.aspect}: interaction session did not execute owner {owner!r}"
                        )
                        continue
                    matches = [
                        function
                        for function in contract.functions
                        if function.owner == owner and function.symbol == symbol
                    ]
                    reference = f"{owner}#{symbol}"
                    if not matches:
                        problems.append(
                            f"{row.aspect}: interaction owner function {reference!r} "
                            "does not appear in V8 coverage"
                        )
                    elif len(matches) > 1:
                        problems.append(
                            f"{row.aspect}: interaction owner function {reference!r} "
                            f"is ambiguous across {len(matches)} source ranges; name a unique "
                            "production function"
                        )
                    elif not matches[0].executed:
                        problems.append(
                            f"{row.aspect}: interaction session did not execute owner function "
                            f"{reference!r}"
                        )
        goldens = [name.strip().strip("`") for name in row.evidence.split(",") if name.strip()]
        if not goldens:
            problems.append(f"{row.aspect}: covered behavior needs golden evidence")
            continue
        for golden in goldens:
            path = GOLDEN_DIR / golden
            if not path.exists():
                problems.append(f"{row.aspect}: golden {golden} does not exist")
                continue
            text = path.read_text(encoding="utf-8")
            commands = (
                _route_evidence_commands(golden, text)
                if row.tier == "data"
                else _console_commands(text)
            )
            if not any(
                command.command == row.command and command.status == 0 for command in commands
            ):
                problems.append(
                    f"{row.aspect}: golden {golden} never runs successful CLI command "
                    f"{row.command!r}"
                )
    # As a registered route needs a row, so does a mode's model: its consumers read it as
    # they read a route's envelope.
    for mode, module in sorted(_MODEL_MODES.items()):
        if module not in modelled:
            problems.append(
                f"{mode} owns the model in {module!r}, and no 'owned-model' data row covers it"
            )
    return problems


def check() -> list[str]:
    problems: list[str] = []
    doc = REGISTRY_DOC.read_text(encoding="utf-8")
    rows = parity_rows(doc)
    if not rows:
        return ["the parity table is missing from the parity registry"]

    problems.extend(stray_table_rows(doc))
    listed: set[str] = set()
    for row in rows:
        if row.surface in listed:
            problems.append(f"route {row.surface!r} is listed more than once")
        listed.add(row.surface)
    registered = registered_surfaces()

    for surface in sorted(registered - listed):
        problems.append(f"{surface} is registered but has no parity row")
    for surface in sorted(listed - registered):
        problems.append(f"{surface} has a parity row but is not registered")

    for kind in sorted(registered_kinds() - golden_kinds()):
        problems.append(f"kind {kind!r} has no golden console output")

    for row in rows:
        if row.status not in _STATUSES:
            problems.append(
                f"{row.surface}: status {row.status!r} is not one of {sorted(_STATUSES)}"
            )
            continue
        if row.status == "covered":
            goldens = [name.strip().strip("`") for name in row.evidence.split(",") if name.strip()]
            successful_evidence = False
            for golden in goldens:
                path = GOLDEN_DIR / golden
                if not path.exists():
                    problems.append(f"{row.surface}: golden {golden} does not exist")
                    continue
                commands = _route_evidence_commands(golden, path.read_text(encoding="utf-8"))
                if not _exercises(commands, row.surface, row.cli, successful_only=False):
                    problems.append(f"{row.surface}: golden {golden} never exercises it")
                if _exercises(commands, row.surface, row.cli, successful_only=True):
                    successful_evidence = True
            if goldens and not successful_evidence:
                problems.append(f"{row.surface}: evidence has no successful exact route invocation")
        elif not row.evidence or row.evidence == "—":
            problems.append(f"{row.surface}: an exempt row must give a reason")

    problems.extend(_check_functional_parity(doc))

    return problems


def main() -> int:
    problems = check()
    if problems:
        print("Parity check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    rows = parity_rows(REGISTRY_DOC.read_text(encoding="utf-8"))
    exempt = sum(1 for row in rows if row.status == "exempt")
    covered = sum(1 for row in rows if row.status == "covered")
    kinds = len(registered_kinds())
    functional_rows = functional_parity_rows(REGISTRY_DOC.read_text(encoding="utf-8"))
    paint_exempt = sum(row.tier == "paint-exempt" for row in functional_rows)
    print(
        f"Parity checks passed: {covered} routes covered, {exempt} exempt; "
        f"{kinds} kinds covered; {len(functional_rows)} functional aspects declared "
        f"({paint_exempt} paint-exempt)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
