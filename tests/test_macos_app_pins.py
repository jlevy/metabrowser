"""The macOS app's copies of ``metab``'s values, each held to its definition here.

The app copies a few of ``metab``'s constants into Swift, where nothing imports them:
the bounds on acquiring a source, which a repository's start must outlast; the port walk,
which keeps the two launch gates' ranges apart; the hosts of the GitHub reducer; and the
page size of the cache's sources route. Its ``Info.plist`` also declares the key
``--present`` reads before it sends anything, and the oldest ``metab`` it runs, which
``--doctor`` reads; each install's upgrade step is the doctor's. It also reads two kinds
of ``metab``'s output: the clone report a repository's start writes to stderr, which its
status view shows, and the state an ``Error:`` line names, which says when GitHub is why
a start failed; its tests parse samples of each, which are held here to what ``metab``
writes.
These checks run in CI's Python jobs, which run on every change, so a change on either
side fails here, where the macOS workflow's path filter would not have run the app's own
tests (review A5 on #539).
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import plistlib
import re
import tomllib
from pathlib import Path
from typing import Any, cast, get_args
from urllib.parse import parse_qs, urlsplit

import pytest

from devtools import app_contract
from metabrowser.builtin_plugins.github import gh as github_gh
from metabrowser.builtin_plugins.github import gh_status as github_gh_status
from metabrowser.builtin_plugins.github import provider as github_provider
from metabrowser.builtin_plugins.github import urls as github_urls
from metabrowser.cache.acquire import RESERVATION_WAIT_S
from metabrowser.cache.origin import (
    REMOTE_PROBE_TIMEOUT_S,
    RemoteFailureState,
    describe_remote_failure,
)
from metabrowser.cache.projection import MAX_PAGE_LIMIT, MAX_URL_FILTERS, sources_response
from metabrowser.cache.records import canonical_now
from metabrowser.cli import clone_report
from metabrowser.cli.clone_report import LOG_INTERVAL_S, CloneReport, saying_while_waiting
from metabrowser.cli.doctor import LAUNCH_STORAGE_OVERRIDES, STORAGE_OVERRIDES
from metabrowser.cli.present import (
    MINIMUM_MACOS_APP_VERSION,
    MINIMUM_METAB_KEY,
    OPENS_URLS_KEY,
    Presentable,
    meets_release,
    resolve_target,
)
from metabrowser.commit_ids import SHORT_COMMIT_CHARS
from metabrowser.connectivity import OFFLINE_ENV
from metabrowser.git.process import GIT_ACQUISITION_TIMEOUT_S
from metabrowser.git.progress import GitProgress
from metabrowser.home import METABROWSER_CACHE_DIR_ENV
from metabrowser.server_utils import DEFAULT_PORT_SEARCH_COUNT
from metabrowser.settings import DEFAULT_BROWSER_PORT
from tests.cache_home_fixture import FLASK_HTTPS, build_populated_home
from tests.golden_harness import run_session

APP = Path(__file__).resolve().parent.parent / "apps" / "macos"
SHELL_CORE = APP / "Sources" / "ShellCore"
SHELL_CORE_TESTS = APP / "Tests" / "ShellCoreTests"
GOLDEN = Path(__file__).resolve().parent / "golden"
PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
CHANGELOG = PYPROJECT.parent / "CHANGELOG.md"


def _swift_value(relative: str, declaration: str) -> str:
    """What ``declaration`` (``static let NAME``, with or without a type) is set to."""

    source = (SHELL_CORE / relative).read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^\s*(?:public\s+)?static\s+let\s+{re.escape(declaration)}(?:\s*:\s*[\w<>]+)?\s*=\s*(.+?)\s*$",
        re.MULTILINE,
    )
    found = pattern.findall(source)
    assert len(found) == 1, f"{declaration} is not set once in {relative}: {found}"
    return found[0]


def _swift_seconds(relative: str, declaration: str) -> float:
    value = _swift_value(relative, declaration)
    match = re.fullmatch(r"\.seconds\((\d+(?:\.\d+)?)\)", value)
    assert match, f"{declaration} in {relative} is not .seconds(N): {value}"
    return float(match.group(1))


def _swift_int(relative: str, declaration: str) -> int:
    value = _swift_value(relative, declaration)
    assert re.fullmatch(r"\d+", value), (
        f"{declaration} in {relative} is not a whole number: {value}"
    )
    return int(value)


DEADLINE = "Supervision/StartupDeadline.swift"


def _minimum_metab() -> tuple[int, int, int]:
    value = _swift_value("Setup/MetabVersion.swift", "minimumRelease")
    match = re.fullmatch(r"\[(\d+), (\d+), (\d+)\]", value)
    assert match, f"MetabRequirement.minimumRelease is not [X, Y, Z]: {value}"
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def test_a_checkout_reports_the_next_minor_release() -> None:
    """A checkout must meet a runtime requirement raised to the next minor release."""

    tool = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]
    assert tool["uv-dynamic-versioning"]["bump"] == {"enable": True, "index": 1}, (
        "a checkout must report the next minor release as its development version, so it "
        "meets a minimum raised to that release"
    )


def test_a_checkout_rebuilds_its_version_after_a_commit_or_a_tag() -> None:
    """``make install`` is what the app tells a checkout's user to run, and it reaches a
    raised minimum only if the editable install's version is rebuilt when the commit or
    the tags change; by default uv rebuilds it only when ``pyproject.toml`` changes.
    """

    tool = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]
    keys = tool["uv"]["cache-keys"]
    assert {"file": "pyproject.toml"} in keys
    assert {"git": {"commit": True, "tags": True}} in keys


def test_the_apps_minimum_metab_is_released_or_next() -> None:
    """The minimum is the latest release's next minor at most, since a checkout reports
    that as its development version, and ``isReleased`` is true only once the latest
    release meets it, or the app would send users to an upgrade PyPI cannot satisfy.

    The latest release is the first ``## X.Y.Z`` heading in ``CHANGELOG.md``, which the
    release-preparation pull request adds before the tag (``docs/dev-publishing.md``).
    """

    headings = re.findall(
        r"^## (\d+)\.(\d+)\.(\d+)$", CHANGELOG.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert headings, "CHANGELOG.md names no release"
    major, minor, patch = (int(part) for part in headings[0])
    latest = (major, minor, patch)
    minimum = _minimum_metab()
    released = _swift_value("Setup/MetabVersion.swift", "isReleased")
    assert released in {"true", "false"}, f"MetabRequirement.isReleased is {released}"
    assert minimum <= (major, minor + 1, 0), (
        f"MetabRequirement.minimumRelease is {list(minimum)}, beyond {major}.{minor + 1}.0, "
        f"the next minor after the latest release, {major}.{minor}.{patch}: a checkout "
        "reports that as its development version, so the app would refuse every one"
    )
    if minimum > latest:
        assert released == "false", (
            f"MetabRequirement.minimumRelease is {list(minimum)}, newer than the latest "
            f"release, {major}.{minor}.{patch}, so isReleased must be false: the upgrade "
            "command the app shows would ask PyPI for a release it does not have"
        )


def test_the_acquisition_bounds_are_metabs() -> None:
    probe = _swift_seconds(DEADLINE, "remoteProbe")
    fetch = _swift_seconds(DEADLINE, "fetch")
    validation = _swift_seconds(DEADLINE, "validation")
    attempts = _swift_int(DEADLINE, "attempts")
    assert probe == REMOTE_PROBE_TIMEOUT_S
    assert fetch == GIT_ACQUISITION_TIMEOUT_S
    # MetabAcquisition.reservationWait is RESERVATION_WAIT_S's expression.
    assert attempts * (probe + fetch + validation) == RESERVATION_WAIT_S
    assert _swift_seconds(DEADLINE, "progressLineInterval") == LOG_INTERVAL_S


def test_the_port_walk_is_metabs() -> None:
    launch = "Supervision/ServerLaunch.swift"
    assert _swift_int(launch, "defaultBasePort") == DEFAULT_BROWSER_PORT
    assert _swift_int(launch, "portSearchCount") == DEFAULT_PORT_SEARCH_COUNT
    # The repositories' walk starts a whole walk past the folders' range, and so past 8443.
    assert _swift_value(launch, "repositoryBasePort") == "defaultBasePort + 2 * portSearchCount"
    assert (
        _swift_value(launch, "cloningRepositoryBasePort") == "repositoryBasePort + portSearchCount"
    )


def test_the_event_log_bridge_handler_name_matches_health_status_js() -> None:
    """``WebConfiguration.openEventLogHandlerName`` matches the handler name that
    ``static/health-status.js`` posts to when clicking "Open full logs" in the Cloud
    Status popover.
    """

    handler = _swift_value("Web/WebConfiguration.swift", "openEventLogHandlerName").strip('"')
    health_js = (PYPROJECT.parent / "src/metabrowser/static/health-status.js").read_text(
        encoding="utf-8"
    )
    assert f"messageHandlers?.{handler}" in health_js


def test_the_link_hosts_are_the_github_reducers() -> None:
    value = _swift_value("Folders/PresentPlan.swift", "hosts")
    hosts = set(re.findall(r'"([^"]+)"', value))
    assert hosts == set(github_urls._WEB_HOSTS) | {github_urls._RAW_HOST}


def test_the_cache_url_batch_limit_is_metabs() -> None:
    assert _swift_int("Folders/RepositoryCache.swift", "maxURLFilters") == MAX_URL_FILTERS


def test_the_about_box_cuts_a_commit_as_every_line_does() -> None:
    # The build records the full ID (scripts/common.sh, `source_commit`), and the About
    # box shows it as the page and the CLI show a commit (docs/design-system.md, "Short
    # Commit IDs").
    assert _swift_int("App/AppIdentity.swift", "shortCommitChars") == SHORT_COMMIT_CHARS


@pytest.mark.skipif(os.name != "posix", reason="owner-only storage needs POSIX")
def test_the_cache_answer_the_app_reads_is_metabs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``RepositoryCache.read`` finds a repository by keys and a value of the sources route.

    A renamed key, or another value for a published source, would make the app ask before
    every link with CI green on both sides (review C6 on #539). A source published as
    ``metab URL`` publishes one has them, under the root the dry run reports for a link
    into the repository, which is what the app compares ``display_url`` with.
    """

    # The keys and the value are the ones the app's contract declares for this route
    # (apps/macos/metab-contract.toml), which is the one list of them.
    declared = app_contract.load().surface("cache-sources")
    assert declared is not None, "the app's contract no longer declares cache-sources"
    read = {segment.removesuffix("[]") for path in declared.json for segment in path.split(".")}
    read |= {value for values in declared.values.values() for value in values}
    swift = (SHELL_CORE / "Folders" / "RepositoryCache.swift").read_text(encoding="utf-8")
    for literal in sorted(read):
        assert f'"{literal}"' in swift, f"RepositoryCache.swift no longer reads {literal!r}"

    home = tmp_path / "home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(home))
    build_populated_home(home)
    target = resolve_target("https://github.com/Pallets/Flask/pull/1", "", local=False)
    assert isinstance(target, Presentable)
    assert target.root == FLASK_HTTPS.address
    status, answer = sources_response(limit=MAX_PAGE_LIMIT, after=None, urls=[target.root])
    assert status == 200
    page = cast("dict[str, Any]", answer)
    rows = [
        row
        for row in page["sources"]
        if row["identity"] is not None and row["identity"]["display_url"] == target.root
    ]
    assert len(rows) == 1
    assert rows[0]["publication"] == "published"
    assert rows[0]["problems"] == []


