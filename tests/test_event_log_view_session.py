"""The event log views' session runs production browser code on what the routes answer.

``tests/dom/event-log-view-session.js`` drives the plugin's views (``event-log-views.js``)
and their state (``event-log-model.js``) through a scripted page: the timeline's first
page and the next, a row opening to the spans it started, a filter rebuilding the
timeline, the three other views, a refusal, and a view replaced or disposed while an
answer was on its way. ``tests/golden/cli-ui-event-log-view.tryscript.md`` pins its
transcript. So that the conversation is the server's and not envelopes a test wrote by
hand, the session plays the answers in the four
``tests/fixtures/event-log-view-*-responses.json`` recordings: what the in-process
application answered for each request the page makes, and for a file it does not have,
over the segment ``cli-api-event-log-views.tryscript.md`` pins. The first test here
records them again and fails when a recording drifts; ``make golden-update`` rewrites the
recordings and then the transcript.

The session asks for a page of 20 roots where the server's own is 200, so that the log has
a second page to read: the first page is the server's answer to ``limit=20``, and the
test below holds each page of it to the server's answer for the same window.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.source import reset_source_session
from tests.golden_harness import check_recording, read_recording, run_session

RECORDINGS = {
    "timeline": "event-log-view-timeline-responses.json",
    "latency": "event-log-view-latency-responses.json",
    "summary": "event-log-view-summary-responses.json",
    "reveal": "event-log-view-reveal-responses.json",
}
TRANSCRIPT = "cli-ui-event-log-view.tryscript.md"
LOG = "events-20261119T220000Z-p7007-000.jsonl"
FIXTURE = Path(__file__).parent / "fixtures" / "event-log-views" / LOG
HOOK = "/api/plugin/event-log"

# Every request the session makes, as the page spells it: a route and its parameters,
# in the recording that holds its answer. The page asks for a first page with no limit;
# the session answers it with the server's page of 20 (``FIRST_PAGE``), so the second,
# which the page asks for with the limit the first answered with, is a page the server has.
# Four recordings, because the answers are long and each stays within the fixtures'
# review budget (``devtools/check_goldens.py``). ``reveal`` holds what Show in timeline asks:
# where a row is (``focus``, a page of one), the roots through a row's place (the page of 23
# that reaches the 43rd after the first 20), and the roots newest first.
REQUESTS: dict[str, list[tuple[str, dict[str, str]]]] = {
    "timeline": [
        ("timeline", {"limit": "20"}),
        ("timeline", {"offset": "20", "limit": "20"}),
        ("timeline", {"offset": "40", "limit": "20"}),
        ("timeline", {"parent": "7007:22"}),
        ("timeline", {"parent": "7007:23"}),
        ("timeline", {"kind": "job"}),
        ("timeline", {"kind": "job", "parent": "7007:22"}),
        ("timeline", {"kind": "job", "outcome": "failed"}),
    ],
    "latency": [("slowest", {}), ("slowest", {"kind": "subprocess"})],
    "reveal": [
        ("timeline", {"focus": "7007:46", "limit": "1"}),
        ("timeline", {"offset": "20", "limit": "23"}),
        ("timeline", {"parent": "7007:44"}),
        ("timeline", {"parent": "7007:45"}),
        ("timeline", {"focus": "7007:25", "limit": "1"}),
        ("timeline", {"order": "newest", "limit": "20"}),
    ],
    "summary": [
        ("kinds", {}),
        ("kinds", {"outcome": "failed"}),
        ("errors", {}),
        ("errors", {"path": "absent.jsonl"}),
    ],
}
FIRST_PAGE = {"limit": "20"}


def _key(route: str, params: dict[str, str]) -> str:
    return f"{route}?{urlencode(sorted({'path': LOG, **params}.items()))}"


def _serve(tmp_path: Path) -> TestClient:
    root = tmp_path / "root"
    root.mkdir()
    shutil.copy(FIXTURE, root / LOG)
    reset_source_session()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    return TestClient(server.app)


def _ask(client: TestClient, route: str, params: dict[str, str]) -> dict[str, Any]:
    response = client.get(f"{HOOK}/{route}", params={"path": LOG, **params})
    return {"status": response.status_code, "body": response.json()}


def _record(tmp_path: Path) -> dict[str, dict[str, Any]]:
    recorded: dict[str, dict[str, Any]] = {}
    with _serve(tmp_path) as client:
        for name, requests in REQUESTS.items():
            recorded[name] = {
                "answers": {
                    _key(route, params): _ask(client, route, params) for route, params in requests
                }
            }
    recorded["timeline"]["first_page"] = _key("timeline", FIRST_PAGE)
    return recorded


@pytest.mark.parametrize("name", list(RECORDINGS))
def test_the_recorded_answers_are_what_the_routes_answer(tmp_path: Path, name: str) -> None:
    check_recording(RECORDINGS[name], _record(tmp_path)[name], transcript=TRANSCRIPT)


def test_the_first_page_of_twenty_is_the_start_of_the_servers_timeline(tmp_path: Path) -> None:
    with _serve(tmp_path) as client:
        whole = _ask(client, "timeline", {})["body"]
        first = _ask(client, "timeline", FIRST_PAGE)["body"]
        second = _ask(client, "timeline", {"offset": "20", "limit": "20"})["body"]
        third = _ask(client, "timeline", {"offset": "40", "limit": "20"})["body"]
    assert first["rows"] == whole["rows"][:20]
    assert second["rows"] == whole["rows"][20:40]
    assert third["rows"] == whole["rows"][40:]
    assert (first["total"], first["has_more"]) == (whole["total"], True)
    assert (second["has_more"], third["has_more"]) == (True, False)


def test_the_session_plays_the_recordings_and_asks_for_nothing_else() -> None:
    # The session fails on a request the recordings do not hold, and on an invariant of
    # the views it checks; what it prints is the golden's.
    transcript = run_session("event-log-view-session.js")
    assert transcript["requests asked of the server"]["unrecorded"] == []


def test_the_first_page_is_named_in_the_timeline_recording() -> None:
    recording = read_recording(RECORDINGS["timeline"])
    assert recording["first_page"] in recording["answers"]


def test_every_recorded_answer_is_ok_but_the_refusal() -> None:
    for name in RECORDINGS:
        for key, answer in read_recording(RECORDINGS[name])["answers"].items():
            if key == _key("errors", {"path": "absent.jsonl"}):
                assert answer["status"] == 404
            else:
                assert answer["status"] == 200, key


def test_open_browser_report_uses_unfinished_running_tone() -> None:
    """Open browser reports share the unfinished running tone and label with unfinished spans."""
    import json
    import subprocess

    from tests.required_tools import require_node

    model_path = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "event_log"
        / "event-log-model.js"
    )
    script = (
        f"import {{ isRowRunning, outcomeTone, outcomeLabel, compactOutcomeLabel }} "
        f"from {json.dumps(model_path.as_uri())};"
        "const openReport = { type: 'report', state: 'report', event: 'open', outcome: null };"
        "const closedReport = { type: 'report', state: 'report', event: 'end', outcome: 'ok' };"
        "const unfinished = { type: 'span', state: 'unfinished', outcome: null };"
        "console.log(JSON.stringify({"
        "  openReport: [isRowRunning(openReport), outcomeTone(openReport), outcomeLabel(openReport), compactOutcomeLabel(openReport)],"
        "  closedReport: [isRowRunning(closedReport), outcomeTone(closedReport), outcomeLabel(closedReport), compactOutcomeLabel(closedReport)],"
        "  unfinished: [isRowRunning(unfinished), outcomeTone(unfinished), outcomeLabel(unfinished), compactOutcomeLabel(unfinished)],"
        "}));"
    )
    result = subprocess.run(
        [require_node(), "--input-type=module", "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "openReport": [True, "unfinished", "still waiting", "running"],
        "closedReport": [False, "ok", "ok", ""],
        "unfinished": [True, "unfinished", "unfinished", "running"],
    }


def test_tool_badges_and_tool_filter_in_event_log_views() -> None:
    """External CLI tool rows render tool-tag badges tinted by traffic and filter via `?tool=`."""
    import json
    import subprocess

    from tests.required_tools import require_node

    views_path = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "event_log"
        / "event-log-views.js"
    )
    dom_path = Path(__file__).resolve().parent / "dom" / "pulls-test-dom.js"
    ref_path = Path(__file__).resolve().parent / "dom" / "sdk-ref-fixture.js"
    script = (
        f"import {{ createRequire }} from 'node:module';"
        f"import {{ pathToFileURL }} from 'node:url';"
        f"const require = createRequire(import.meta.url);"
        f"const {{ FakeElement }} = require({json.dumps(str(dom_path))});"
        f"const {{ refHelpers }} = require({json.dumps(str(ref_path))});"
        "globalThis.document = {"
        "  defaultView: globalThis,"
        "  createElement: (tag) => new FakeElement(tag),"
        "  createTextNode: (text) => String(text),"
        "  body: new FakeElement('body'),"
        "};"
        f"const views = await import({json.dumps(views_path.as_uri())});"
        "const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };"
        "const bound = new Map();"
        "const specs = new Map();"
        "const helpers = refHelpers(document);"
        "const sdk = {"
        "  formatInteger: (v) => String(v),"
        "  latencyClass: helpers.latencyClass,"
        "  createLoadingProgress: helpers.createLoadingProgress,"
        "  icons: { toggle: '<svg></svg>' },"
        "  filterControls: {"
        "    keepFocus: () => () => {},"
        "    groupHtml: (spec) => { specs.set(spec.key, spec); return `<g ${spec.key}>`; },"
        "    bind: (host, handlers) => { bound.set(host, handlers); return () => bound.delete(host); },"
        "  },"
        "  navigation: { open: async () => {} },"
        "};"
        "const rows = ["
        "  { type: 'span', key: '1:1', kind: 'subprocess', traffic: 'tool', tool: 'fdu', name: 'fdu', cli: 'fdu --extract=graph .', summary: 'Graph workspace with fdu', start_ms: 10, dur_ms: 420, elapsed_ms: 420, outcome: 'ok', state: 'ended', client: null, pid: 1, span: 1, parent: null, attrs: { tool: 'fdu' }, children: 0, below: 0, matched: true },"
        "  { type: 'span', key: '1:2', kind: 'subprocess', traffic: 'api', tool: 'gh', name: 'gh api', cli: 'gh api user', summary: 'Fetch viewer', start_ms: 50, dur_ms: 80, elapsed_ms: 80, outcome: 'ok', state: 'ended', client: null, pid: 1, span: 2, parent: null, attrs: { tool: 'gh' }, children: 0, below: 0, matched: true },"
        "];"
        "const requests = [];"
        "const host = new FakeElement('div');"
        "const handle = views.createLiveMinibrowser(host, {"
        "  view: 'timeline',"
        "  compact: false,"
        "  readLiveView: async (route, params) => {"
        "    requests.push({ route, params });"
        "    return {"
        "      log: { records: 2, spans: 2, unfinished: 0, extent_ms: 500, kinds: ['subprocess'], outcomes: ['ok'], tools: ['fdu', 'gh'], edges_ms: [10, 100] },"
        "      rows,"
        "      total: 2, offset: 0, limit: 40, has_more: false, max_limit: 200,"
        "    };"
        "  },"
        "}, sdk);"
        "await settle();"
        "const findAll = (root, pred) => { const out = []; const walk = (n) => { for (const c of n.childNodes ?? []) { if (c instanceof FakeElement) { if (pred(c)) out.push(c); walk(c); } } }; walk(root); return out; };"
        "const badges = findAll(host, (el) => el.classes.has('event-log-kind')).map((el) => ({ text: el.textContent, traffic: el.dataset.traffic, tool: el.dataset.tool, filterable: el.dataset.filterable }));"
        "const fduBadge = findAll(host, (el) => el.classes.has('event-log-kind') && el.dataset.tool === 'fdu')[0];"
        "fduBadge.parentNode.listeners.get('click')({ target: fduBadge, stopPropagation() {} });"
        "await settle();"
        "const clearBtn = findAll(host, (el) => el.classes.has('event-log-tool-clear'))[0];"
        "const clearText = clearBtn?.textContent ?? null;"
        "clearBtn.listeners.get('click')();"
        "await settle();"
        "const bar = findAll(host, (el) => el.classes.has('event-log-live-bar'))[0];"
        "bound.get(bar).onChange('event-log-traffic', 'api', 'many');"
        "await settle();"
        "bound.get(bar).onChange('event-log-traffic', 'git_sync', 'many');"
        "await settle();"
        "const toolChipSpec = specs.get('event-log-tool');"
        "handle.dispose();"
        "console.log(JSON.stringify({ badges, clearText, toolFilterOptions: toolChipSpec?.options?.map((o) => o.value) ?? [], requests }));"
    )
    result = subprocess.run(
        [require_node(), "--input-type=module", "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["badges"] == [
        {"text": "fdu", "traffic": "tool", "tool": "fdu", "filterable": "true"},
        {"text": "gh", "traffic": "api", "tool": "gh", "filterable": "true"},
    ]
    assert payload["clearText"] == "Clear tool: fdu"
    assert payload["toolFilterOptions"] == ["fdu", "gh"]
    assert payload["requests"] == [
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "api,git_sync,tool", "limit": "40"},
        },
        {
            "route": "timeline",
            "params": {
                "order": "newest",
                "traffic": "api,git_sync,tool",
                "tool": "fdu",
                "limit": "40",
            },
        },
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "api,git_sync,tool", "limit": "40"},
        },
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "git_sync,tool", "limit": "40"},
        },
        {"route": "timeline", "params": {"order": "newest", "traffic": "tool", "limit": "40"}},
    ]
