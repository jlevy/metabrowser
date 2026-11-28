"""A page's github.com counterpart: the mapping's one statement, and the route's refusals.

``tests/golden/cli-api-counterpart.tryscript.md`` answers every page and every reason
over a checkout and a mirror; this module holds the design system's table to
:data:`~metabrowser.counterpart.PAGES`, checks what needs no repository, and holds the
View on GitHub button's browserless session (``tests/dom/counterpart-session.js``,
``tests/golden/cli-ui-counterpart.tryscript.md``) to its menu button's contract.
"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import get_args

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.github.pull_file_anchor import path_digest
from metabrowser.builtin_plugins.github.urls import (
    GithubUrlReducer,
    file_anchor,
    pulls_url,
    repository_url,
    stack_url,
)
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.providers import counterpart_host_for
from metabrowser.cache.urls import (
    FileAnchor,
    GitSource,
    RepositorySelection,
    classify_root_argument,
)
from metabrowser.counterpart import MAX_PAGE_CHARS, PAGES, REASONS, CounterpartReason
from metabrowser.repository_context import RepositoryContext
from tests.github_pull_fixture import install_fake_gh
from tests.golden_harness import run_session
from tests.required_tools import needs_git
from tests.source_checkout_fixture import admit_installed_git, build_checkout, git

DESIGN_SYSTEM = Path(__file__).resolve().parents[1] / "docs" / "design-system.md"
CANONICAL = "https://github.com/octo/demo"
COMMIT = "6df6ba6b3b36f70b432b10b50b9a156ba27bc348"
# `printf README.md | shasum -a 256`, as tests/test_github_url_reducer.py has it.
README_DIGEST = "b335630551682c19a781afebcf4d07bf978fb1f8ac04c6bf87428ed5106870f5"


def _section(text: str, heading: str) -> str:
    start = text.index(f"\n{heading}\n")
    level = heading.split(" ", 1)[0]
    after = text[start + len(heading) + 2 :]
    following = re.search(rf"^#{{1,{len(level)}}} ", after, flags=re.MULTILINE)
    return after if following is None else after[: following.start()]


def _where_it_appears() -> str:
    return _section(DESIGN_SYSTEM.read_text(encoding="utf-8"), "### Where It Appears")


def _table_rows(section: str) -> list[list[str]]:
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    cells = [[cell.strip() for cell in row.strip("|").split(" | ")] for row in rows]
    # The header and its rule.
    return cells[2:]


def _plain(cell: str) -> str:
    return cell.replace("`", "")


def test_the_design_system_table_is_the_mapping() -> None:
    rows = _table_rows(_where_it_appears())

    assert [(_plain(page), _plain(counterpart)) for page, counterpart, _ in rows] == [
        (shape.page, shape.counterpart) for shape in PAGES.values()
    ]
    assert [
        () if reasons == "None" else tuple(_plain(reasons).split(", "))
        for _page, _counterpart, reasons in rows
    ] == [shape.reasons for shape in PAGES.values()]


def test_every_reason_is_listed_once_and_named_where_the_table_is() -> None:
    assert get_args(CounterpartReason.__value__) == REASONS
    assert len(set(REASONS)) == len(REASONS)
    for shape in PAGES.values():
        assert set(shape.reasons) <= set(REASONS), shape
        assert "no_repository" not in shape.reasons and "not_a_page" not in shape.reasons
    section = _where_it_appears()
    for reason in REASONS:
        assert f"`{reason}`" in section, reason


# ── The route ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "query",
    [{}, {"page": ""}, {"page": "/" + "x" * MAX_PAGE_CHARS}],
    ids=["absent", "empty", "too long"],
)
def test_a_request_without_a_page_is_refused(tmp_path: Path, query: dict[str, str]) -> None:
    server._set_root_dir(tmp_path)

    answer = TestClient(server.app).get("/api/counterpart", params=query)

    assert answer.status_code == 400
    assert answer.json()["code"] == "invalid_request"


@pytest.mark.parametrize(
    "page",
    [
        "/settings",
        "/view",
        "/tree/branch/topic/%2E%2E/README.md",
        "/pull/0",
        "/pull/7/commits",
        # A stack's files are its header's Diff summary: it has no Files tab.
        "/stack/7/files",
        "/commit/6df6ba6",
        "/commit/main",
        "/" + "x" * (MAX_PAGE_CHARS - 1),
    ],
)
def test_an_address_that_is_no_page_has_no_counterpart(tmp_path: Path, page: str) -> None:
    # Told before the repository is looked for, so a folder with none answers it too.
    server._set_root_dir(tmp_path)

    answer = TestClient(server.app).get("/api/counterpart", params={"page": page})

    assert answer.status_code == 200
    assert answer.json() == {"page": page, "counterpart": None, "reason": "not_a_page"}


def test_the_route_is_a_get(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)

    answer = TestClient(server.app).post("/api/counterpart?page=/view/", json={})

    assert answer.status_code == 405


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="the checkout fixture uses a POSIX Git environment")
def test_tree_counterpart_uses_its_address_and_qualified_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    git(checkout, "remote", "set-url", "origin", CANONICAL + ".git")
    feature = git(checkout, "rev-parse", "feature")
    topic = git(checkout, "rev-parse", "topic")

    server._set_root_dir(checkout)
    browser = {"sec-fetch-site": "same-origin", "sec-fetch-dest": "empty"}
    branch = "/tree/branch/feature/"
    exact = f"/tree/rev/{feature}/"
    with TestClient(server.app) as client:
        pin = client.post("/api/source/pin", json={"oid": topic})
        assert pin.status_code == 200, pin.text

        for page, source, expected in (
            (branch + "FEATURE.md", branch, "blob/feature/FEATURE.md"),
            (exact + "FEATURE.md", exact, f"blob/{feature}/FEATURE.md"),
            (exact, exact, f"tree/{feature}"),
            ("/tree/worktree/README.md", "/tree/worktree/", "blob/topic/README.md"),
        ):
            answer = client.get(
                "/api/counterpart", params={"page": page, "_mb_source": source}, headers=browser
            )
            assert answer.status_code == 200, answer.text
            assert answer.json()["counterpart"]["url"] == f"{CANONICAL}/{expected}"

        git(checkout, "update-ref", "refs/heads/feature", topic)
        page = branch + "FEATURE.md"
        current = client.get("/api/counterpart", params={"page": page})
        assert current.json()["reason"] == "missing"
        snapshot = client.get(
            "/api/counterpart",
            params={"page": page, "_mb_source": branch, "_mb_revision": feature},
            headers=browser,
        )
        assert snapshot.json()["counterpart"]["url"] == f"{CANONICAL}/blob/feature/FEATURE.md"
        independent = client.get("/api/counterpart", params={"page": exact + "FEATURE.md"})
        assert independent.json()["counterpart"]["url"] == f"{CANONICAL}/blob/{feature}/FEATURE.md"
        assert client.get("/api/source/status").json()["pin"] == topic


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="the checkout fixture uses a POSIX Git environment")
@pytest.mark.usefixtures("keeps_origin_store")
def test_tree_counterpart_uses_the_checkout_origin_store_when_serving_from_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    git(checkout, "remote", "set-url", "origin", CANONICAL + ".git")
    git(checkout, "update-ref", "-d", "refs/remotes/origin/feature")
    source = classify_root_argument(CANONICAL, reducers=(GithubUrlReducer(),))
    assert isinstance(source, GitSource)
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setenv("METABROWSER_CACHE_RESERVE_MB", "0")
    fake_gh = install_fake_gh(tmp_path, {"auth": {"stdout": '{"hosts": {}}'}, "api": {}})
    for name, value in fake_gh.items():
        monkeypatch.setenv(name, value)
    bare = (checkout.parent / "origin.git").as_uri()
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: bare)
    asyncio.run(acquire_source(source, home=home))

    server._set_root_dir(checkout)
    with TestClient(server.app) as client:
        tags = client.get("/api/source/refs", params={"kind": "tag"})
        assert tags.json()["origin"]["state"] == "ready", tags.text
        page = "/tree/remote/origin%2Ffeature/FEATURE.md"
        answer = client.get("/api/counterpart", params={"page": page})
        assert answer.status_code == 200, answer.text
        assert answer.json()["counterpart"]["url"] == f"{CANONICAL}/blob/feature/FEATURE.md"


# ── The URLs, which the GitHub plugin builds ────────────────────────


def _selection(url: str) -> RepositorySelection:
    classified = classify_root_argument(url, reducers=(GithubUrlReducer(),))
    assert isinstance(classified, GitSource), classified
    assert classified.normalized == CANONICAL
    assert classified.selection is not None
    return classified.selection


def test_a_file_anchor_is_the_one_a_pull_request_file_resolves_by() -> None:
    assert file_anchor(b"README.md") == FileAnchor(README_DIGEST)
    for path in ("README.md", "docs/雪 notes.md"):
        assert file_anchor(path.encode()).digest == path_digest(path)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            f"{CANONICAL}/commit/{COMMIT}#diff-{README_DIGEST}",
            RepositorySelection(kind="commit", commit=COMMIT, pull_file=FileAnchor(README_DIGEST)),
        ),
        (
            f"{CANONICAL}/commit/{COMMIT}#diff-{README_DIGEST}R3",
            RepositorySelection(
                kind="commit", commit=COMMIT, pull_file=FileAnchor(README_DIGEST, "R3")
            ),
        ),
        (f"{CANONICAL}/commit/{COMMIT}#L3", RepositorySelection(kind="commit", commit=COMMIT)),
    ],
    ids=["file", "file line", "other fragment"],
)
def test_a_commit_page_anchors_a_file_as_a_changes_tab_does(
    url: str, expected: RepositorySelection
) -> None:
    selection = _selection(url)

    assert selection == expected
    again = GithubUrlReducer().web_url(CANONICAL, expected)
    assert again is not None
    assert _selection(again) == expected


def test_a_pull_request_commit_keeps_no_anchor() -> None:
    url = f"{CANONICAL}/pull/12/commits/abcdef0#diff-{README_DIGEST}"

    selection = _selection(url)

    assert selection == RepositorySelection(kind="commit", commit="abcdef0", pull_request=12)
    assert GithubUrlReducer().web_url(CANONICAL, selection) == (
        f"{CANONICAL}/pull/12/commits/abcdef0"
    )


def test_the_list_of_pull_requests_is_beside_the_repository() -> None:
    assert pulls_url(repository_url("octo", "demo")) == f"{CANONICAL}/pulls"
    assert pulls_url("https://example.com/octo/demo") is None


def test_a_stack_is_its_own_page_beside_the_repository() -> None:
    """The whole stack, not its top member: GitHub's ``stack/<n>`` draws every member."""

    assert stack_url(repository_url("octo", "demo"), 70) == f"{CANONICAL}/stack/70"
    assert stack_url("https://example.com/octo/demo", 70) is None


