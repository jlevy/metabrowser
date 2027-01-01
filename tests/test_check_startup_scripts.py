"""The startup-script budget check: what it counts, and that it bites.

``devtools/check_startup_scripts.py`` computes on every ``make lint-check`` the number
the performance loop's gate reads from a browser. These tests hold the things that
would make that number wrong without failing anything: the scripts it counts, the ones
a script asks for that no tag shows, the size it gives each, and the ceilings it
compares them with. The ceilings bound cost, not membership, so the deferred
``shell-tools`` bundle is held out of the startup scripts here as well.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from devtools import check_startup_scripts as check
from metabrowser import paths_safe, server
from tests.required_tools import needs_node, require_node

pytestmark = needs_node


def _tag_before_app(html: str, tag: str) -> str:
    """*html* with *tag* written ahead of the shell's last startup script."""

    assert html.count('<script src="/static/app.js') == 1
    return html.replace('<script src="/static/app.js', tag + '<script src="/static/app.js', 1)


def _block_after_app(html: str, block: str) -> str:
    """*html* with an inline script after the shell's last startup script."""

    head, tag, rest = html.partition('<script src="/static/app.js')
    close = rest.index("</script>") + len("</script>")
    return head + tag + rest[:close] + block + rest[close:]


def test_the_shell_fits_the_budget(capsys: pytest.CaptureFixture[str]) -> None:
    assert check.main() == 0
    summary = capsys.readouterr().out.splitlines()
    assert summary[0].startswith("startup scripts: ")
    assert " target; informational)" in summary[0]
    # Shells with additional scripts are reported beside the same target, by name.
    assert summary[1].startswith("  a pull-request address adds pull-route.js: ")
    assert summary[2].startswith("  a pinned revision adds git-path.js, source-qualified.js: ")
    # The checkout also adds repository context and the source route script.
    assert summary[3].startswith("  a github.com checkout's shell is ")
    assert all(line.endswith("not gated)") for line in summary[1:])


def test_the_shell_is_rendered_for_a_folder_whatever_the_process_served(
    tmp_path: Path,
) -> None:
    # The check renders through the application for a folder of its own. A source the
    # process was serving before, here a folder with a file in it, changes nothing.
    (tmp_path / "notes.md").write_text("# Notes\n", encoding="utf-8")
    server._set_root_dir(tmp_path)  # pyright: ignore[reportPrivateUsage]
    after_another_source = check.startup_script_paths(check.render_folder_shell())
    assert after_another_source == check.startup_script_paths(check.render_folder_shell())
    assert "/static/app.js" in after_another_source
    assert "/static/git-path.js" not in after_another_source


def test_a_pull_request_address_has_its_routes_as_a_startup_script() -> None:
    # The server knows the address when it renders, so the page's routes arrive with
    # the shell and not a round trip after it. A folder's other pages never get them.
    folder_html, pull_html = check.render_shells(check.FOLDER_ADDRESS, check.PULL_ADDRESS)
    folder = check.startup_script_paths(folder_html)
    pull = check.startup_script_paths(pull_html)
    added = [f"/static/{name}" for name in server.PULL_PAGE_STARTUP_SCRIPTS]
    assert added == ["/static/pull-route.js"]
    assert sorted(pull) == sorted(folder + added)
    assert not set(added) & set(folder)
    # And nothing on either page asks for a script itself before the first tree.
    assert check.script_requests(folder_html, check.FOLDER_ADDRESS) == []
    assert check.script_requests(pull_html, check.PULL_ADDRESS) == []


def test_a_github_checkouts_shell_is_measured_as_the_application_sends_it(
    tmp_path: Path,
) -> None:
    # The checkout's line reports how much more the application sends for its shell than
    # for a plain folder's: the two pages as sent, the repository context among what
    # differs, and not only some of the scripts that differ (review B2 on #552).
    plain, checkout = tmp_path / "plain", tmp_path / "check"
    plain.mkdir()
    checkout.mkdir()
    check._github_checkout(checkout)  # pyright: ignore[reportPrivateUsage]
    original = paths_safe.ROOT_DIR
    shells: dict[str, str] = {}
    sent: dict[str, int] = {}
    try:
        for name, folder in (("plain", plain), ("checkout", checkout)):
            server._set_root_dir(folder.resolve())  # pyright: ignore[reportPrivateUsage]
            with TestClient(server.app, base_url="http://127.0.0.1") as client:
                response = client.get("/view/", headers={"Accept-Encoding": "gzip"})
            assert response.status_code == 200, name
            assert response.headers.get("content-encoding") == "gzip", name
            shells[name], sent[name] = response.text, response.num_bytes_downloaded
    finally:
        server._set_root_dir(original)  # pyright: ignore[reportPrivateUsage]
    assert '"host": "github.com"' in shells["checkout"]
    assert "window.METABROWSER_REPOSITORY_CONTEXT=null;" in shells["plain"]
    growth = check.shell_growth_bytes(shells["checkout"], shells["plain"])
    assert growth == sent["checkout"] - sent["plain"] > 0