def test_the_app_declares_what_present_reads() -> None:
    """``--present`` sends a URL only to a bundle that declares the key (review A7)."""

    info = plistlib.loads((APP / "Resources" / "Info.plist").read_bytes())
    assert info.get(OPENS_URLS_KEY) is True
    # File > Open Recent lists repositories only when the bundle declares the same key.
    assert _swift_value("Folders/RecentTargets.swift", "opensURLsKey") == f'"{OPENS_URLS_KEY}"'


def test_the_app_declares_its_minimum_metab_for_the_doctor() -> None:
    """``metab --doctor`` reads the oldest ``metab`` the app it finds runs from that app's
    ``Info.plist`` (``MINIMUM_METAB_KEY``), so Terminal can say whether its ``metab`` is
    new enough; the value is the app's own ``MetabRequirement.minimumRelease``.
    """

    info = plistlib.loads((APP / "Resources" / "Info.plist").read_bytes())
    assert info.get(MINIMUM_METAB_KEY) == ".".join(str(part) for part in _minimum_metab())


def test_the_minimum_macos_app_version_does_not_exceed_this_checkouts_app() -> None:
    """``MINIMUM_MACOS_APP_VERSION`` is a valid dotted numeric release and does not exceed
    ``apps/macos/VERSION``, so a CLI bump cannot accidentally lock out the macOS app
    developed in the same checkout.
    """

    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", MINIMUM_MACOS_APP_VERSION), (
        f"MINIMUM_MACOS_APP_VERSION is not a dotted numeric release: {MINIMUM_MACOS_APP_VERSION!r}"
    )
    app_version = (APP / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", app_version), (
        f"apps/macos/VERSION is not a dotted numeric release: {app_version!r}"
    )
    assert meets_release(app_version, MINIMUM_MACOS_APP_VERSION) is True, (
        f"MINIMUM_MACOS_APP_VERSION ({MINIMUM_MACOS_APP_VERSION}) exceeds apps/macos/VERSION "
        f"({app_version}); bump apps/macos/VERSION or lower the CLI floor"
    )