def _context(host: str, owner: str = "octo", name: str = "demo") -> RepositoryContext:
    return RepositoryContext(
        branch="main",
        branch_on_origin=True,
        host=host,
        name=name,
        owner=owner,
        revision=COMMIT,
        served_prefix="",
    )


def test_the_route_reaches_github_through_its_provider() -> None:
    """``counterpart.py`` names no provider: the host comes from ``cache/providers.py``."""

    source = (Path(__file__).resolve().parents[1] / "src/metabrowser/counterpart.py").read_text(
        encoding="utf-8"
    )
    assert "metabrowser.builtin_plugins" not in source
    hosted = counterpart_host_for(_context("github.com", "Octo", "Demo"))
    assert hosted is not None
    host, clone_url = hosted
    assert (host.provider, host.label, clone_url) == ("github", "View on GitHub", CANONICAL)
    assert host.pulls_url(clone_url) == f"{CANONICAL}/pulls"
    assert host.stack_url(clone_url, 70) == f"{CANONICAL}/stack/70"
    assert host.file_anchor(b"README.md") == FileAnchor(README_DIGEST)
    selection = RepositorySelection(kind="tree", ref_and_path=(COMMIT.encode(), b"docs"))
    assert host.web_url(clone_url, selection) == f"{CANONICAL}/tree/{COMMIT}/docs"
    assert counterpart_host_for(_context("gitlab.com")) is None