def test_the_ceilings_are_the_budget_files() -> None:
    budgets = tomllib.loads(check.BUDGETS.read_text(encoding="utf-8"))["metrics"]
    limits = check.load_limits()
    assert limits.requests == budgets["startup_script_requests"]["maximum"]
    assert limits.transfer_kb == budgets["startup_script_transfer_kb"]["maximum"]
    # Request count is a hard gate; transfer KB is an informational target (mb-p6wg).
    assert budgets["startup_script_requests"]["policy"] == "gate"
    assert budgets["startup_script_transfer_kb"]["policy"] == "target"


def test_a_lower_ceiling_fails_and_names_the_scripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    scripts = check.measure(check.render_folder_shell())
    measured = check.transfer_kb(scripts)
    budgets = tmp_path / "budgets.toml"

    # Crossing the informational transfer target alone is reported without failing.
    budgets.write_text(
        f"[metrics.startup_script_requests]\nmaximum = {len(scripts)}\n"
        f"[metrics.startup_script_transfer_kb]\nmaximum = {measured - 1}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check, "BUDGETS", budgets)
    assert check.main() == 0
    informational = capsys.readouterr()
    assert "bytes over target; informational)" in informational.out.splitlines()[0]
    assert informational.err == ""

    # Crossing the request-count gate fails and lists scripts largest-first.
    budgets.write_text(
        f"[metrics.startup_script_requests]\nmaximum = {len(scripts) - 1}\n"
        f"[metrics.startup_script_transfer_kb]\nmaximum = {measured - 1}\n",
        encoding="utf-8",
    )
    assert check.main() == 1
    captured = capsys.readouterr()
    report = captured.err
    assert f"the budget is {len(scripts) - 1}" in report
    assert "bytes over target; informational)" in captured.out.splitlines()[0]
    # The largest script leads the list a reader works down.
    largest = max(scripts, key=lambda script: script.transfer_bytes)
    assert report.index(largest.url_path) == min(
        report.index(script.url_path) for script in scripts
    )


def _bundled_at_startup(html: str) -> list[str]:
    """The scripts of *html*'s on-demand bundles that it also requests as startup scripts."""

    bundles = json.loads(
        html.split("window.METABROWSER_ASSET_BUNDLES=", 1)[1].split(";</script>", 1)[0]
    )
    assert "/static/git-panel.js" in {
        urlsplit(asset["src"]).path for asset in bundles["shell-tools"]
    }
    startup = set(check.startup_script_paths(html))
    bundled = {
        urlsplit(asset.get("src") or asset["module"]).path
        for assets in bundles.values()
        for asset in assets
    }
    return sorted(bundled & startup)


@pytest.mark.parametrize("address", [check.FOLDER_ADDRESS, check.PULL_ADDRESS])
def test_no_on_demand_script_is_a_startup_script(address: str) -> None:
    # An on-demand bundle's script, such as the shell's navigation, search, Help, and Git
    # tools, loads after the first usable tree. The two ceilings bound what the startup
    # scripts cost, not which scripts they are, and their headrooms add: at 27ea216c a
    # shell with five shell tools as startup scripts fit both. So membership is held
    # here, whatever the budget file allows. The one exception is the server's own: at a
    # pull-request address its routes are a startup script (PULL_PAGE_STARTUP_SCRIPTS),
    # and everywhere else the pull-route bundle.
    html = check.render_shells(address)[0]
    named = server.PULL_PAGE_STARTUP_SCRIPTS if address == check.PULL_ADDRESS else ()
    assert _bundled_at_startup(html) == sorted(f"/static/{name}" for name in named)


def test_a_shell_tool_made_a_startup_script_is_named() -> None:
    # The variant that fit both ceilings at 27ea216c: five shell tools as tags before
    # app.js.
    eager = ["main-tabs.js", "catalog-feed.js", "git-graph.js", "git-history-window.js"]
    eager.append("git-panel.js")
    html = check.render_folder_shell()
    tags = "".join(f'<script src="/static/{name}"></script>' for name in eager)
    assert _bundled_at_startup(_tag_before_app(html, tags)) == sorted(
        f"/static/{name}" for name in eager
    )


@pytest.mark.parametrize("attribute", ["", " defer", " async"], ids=["blocking", "defer", "async"])
def test_a_script_added_to_the_shell_is_counted_whatever_its_attributes(attribute: str) -> None:
    # git-panel.js is an on-demand script, and as a startup script it is counted against
    # the request gate and transfer total. A deferred or async script is requested as the
    # parser meets it, the same as a blocking one. The ceiling here is the shell's own
    # count, so that the added script crosses it; test_no_on_demand_script_is_a_startup_script
    # also keeps every on-demand bundle out of the startup set regardless of headroom.
    html = check.render_folder_shell()
    before = check.measure(html)
    after = check.measure(
        _tag_before_app(html, f'<script{attribute} src="/static/git-panel.js"></script>')
    )
    at_the_shell = check.Limits(requests=len(before), transfer_kb=check.transfer_kb(before))

    assert [script.url_path for script in after if script not in before] == ["/static/git-panel.js"]
    assert len(after) == len(before) + 1
    assert check.transfer_kb(after) > check.transfer_kb(before)
    assert check.problems(before, at_the_shell) == []
    over = check.problems(after, at_the_shell)
    assert len(over) == 1 and over[0].startswith("startup_script_requests:")


def test_what_the_probe_leaves_out_is_left_out() -> None:
    html = (
        '<script src="/static/app.js?v=1"></script>'
        '<script src="/static/vendor/highlight.min.js"></script>'
        "<script>window.inline = 1;</script>"
        '<link rel="stylesheet" href="/static/styles.css">'
    )
    assert check.startup_script_paths(html) == ["/static/app.js"]


def test_a_module_script_stops_the_check() -> None:
    # What a module imports is requested before DOMContentLoaded too, and no reading
    # of the HTML shows it. The check says it cannot count that; it does not guess.
    html = _tag_before_app(
        check.render_folder_shell(), '<script type="module" src="/static/navigation.js"></script>'
    )
    with pytest.raises(SystemExit, match="module script") as stopped:
        check.measure(html)
    assert "/static/navigation.js" in str(stopped.value)


@pytest.mark.parametrize(
    ("block", "requested"),
    [
        # A script that asks the asset loader for a bundle as it runs.
        (
            '<script>window.MetabrowserAssets.ensureAsset("pull-route");</script>',
            ("script", "/static/pull-route.js"),
        ),
        # One that waits for DOMContentLoaded and asks then: still before it ends.
        (
            '<script>document.addEventListener("DOMContentLoaded", () => {'
            ' window.MetabrowserAssets.ensureAsset("sdk-views"); });</script>',
            ("script", "/static/plugin-sdk-views.js"),
        ),
        # One that appends the element itself, and one that only preloads.
        (
            '<script>var s = document.createElement("script");'
            ' s.src = "/static/git-panel.js"; document.head.appendChild(s);</script>',
            ("script", "/static/git-panel.js"),
        ),
        (
            '<script>var l = document.createElement("link");'
            ' l.setAttribute("rel", "modulepreload");'
            ' l.setAttribute("href", "/plugin-static/text/index.js");'
            " document.head.append(l);</script>",
            ("link rel=modulepreload", "/plugin-static/text/index.js"),
        ),
        ('<script>import("/plugin-static/text/index.js");</script>', None),
    ],
    ids=["asset-loader", "on-DOMContentLoaded", "appended-script", "preload", "import"],
)
def test_a_script_that_asks_for_a_script_at_startup_fails_the_check(
    block: str, requested: tuple[str, str] | None
) -> None:
    # No tag shows these requests and the gate counts every one of them. The session
    # runs the shell's own scripts and reports each; the check refuses it by name.
    html = check.render_folder_shell()
    scripts = check.measure(html)
    assert check.script_requests(html, check.FOLDER_ADDRESS) == []

    asked = check.script_requests(_block_after_app(html, block), check.FOLDER_ADDRESS)

    expected = requested or ("import()", "/plugin-static/text/index.js")
    assert [(request.how, request.url_path) for request in asked] == [expected]
    found = check.problems(scripts, check.load_limits(), {check.FOLDER_ADDRESS: asked})
    assert len(found) == 1
    assert f"at /view/ requests {expected[1]} ({expected[0]})" in found[0]


def test_a_shell_whose_scripts_throw_stops_the_check() -> None:
    # A page whose startup failed tells nothing about what it requests.
    html = _block_after_app(check.render_folder_shell(), "<script>startup.broke();</script>")
    with pytest.raises(SystemExit, match="did not run in the startup session") as stopped:
        check.script_requests(html, check.FOLDER_ADDRESS)
    assert "ReferenceError: startup is not defined" in str(stopped.value)


def test_the_computed_size_is_the_body_the_application_sends() -> None:
    # The check compresses each file itself. That is the gate's number only while it is
    # what the running application sends, gzip middleware and all.
    scripts = check.measure(check.render_folder_shell())
    client = TestClient(server.app, base_url="http://127.0.0.1")
    assert len(scripts) > 10
    for script in scripts:
        response = client.get(script.url_path, headers={"Accept-Encoding": "gzip"})
        assert response.status_code == 200, script.url_path
        assert response.headers.get("content-encoding") == "gzip", script.url_path
        assert (
            response.num_bytes_downloaded
            == script.transfer_bytes - check.RESOURCE_TIMING_HEADER_BYTES
        ), script.url_path
        assert len(response.content) == script.decoded_bytes, script.url_path


def test_the_check_measures_with_delivery_and_refuses_a_middleware_that_differs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # One computation of what a gzip client is sent (review A of #455, A8): the check's is
    # metabrowser.delivery's, and a middleware set apart from it stops the check.
    from metabrowser import delivery

    body = b"const x = 1;\n" * 400
    assert check.sent_body_bytes(body) == delivery.sent_size(body)
    monkeypatch.setattr(delivery, "GZIP_LEVEL", delivery.GZIP_LEVEL + 1)
    with pytest.raises(SystemExit, match="they must agree"):
        check.sent_body_bytes(body)


# The probe's own selection and rounding, run on Resource Timing entries: the functions
# probe.js defines ahead of its body, which is what a browser capture evaluates.
_PROBE_ARITHMETIC = """
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const sandbox = { URL };
vm.createContext(sandbox);
vm.runInContext(source.slice(0, source.indexOf("\\n(async () =>")), sandbox);
const { entries, domContentLoadedEventEnd } = JSON.parse(process.argv[2]);
const counted = sandbox.startupScriptResources(entries, domContentLoadedEventEnd);
process.stdout.write(JSON.stringify({
  names: counted.map((entry) => entry.name),
  kb: sandbox.transferKb(counted),
  paths: sandbox.startupScriptPaths(counted),
}));
"""


def _probe(entries: Sequence[Mapping[str, object]]) -> dict[str, Any]:
    probe = check.ROOT / "explorations" / "performance-loop" / "probe.js"
    result = subprocess.run(
        [
            require_node(),
            "-e",
            _PROBE_ARITHMETIC,
            str(probe),
            json.dumps({"entries": entries, "domContentLoadedEventEnd": 100}),
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=20,
    )
    return cast("dict[str, Any]", json.loads(result.stdout))


def test_the_probe_counts_and_rounds_what_the_check_does() -> None:
    scripts = check.measure(check.render_folder_shell())
    origin = "http://127.0.0.1:8000"
    counted = [
        {
            "name": f"{origin}{script.url_path}?v=1",
            "startTime": 5,
            "transferSize": script.transfer_bytes,
            "encodedBodySize": script.transfer_bytes - check.RESOURCE_TIMING_HEADER_BYTES,
        }
        for script in scripts
    ]
    # What the gate leaves out, in a browser's own entries: a vendored library, a
    # script that started after DOMContentLoaded, and anything that is not a script.
    others = [
        {"name": f"{origin}/static/vendor/highlight.min.js", "startTime": 5, "transferSize": 41444},
        {"name": f"{origin}/static/known-file-catalog.js", "startTime": 100, "transferSize": 13470},
        {"name": f"{origin}/static/styles.css", "startTime": 5, "transferSize": 30000},
        {"name": f"{origin}/api/tree", "startTime": 5, "transferSize": 900},
    ]

    probe = _probe(counted + others)

    assert probe["names"] == [entry["name"] for entry in counted]
    assert probe["kb"] == check.transfer_kb(scripts)
    assert probe["paths"] == [f"{script.url_path}?v=1" for script in scripts]
    # A script the browser's cache answered transferred nothing, and one answered 304
    # transferred its headers' 300 bytes and no body: neither is read back. Each has the
    # shape Chrome gives it: a cache hit keeps its full encodedBodySize (review C of #455,
    # C1, reproduced in headless Chrome).
    cached = {
        "name": f"{origin}/static/app.js?v=2",
        "startTime": 5,
        "transferSize": 0,
        "encodedBodySize": 6413,
    }
    revalidated = {
        "name": f"{origin}/static/app.js?v=3",
        "startTime": 5,
        "transferSize": check.RESOURCE_TIMING_HEADER_BYTES,
        "encodedBodySize": 0,
    }
    assert _probe([*counted, cached, revalidated])["paths"] == probe["paths"]


def test_the_loop_reads_the_number_this_check_computes() -> None:
    """`run.py record` reads `startup_script_transfer_kb` again from the scripts the page
    named, compressed as the remote path sends them, because a loopback browser of a
    local server is sent them uncompressed (H115). It must stay this check's number,
    which is the browser's on a server that compresses toward it."""
    runner = check.ROOT / "explorations" / "performance-loop" / "run.py"
    spec = importlib.util.spec_from_file_location("metabrowser_performance_loop", runner)
    assert spec is not None and spec.loader is not None
    loop = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loop)
    scripts = check.measure(check.render_folder_shell())
    client = TestClient(server.app, base_url="http://127.0.0.1")

    def read(path: str, _timeout_s: float) -> bytes:
        answer = client.get(path, headers={"Accept-Encoding": "identity"})
        assert "content-encoding" not in answer.headers, path
        return answer.content

    paths = [script.url_path for script in scripts]
    assert loop._startup_script_transfer_kb(paths, read) == check.transfer_kb(scripts)


@pytest.mark.parametrize("total", [175 * 1024 + 511, 175 * 1024 + 512, 1, 0])
def test_the_check_rounds_half_a_kibibyte_as_the_probe_does(total: int) -> None:
    script = check.StartupScript("/static/app.js", total, total)
    entry = {"name": "http://127.0.0.1:8000/static/app.js", "startTime": 5, "transferSize": total}
    assert _probe([entry])["kb"] == check.transfer_kb([script])
    # The ceiling in bytes is the last total the gate still reports as its kilobytes.
    limits = check.Limits(requests=25, transfer_kb=175)
    assert check.transfer_kb([check.StartupScript("a", 0, limits.transfer_bytes)]) == 175
    assert check.transfer_kb([check.StartupScript("a", 0, limits.transfer_bytes + 1)]) == 176


def test_lint_check_runs_it() -> None:
    # Both `make lint` and `make lint-check` run the shared repo-checks list from
    # devtools.lint, which includes devtools.check_startup_scripts and
    # tests/test_docs_discipline.py (so docs-only CI enforces durable footers and links).
    from devtools import lint as devtools_lint

    repo_cmds = devtools_lint._repo_check_commands()  # pyright: ignore[reportPrivateUsage]
    check_cmds = devtools_lint._check_commands(repo_checks=True)  # pyright: ignore[reportPrivateUsage]
    assert any(cmd[-2:] == ["-m", "devtools.check_startup_scripts"] for cmd in repo_cmds)
    assert any(cmd[-2:] == ["-m", "devtools.check_startup_scripts"] for cmd in check_cmds)
    assert any("tests/test_docs_discipline.py" in cmd for cmd in repo_cmds)
    assert any("tests/test_docs_discipline.py" in cmd for cmd in check_cmds)
    for target, expected in (
        ("lint", "python -m devtools.lint --repo-checks"),
        ("lint-check", "python -m devtools.lint --check --repo-checks"),
    ):
        planned = subprocess.run(
            ["make", "--dry-run", target],
            cwd=check.ROOT,
            capture_output=True,
            check=True,
            text=True,
            timeout=30,
        )
        assert any(line.rstrip().endswith(expected) for line in planned.stdout.splitlines()), target


def test_devtools_lint_fix_mode_propagates_repo_check_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`make lint` runs `_repo_check_commands()` after auto-fixes and propagates failures."""
    from devtools import lint as devtools_lint

    monkeypatch.setattr("sys.argv", ["devtools.lint", "--repo-checks"])
    monkeypatch.setattr(devtools_lint, "find_source_naming_findings", lambda: [])
    monkeypatch.setattr(devtools_lint, "run", lambda _cmd: 0)
    monkeypatch.setattr(devtools_lint, "_repo_check_commands", lambda: [["fake-check"]])
    monkeypatch.setattr(
        devtools_lint,
        "_run_checks_parallel",
        lambda cmds: 1 if cmds == [["fake-check"]] else 0,
    )
    assert devtools_lint.main() == 1