def test_published_macos_version_is_valid_and_does_not_exceed_app_version() -> None:
    """``apps/macos/PUBLISHED_RELEASE.json`` drives the website's macOS download button and
    ``releases.json`` manifest as one promoted record, never ahead of ``apps/macos/VERSION``
    or ``MetabRequirement.minimumRelease``.
    """

    record = json.loads((APP / "PUBLISHED_RELEASE.json").read_text(encoding="utf-8"))
    assert isinstance(record, dict), "apps/macos/PUBLISHED_RELEASE.json must be a JSON object"
    published = record.get("version")
    minimum_cli = record.get("minimum_cli")
    assert isinstance(published, str) and re.fullmatch(r"\d+\.\d+\.\d+", published), (
        f"apps/macos/PUBLISHED_RELEASE.json version is not X.Y.Z: {published!r}"
    )
    assert isinstance(minimum_cli, str) and re.fullmatch(r"\d+\.\d+\.\d+", minimum_cli), (
        f"apps/macos/PUBLISHED_RELEASE.json minimum_cli is not X.Y.Z: {minimum_cli!r}"
    )
    app_version = (APP / "VERSION").read_text(encoding="utf-8").strip()
    assert meets_release(app_version, published) is True, (
        f"apps/macos/PUBLISHED_RELEASE.json ({published}) exceeds apps/macos/VERSION ({app_version})"
    )
    dev_minimum = ".".join(str(part) for part in _minimum_metab())
    assert meets_release(dev_minimum, minimum_cli) is True, (
        f"apps/macos/PUBLISHED_RELEASE.json minimum_cli ({minimum_cli}) exceeds "
        f"MetabRequirement.minimumRelease ({dev_minimum})"
    )
    notes = APP / "release-notes" / f"{published}.md"
    assert notes.is_file(), f"missing release notes for published macOS version: {notes}"