def test_the_root_disclosure_reuses_the_shared_link_menu_rows() -> None:
    static = DESIGN_SYSTEM.parents[1] / "src" / "metabrowser" / "static"
    app = (static / "app.js").read_text(encoding="utf-8")
    initializer = app.split("function initRootDetails() {", 1)[1].split("\n}", 1)[0]

    assert "window.metabrowser.externalLinkMenuItems(" in initializer


def test_the_button_is_one_menu_button_and_the_corner_follows_the_page() -> None:
    """``tests/dom/counterpart-session.js`` over the production SDK: the app's hooks, the
    menu's keyboard and pointer, Copy Link and its status line, and what a corner asks the
    server and keeps."""

    told = run_session("counterpart-session.js")
    markup = told["markup"]
    group, menu, status = markup["children"]
    # Copy Link's result is announced: a polite live region, empty until a copy.
    assert (status["class"], status["role"], status.get("children")) == (
        "counterpart-status",
        "status",
        None,
    )
    link, chevron = group["children"]
    assert markup["data-view-on-github"] == ""
    assert (link["tag"], link["data-web-view"], link["target"], link["rel"]) == (
        "a",
        "open",
        "_blank",
        "noopener",
    )
    assert (chevron["aria-haspopup"], chevron["aria-expanded"]) == ("menu", "false")
    destination, copy, external = menu["children"]
    assert (menu["role"], menu.get("hidden")) == ("menu", True)
    assert destination["children"] == [link["href"]]
    assert copy["aria-describedby"] == external["aria-describedby"] == destination["id"]
    assert (copy["role"], external["role"]) == ("menuitem", "menuitem")
    assert (external["data-web-view"], external["target"], external["rel"]) == (
        "external",
        "_blank",
        "noopener",
    )
    assert external["href"] == link["href"]
    # The design system states the app's contract as the markup is (#586's review).
    section = DESIGN_SYSTEM.read_text(encoding="utf-8")
    for hook, element in (("open", link), ("external", external)):
        stated = (
            f'`<a data-web-view="{hook}" href="…" '
            f'target="{element["target"]}" rel="{element["rel"]}">`'
        )
        assert stated in " ".join(section.split()), stated
    # The menu holds a listener on the document only while it is open.
    for step in told["menu"]:
        assert step["outsideListeners"] == (1 if step["menu"] == "open" else 0), step
    # Escape reaches the document, where the shell's menu closing takes it and closes the
    # menu, focus back on the chevron (docs/design-system.md, "Every Menu Closes Alike").
    escapes = [step for step in told["menu"] if step["step"] == "Escape"]
    assert escapes and all(
        step["prevented"]
        and not step["stopped"]
        and step["menu"] == "closed"
        and step["focus"] == "the chevron"
        for step in escapes
    )
    tips = [(step.get("tip"), step.get("tipAfter")) for step in told["copy"][:3]]
    assert tips == [
        ("Link copied", "Copy Link or Open in Browser"),
        ("Copy failed", "Copy Link or Open in Browser"),
        ("Copy failed", "Copy Link or Open in Browser"),
    ]
    # The status line shows the result for the confirmation's time, a later copy's its own.
    assert [(step["status"], step["statusAfter"]) for step in told["copy"][:3]] == [
        (["Link copied", "copied"], ["", None]),
        (["Copy failed", "failed"], ["", None]),
        (["Copy failed", "failed"], ["", None]),
    ]
    assert told["copy"][3]["statusBetween"] == ["Link copied", "copied"]
    # Focus that leaves for a frame closes the menu, which sends the document no press.
    closes = {step["step"]: step["menu"] for step in told["menu"]}
    assert (closes["focus into a frame"], closes["focus to nothing"]) == ("closed", "open")
    mount = {step["step"]: step for step in told["mount"]}
    assert mount["the same page again"]["asked"] == []
    assert mount["a page with none"]["corner"] == "empty"
    assert mount["the first answer lands late"]["corner"].endswith("/pull/7/files")
    assert mount["an answer whose address is a script"]["corner"] == "empty"
    assert mount["another provider's answer"]["hook"] == "data-view-on-gitlab"
    assert mount["a page with a space and a hash"]["asked"] == [
        "/api/counterpart?page=%2Fview%2Fa%20b%23c.md"
    ]
    # A page answered before comes with its header (review A4 on #595), and is asked again.
    redrawn = mount["a new corner for a page answered before"]
    assert redrawn["drawnBeforeTheAnswer"] == redrawn["corner"] and redrawn["sameButton"]
    assert len(redrawn["asked"]) == 1
    changed = mount["a page whose answer changed since"]
    assert changed["drawnBeforeTheAnswer"] != changed["corner"]
    # A page asked for as it starts loading is asked once, and its answer, once in hand,
    # comes with the header.
    came = mount["a page whose answer came before its header"]
    assert came["drawnBeforeTheAnswer"] == came["corner"] and len(came["asked"]) == 1
    assert len(mount["a page whose answer is in flight when its header is drawn"]["asked"]) == 1