def test_the_apps_servers_get_the_storage_variables_the_doctor_expects() -> None:
    """``ChildEnvironment.passedThrough`` passes none of ``STORAGE_OVERRIDES`` and every one
    of ``LAUNCH_STORAGE_OVERRIDES``.

    The doctor's configuration and cache checks warn that a storage variable set in a
    terminal names a directory the app's servers do not read, because the app gives its
    children none of the first set, and of the second only what it was launched with, which
    a terminal's ``export`` does not reach; the doctor the app runs sees that launch's own.
    A name moved
    between the allowlist and either set would make a warning false or miss one.
    Resolve named entries as well so they cannot hide storage overrides.
    """

    source = (SHELL_CORE / "Runtime" / "ChildEnvironment.swift").read_text(encoding="utf-8")
    body = re.search(
        r"static let passedThrough: Set<String> = \[\n(.*?)\n    \]\n", source, re.DOTALL
    )
    assert body is not None, "ChildEnvironment.passedThrough not found"
    entries = [
        entry.strip()
        for line in body.group(1).splitlines()
        if not line.strip().startswith("//")
        for entry in line.split(",")
        if entry.strip()
    ]
    named = {
        "RecentTargets.recordVariable": _swift_value(
            "Folders/RecentTargets.swift", "recordVariable"
        ),
        "offlineVariable": _swift_value("Runtime/ChildEnvironment.swift", "offlineVariable"),
    }
    names = {json.loads(named.get(entry, entry)) for entry in entries}
    assert OFFLINE_ENV in names
    assert "HOME" in names, f"ChildEnvironment.passedThrough read as {sorted(names)}"
    assert not names & STORAGE_OVERRIDES
    assert names >= LAUNCH_STORAGE_OVERRIDES


def _elements(markup: dict[str, Any]) -> list[dict[str, Any]]:
    """An element of a session's transcript and every element under it."""

    found = [markup]
    for child in markup.get("children") or []:
        if isinstance(child, dict):
            found += _elements(cast("dict[str, Any]", child))
    return found


def test_the_link_the_apps_script_takes_is_the_one_the_page_marks() -> None:
    """``WebViewRequests.marker`` selects the View on GitHub button's main link.

    The app's user script takes a plain click on the element its selector matches and
    opens its web pane; the page only marks its links and knows nothing of the app. So the
    selector is a copy of the page's hook: renamed on one side alone, the button would
    open the default browser in the app with every test of either side green. The link
    is also what the script and the window expect of it: a page on github.com, and a
    link that opens a new window by itself, which is where a click the script leaves
    alone goes (``NavigationPolicy.decideNewWindow``).
    """

    marker = _swift_value("Web/WebViewRequests.swift", "marker")
    selector = re.fullmatch(r'#"(\w+)\[([\w-]+)="(\w+)"\]"#', marker)
    assert selector, f'WebViewRequests.marker is not tag[attribute="value"]: {marker}'
    tag, attribute, value = selector.groups()

    markup = run_session("counterpart-session.js")["markup"]
    marked = [element for element in _elements(markup) if element.get(attribute) == value]
    assert len(marked) == 1, f"the page marks {len(marked)} elements {attribute}={value!r}"
    link = marked[0]
    assert link["tag"] == tag
    assert link["href"].startswith("https://github.com/")
    assert (link["target"], link["rel"]) == ("_blank", "noopener")


def _marked(transcript: object, attribute: str) -> list[dict[str, Any]]:
    """Every element of a session's transcript, as ``{tag, attributes}``, that carries
    *attribute*, wherever in the transcript it is."""

    found: list[dict[str, Any]] = []
    if isinstance(transcript, dict):
        element = cast("dict[str, Any]", transcript)
        attributes = element.get("attributes")
        if isinstance(attributes, dict) and attribute in attributes:
            found.append(element)
        for value in element.values():
            found += _marked(value, attribute)
    elif isinstance(transcript, list):
        for value in cast("list[object]", transcript):
            found += _marked(value, attribute)
    return found


def test_the_link_the_apps_open_file_script_takes_is_the_one_the_pdf_plugin_marks() -> None:
    """``OpenFileRequests.attribute`` marks the ``pdf`` plugin's Open link, and its
    ``action`` is the one the plugin asks the host descriptor about.

    The app's user script takes a plain click on an ``a`` with that attribute, reads the
    attribute's value as the link's subject and its ``download`` as the file's name, and
    accepts only an ``href`` to ``/raw`` with one ``path``, which for ``filesystem`` it
    resolves under the folder. The plugin draws the link only when the descriptor the app
    defines names the action. So both are copies of the plugin's: renamed on one side
    alone, Open would vanish from the app, or download through the save panel, with
    every test of either side green.
    """

    attribute = _swift_value("Web/OpenFileRequests.swift", "attribute").strip('"')
    action = _swift_value("Web/OpenFileRequests.swift", "action").strip('"')
    source = (SHELL_CORE / "Web/OpenFileRequests.swift").read_text(encoding="utf-8")
    subjects_block = re.search(r"enum Subject\b[^{]*\{(.*?)\n\s*\}", source, re.DOTALL)
    assert subjects_block, "no `enum Subject` in OpenFileRequests.swift"
    subjects = set(re.findall(r'case \w+ = "(\w+)"', subjects_block.group(1)))
    assert subjects == {"filesystem", "git_revision"}, f"Request.Subject read as {subjects}"

    plugin = (PYPROJECT.parent / "src/metabrowser/builtin_plugins/pdf/index.js").read_text(
        encoding="utf-8"
    )
    assert re.search(rf'\bOPEN_FILE_MARKER = "{re.escape(attribute)}";', plugin)
    assert re.search(rf'\bOPEN_FILE_ACTION = "{re.escape(action)}";', plugin)

    marked = _marked(run_session("pdf-preview-session.js"), attribute)
    assert {element["attributes"][attribute] for element in marked} == subjects
    for element in marked:
        assert element["tag"] == "a"
        link = element["attributes"]
        name = link["download"]
        assert name and "/" not in name and name not in {".", ".."}, name
        href = urlsplit(link["href"])
        paths = parse_qs(href.query).get("path", [])
        assert href.path == "/raw" and len(paths) == 1 and paths[0], link["href"]
        if link[attribute] == "filesystem":
            parts = paths[0].split("/")
            assert not paths[0].startswith("/") and not {"", ".", ".."} & set(parts), paths[0]


def _swift_samples(name: str, enum: str) -> set[str]:
    """The one-line string literals in ``enum <enum> { … }`` of ``Tests/ShellCoreTests/<name>``.

    Only that enum's: the rest of the file also holds lines a test expects the app to
    reject, such as a pull request step without its elapsed time, and a sample set that
    took those in would accept ``metab`` writing one (review A2 on #571).
    """

    source = (SHELL_CORE_TESTS / name).read_text(encoding="utf-8")
    body = re.search(rf"^enum {re.escape(enum)} \{{\n(.*?)^\}}$", source, re.DOTALL | re.MULTILINE)
    assert body, f"{name} no longer declares enum {enum}"
    return set(re.findall(r'"((?:[^"\\\n]|\\.)*)"', body.group(1)))


def test_the_clone_report_the_app_reads_is_metabs(monkeypatch: pytest.MonkeyPatch) -> None:
    """``StartProgress`` parses the lines a repository's start writes without a terminal.

    ``CloneReport`` writes each sample ``StartProgressTests.swift`` parses, with the clock
    fixed, so a change to what ``metab`` says while it clones fails here rather than
    leaving the app's status view with nothing to say.
    """

    samples = _swift_samples("StartProgressTests.swift", "CloneReportSamples")
    # The test file expects the app to ignore this line, a pull request step without its
    # elapsed time, so it must not count as a sample: metab writing it fails here.
    assert "reading pull request 12" not in samples

    clock = [0.0]
    monkeypatch.setattr(clone_report, "_monotonic", lambda: clock[0])
    mib = 1024**2
    stream = io.StringIO()
    report = CloneReport(
        "https://github.com/octo/demo",
        "~/.cache/metabrowser",
        then="starting the server",
        stream=stream,
    )
    report.phase("fetching every object")
    clock[0] = 12.0
    report.tick()
    clock[0] = 40.0
    rate = int(9.5 * mib)
    for received in (334, 742):
        report.progress(
            GitProgress(
                stage="receiving",
                done=received,
                total=742,
                received_bytes=received * mib,
                bytes_per_second=rate,
            )
        )
    clock[0] = 104.0
    report.phase("done")
    report.cache_hit(canonical_now())

    async def read_pull_request() -> None:
        clock[0] = 0.0
        async with saying_while_waiting("reading pull request 12", stream=stream):
            clock[0] = 5.5
            await asyncio.sleep(clone_report.WAIT_QUIET_S + 0.2)

    asyncio.run(read_pull_request())
    written = stream.getvalue().splitlines()
    assert len(written) == 6, written
    missing = set(written) - samples
    assert not missing, f"StartProgressTests.swift no longer parses what metab writes: {missing}"


def test_the_github_failures_the_app_reads_are_metabs(monkeypatch: pytest.MonkeyPatch) -> None:
    """``GitHubFailure`` reads states ``metab`` names, from the lines ``metab`` prints.

    The states in its table are ``metab``'s; the clone failures ``GitHubFailureTests.swift``
    diagnoses are the lines ``describe_remote_failure`` builds, prefixed as the CLI prints
    an error; the hints it reads to tell that ``gh`` is missing or older than ``GH_MINIMUM``
    are the ones the GitHub provider gives; and the blocking pull-request sign-in lines
    are ``GithubSignInRequiredError`` for ``gh_missing``, ``gh_too_old``, and
    ``not_logged_in``. A start that fails as ``cli-github-not-found.txt`` records ends with
    the not-found lines.
    """

    swift = (SHELL_CORE / "Folders" / "GitHubFailure.swift").read_text(encoding="utf-8")
    table = re.search(r"static let kinds: \[String: Kind\] = \[(.*?)\n    \]", swift, re.DOTALL)
    assert table, "GitHubFailure.swift no longer declares its kinds"
    named = set(re.findall(r'"([a-z_]+)": \.', table.group(1)))
    states = set(get_args(RemoteFailureState.__value__)) | set(
        get_args(github_gh.GhFailureState.__value__)
    )
    assert named, "GitHubFailure.kinds names no state"
    assert named <= states, f"states metab never names: {named - states}"
    assert {"gh_missing", "gh_too_old", "not_logged_in"} <= named

    prefix = _swift_value("Folders/GitHubFailure.swift", "errorPrefix").strip('"')
    install_hint = _swift_value("Folders/GitHubFailure.swift", "installHint").strip('"')
    upgrade_hint = _swift_value("Folders/GitHubFailure.swift", "upgradeHint").strip('"')
    repository = "https://github.com/octo/absent"

    monkeypatch.setattr(github_provider, "kept_github_status", lambda: None)
    monkeypatch.setattr(github_provider, "gh_executable", lambda: "/opt/homebrew/bin/gh")
    found = prefix + describe_remote_failure("not_found_or_private", repository)
    monkeypatch.setattr(github_provider, "gh_executable", lambda: None)
    without_gh = prefix + describe_remote_failure("not_found_or_private", repository)
    assert install_hint in without_gh and install_hint not in found

    printed = (GOLDEN / "cli-github-not-found.txt").read_text(encoding="utf-8").splitlines()
    assert found in printed and without_gh in printed

    # Use explicit canonical paths so `install_method()` is deterministic across macOS and Linux
    # regardless of whether Homebrew `gh` exists on the test host.
    old_status_brew = github_gh_status._too_old("/opt/homebrew/Cellar/gh/2.80.0/bin/gh", "2.80.0")
    old_status_other = github_gh_status._too_old("/usr/local/custom/gh", "2.80.0")
    monkeypatch.setattr(github_provider, "gh_executable", lambda: "/opt/homebrew/bin/gh")
    monkeypatch.setattr(github_provider, "kept_github_status", lambda: old_status_brew)
    not_found_old_gh_brew = prefix + describe_remote_failure("not_found_or_private", repository)
    monkeypatch.setattr(github_provider, "kept_github_status", lambda: old_status_other)
    not_found_old_gh_other = prefix + describe_remote_failure("not_found_or_private", repository)
    for line in (not_found_old_gh_brew, not_found_old_gh_other):
        assert upgrade_hint in line and install_hint not in line

    missing_status = github_gh_status._refused(None, github_gh.GhUnavailableError())
    logged_out_status = github_gh_status._refused(
        "/opt/homebrew/bin/gh",
        github_gh.GhError(github_gh._SIGN_IN_MESSAGE, state="not_logged_in"),
    )
    sign_in_required = {
        f"{prefix}{github_provider.GithubSignInRequiredError(repository, 42, status)}"
        for status in (missing_status, old_status_brew, old_status_other, logged_out_status)
    }

    demo = "https://github.com/octo/demo"
    samples = _swift_samples("GitHubFailureTests.swift", "GitHubFailureSamples")
    printed_states = ("network_unreachable", "timed_out", "rate_limited", "server_error")
    built = {
        found,
        without_gh,
        not_found_old_gh_brew,
        not_found_old_gh_other,
        *(prefix + describe_remote_failure(state, demo) for state in printed_states),
        *sign_in_required,
    }
    missing = built - samples
    assert not missing, f"GitHubFailureTests.swift no longer diagnoses what metab prints: {missing}"
