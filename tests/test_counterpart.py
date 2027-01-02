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
    activity_url,
    contributors_url,
    file_anchor,
    issues_url,
    pulls_url,
    pulse_url,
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
        "/pull/7/commits/nope",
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
    bare_path = checkout.parent / "origin.git"
    # Create a tag-only commit in origin.git that is not on any refs/remotes/origin/* branch.
    orphan = git(
        bare_path,
        "commit-tree",
        git(bare_path, "rev-parse", "refs/heads/feature^{tree}"),
        "-m",
        "origin tag-only commit",
    )
    git(bare_path, "update-ref", "refs/tags/origin-only", orphan)
    bare = bare_path.as_uri()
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
        commit_answer = client.get(
            "/api/counterpart",
            params={
                "page": f"/commit/{orphan}",
                "_mb_source": f"/tree/rev/{orphan}/",
                "_mb_revision": orphan,
            },
        )
        assert commit_answer.status_code == 200, commit_answer.text
        assert commit_answer.json()["counterpart"]["url"] == f"{CANONICAL}/commit/{orphan}"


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


def test_the_contributors_graph_is_under_graphs_contributors() -> None:
    assert contributors_url(repository_url("octo", "demo")) == f"{CANONICAL}/graphs/contributors"
    assert contributors_url("https://example.com/octo/demo") is None


def test_the_pulse_and_activity_pages_map_to_pulse_and_activity() -> None:
    assert pulse_url(repository_url("octo", "demo")) == f"{CANONICAL}/pulse"
    assert pulse_url("https://example.com/octo/demo") is None
    assert activity_url(repository_url("octo", "demo")) == f"{CANONICAL}/activity"
    assert activity_url("https://example.com/octo/demo") is None


def test_contributors_view_counterpart_maps_only_at_github_repo_root(tmp_path: Path) -> None:
    """``view=contributors`` maps ``/view/`` at a GitHub repo root to ``/graphs/contributors``,
    leaving subfolders, served subfolder prefixes, and non-GitHub repos untouched."""
    import os
    import subprocess

    def _git(cwd: Path, *args: str) -> None:
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Alice",
            "GIT_AUTHOR_EMAIL": "alice@example.com",
            "GIT_COMMITTER_NAME": "Alice",
            "GIT_COMMITTER_EMAIL": "alice@example.com",
            "GIT_AUTHOR_DATE": "2026-08-01T12:00:00Z",
            "GIT_COMMITTER_DATE": "2026-08-01T12:00:00Z",
        }
        subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env)

    # GitHub checkout with an origin-matching commit and a tracked subfolder.
    gh_repo = tmp_path / "gh-repo"
    (gh_repo / "src").mkdir(parents=True)
    (gh_repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    (gh_repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(gh_repo, "init", "-q", "--initial-branch=trunk", ".")
    _git(gh_repo, "remote", "add", "origin", "https://github.com/octo/demo.git")
    _git(gh_repo, "add", "-A")
    _git(gh_repo, "commit", "-q", "-m", "initial")
    head_sha = subprocess.run(
        ["git", "-C", str(gh_repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _git(gh_repo, "update-ref", "refs/remotes/origin/trunk", head_sha)
    _git(gh_repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")

    server._set_root_dir(gh_repo)
    client = TestClient(server.app)

    root_contrib = client.get("/api/counterpart", params={"page": "/view/", "view": "contributors"})
    assert root_contrib.status_code == 200
    assert root_contrib.json() == {
        "page": "/view/",
        "counterpart": {
            "provider": "github",
            "label": "View on GitHub",
            "url": f"{CANONICAL}/graphs/contributors",
        },
        "reason": None,
    }

    root_default = client.get("/api/counterpart", params={"page": "/view/"})
    assert root_default.status_code == 200
    assert root_default.json()["counterpart"]["url"] == CANONICAL

    root_pulse = client.get("/api/counterpart", params={"page": "/view/", "view": "pulse"})
    assert root_pulse.status_code == 200
    assert root_pulse.json() == {
        "page": "/view/",
        "counterpart": {
            "provider": "github",
            "label": "View on GitHub",
            "url": f"{CANONICAL}/pulse",
        },
        "reason": None,
    }

    sub_pulse = client.get("/api/counterpart", params={"page": "/view/src/", "view": "pulse"})
    assert sub_pulse.status_code == 200
    assert sub_pulse.json()["counterpart"]["url"] == f"{CANONICAL}/tree/trunk/src"

    root_activity = client.get("/api/counterpart", params={"page": "/view/", "view": "activity"})
    assert root_activity.status_code == 200
    assert root_activity.json() == {
        "page": "/view/",
        "counterpart": {
            "provider": "github",
            "label": "View on GitHub",
            "url": f"{CANONICAL}/activity",
        },
        "reason": None,
    }

    sub_activity = client.get("/api/counterpart", params={"page": "/view/src/", "view": "activity"})
    assert sub_activity.status_code == 200
    assert sub_activity.json()["counterpart"]["url"] == f"{CANONICAL}/tree/trunk/src"

    sub_contrib = client.get(
        "/api/counterpart", params={"page": "/view/src/", "view": "contributors"}
    )
    assert sub_contrib.status_code == 200
    assert sub_contrib.json()["counterpart"]["url"] == f"{CANONICAL}/tree/trunk/src"

    # Served subfolder inside a GitHub checkout has non-empty served_prefix -> never graphs/contributors.
    server._set_root_dir(gh_repo / "src")
    served_sub = client.get("/api/counterpart", params={"page": "/view/", "view": "contributors"})
    assert served_sub.status_code == 200
    assert served_sub.json()["counterpart"]["url"] == f"{CANONICAL}/tree/trunk/src"

    # Local-only Git repo (non-GitHub) -> no_repository.
    local_repo = tmp_path / "local-repo"
    local_repo.mkdir()
    (local_repo / "README.md").write_text("# Local\n", encoding="utf-8")
    _git(local_repo, "init", "-q", "--initial-branch=main", ".")
    _git(local_repo, "add", "-A")
    _git(local_repo, "commit", "-q", "-m", "local init")
    server._set_root_dir(local_repo)
    local_ans = client.get("/api/counterpart", params={"page": "/view/", "view": "contributors"})
    assert local_ans.status_code == 200
    assert local_ans.json() == {"page": "/view/", "counterpart": None, "reason": "no_repository"}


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
    assert host.contributors_url(clone_url) == f"{CANONICAL}/graphs/contributors"
    assert host.pulse_url(clone_url) == f"{CANONICAL}/pulse"
    assert host.activity_url(clone_url) == f"{CANONICAL}/activity"
    assert host.file_anchor(b"README.md") == FileAnchor(README_DIGEST)
    selection = RepositorySelection(kind="folder", ref_and_path=(COMMIT.encode(), b"docs"))
    assert host.web_url(clone_url, selection) == f"{CANONICAL}/tree/{COMMIT}/docs"
    assert counterpart_host_for(_context("gitlab.com")) is None


def test_the_root_disclosure_reuses_the_shared_link_menu_rows() -> None:
    static = DESIGN_SYSTEM.parents[1] / "src" / "metabrowser" / "static"
    app = (static / "app.js").read_text(encoding="utf-8")
    initializer = app.split("function initRootDetails() {", 1)[1].split("\n}", 1)[0]

    assert "window.metabrowser.externalLinkMenuItems(" in initializer


def test_the_button_is_one_menu_button_and_the_slot_follows_the_page() -> None:
    """``tests/dom/counterpart-session.js`` over the production SDK: the app's hooks, the
    menu's keyboard and pointer, Copy Link and its status line, and what a slot asks the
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
    dest_children = destination["children"]
    assert "".join(c for c in dest_children if isinstance(c, str)) == link["href"]
    wbrs = [c for c in dest_children if not isinstance(c, str)]
    assert wbrs and all(c == {"tag": "wbr", "class": ""} for c in wbrs)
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
    assert mount["a page with none"]["slot"] == "empty"
    assert mount["the first answer lands late"]["slot"].endswith("/pull/7/files")
    assert mount["an answer whose address is a script"]["slot"] == "empty"
    assert mount["another provider's answer"]["hook"] == "data-view-on-gitlab"
    assert mount["a page with a space and a hash"]["asked"] == [
        "/api/counterpart?page=%2Fview%2Fa%20b%23c.md"
    ]
    # A page answered before at the same revision serves from cache with zero fetches.
    redrawn = mount["a new slot for a page answered before"]
    assert redrawn["drawnBeforeTheAnswer"] == redrawn["slot"] and redrawn["sameButton"]
    assert redrawn["asked"] == []
    # A revision change or explicit cache invalidation draws stale-while-revalidate and updates.
    changed = mount["a page whose answer changed since"]
    assert changed["drawnBeforeTheAnswer"] != changed["slot"]
    assert len(changed["asked"]) == 1
    invalidated = mount["after invalidateCounterpartCache()"]
    assert invalidated["drawnBeforeTheAnswer"] == changed["slot"]
    assert invalidated["slot"] != changed["slot"]
    assert len(invalidated["asked"]) == 1
    revalidated_null = mount["revalidating a cached null working-tree view path"]
    assert len(revalidated_null["asked"]) == 1
    assert revalidated_null["slot"].endswith("/notes.txt")
    # A page asked for as it starts loading is asked once, and its answer, once in hand,
    # comes with the header.
    came = mount["a page whose answer came before its header"]
    assert came["drawnBeforeTheAnswer"] == came["slot"] and len(came["asked"]) == 1
    assert len(mount["a page whose answer is in flight when its header is drawn"]["asked"]) == 1


def test_issues_list_counterpart_maps_to_github_issues() -> None:
    assert issues_url(CANONICAL) == f"{CANONICAL}/issues"
    assert issues_url("https://example.com/octo/demo") is None
    host = counterpart_host_for(
        RepositoryContext(
            host="github.com",
            owner="octo",
            name="demo",
            revision=COMMIT,
            branch="main",
            branch_on_origin=True,
            served_prefix="",
        )
    )
    assert host is not None
    provider, clone_url = host
    assert provider.issues_url(clone_url) == f"{CANONICAL}/issues"


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="the checkout fixture uses a POSIX Git environment")
def test_counterpart_server_cache_invalidation_and_mutable_worktree_bypass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser import counterpart as counterpart_mod
    from metabrowser.git.process import run_git_at as real_run_git_at

    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    git(checkout, "remote", "set-url", "origin", CANONICAL + ".git")
    server._set_root_dir(checkout)

    git_calls = 0

    async def counting_run_git_at(*args: object, **kwargs: object) -> bytes:
        nonlocal git_calls
        git_calls += 1
        return await real_run_git_at(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(counterpart_mod, "run_git_at", counting_run_git_at)

    with TestClient(server.app) as client:
        # 1. Positive counterpart hit skips Git subprocesses on repeat.
        first = client.get("/api/counterpart", params={"page": "/view/README.md"})
        assert first.status_code == 200
        assert first.json()["counterpart"]["url"] == f"{CANONICAL}/blob/topic/README.md"
        calls_after_first = git_calls
        assert calls_after_first > 0

        second = client.get("/api/counterpart", params={"page": "/view/README.md"})
        assert second.status_code == 200
        assert second.json() == first.json()
        assert git_calls == calls_after_first, "cache hit must skip Git subprocesses"

        # 2. Updating refs/remotes/origin/* invalidates via ref_state().
        new_file = checkout / "NEW_PUSHED.md"
        new_file.write_text("# New\n", encoding="utf-8")
        git(checkout, "add", "NEW_PUSHED.md")
        git(checkout, "commit", "-m", "add new file locally")
        unpushed = client.get("/api/counterpart", params={"page": "/view/NEW_PUSHED.md"})
        assert unpushed.status_code == 200
        assert unpushed.json()["reason"] == "not_on_origin"

        local_head = git(checkout, "rev-parse", "HEAD")
        git(checkout, "update-ref", "refs/remotes/origin/topic", local_head)
        pushed = client.get("/api/counterpart", params={"page": "/view/NEW_PUSHED.md"})
        assert pushed.status_code == 200
        assert pushed.json()["counterpart"]["url"] == f"{CANONICAL}/blob/topic/NEW_PUSHED.md"

        # 3. Mutable working-tree negative answers (missing -> untracked -> uncommitted)
        #    are never stale-cached when HEAD/refs do not move.
        draft = checkout / "DRAFT.md"
        missing_ans = client.get("/api/counterpart", params={"page": "/view/DRAFT.md"})
        assert missing_ans.json()["reason"] == "missing"

        draft.write_text("draft\n", encoding="utf-8")
        untracked_ans = client.get("/api/counterpart", params={"page": "/view/DRAFT.md"})
        assert untracked_ans.json()["reason"] == "untracked"

        git(checkout, "add", "DRAFT.md")
        staged_ans = client.get("/api/counterpart", params={"page": "/view/DRAFT.md"})
        assert staged_ans.json()["reason"] == "uncommitted"

        # 4. Root swap clears the server cache via register_root_callback.
        assert len(counterpart_mod._COUNTERPART_CACHE) > 0
        other_root = tmp_path / "other"
        other_root.mkdir()
        server._set_root_dir(other_root)
        assert len(counterpart_mod._COUNTERPART_CACHE) == 0


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="the checkout fixture uses a POSIX Git environment")
def test_counterpart_single_flight_coalesces_and_shields_from_caller_cancellation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser import counterpart as counterpart_mod

    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    git(checkout, "remote", "set-url", "origin", CANONICAL + ".git")
    server._set_root_dir(checkout)

    resolve_calls = 0
    real_resolve = counterpart_mod._resolve_counterpart

    async def exercise() -> None:
        nonlocal resolve_calls
        entered = asyncio.Event()
        release = asyncio.Event()

        async def gated_resolve(
            *args: object, **kwargs: object
        ) -> counterpart_mod.CounterpartAnswer:
            nonlocal resolve_calls
            resolve_calls += 1
            entered.set()
            await release.wait()
            return await real_resolve(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(counterpart_mod, "_resolve_counterpart", gated_resolve)

        t1 = asyncio.create_task(counterpart_mod.page_counterpart("/view/README.md", None))
        await entered.wait()
        t2 = asyncio.create_task(counterpart_mod.page_counterpart("/view/README.md", None))
        await asyncio.sleep(0)
        assert resolve_calls == 1, "concurrent callers must share one single-flight task"

        # Cancelling the first caller must NOT abort the shared flight for the second caller.
        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1
        release.set()
        answer = await t2
        assert answer["counterpart"] is not None
        assert answer["counterpart"]["url"] == f"{CANONICAL}/blob/topic/README.md"
        assert resolve_calls == 1
        assert len(counterpart_mod._COUNTERPART_INFLIGHT) == 0

    asyncio.run(exercise())


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="the checkout fixture uses a POSIX Git environment")
def test_counterpart_cache_keys_on_tree_and_guards_pre_await_root_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser import counterpart as counterpart_mod
    from metabrowser.view_routes import TreeRoute, TreeSource

    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    git(checkout, "remote", "set-url", "origin", CANONICAL + ".git")
    server._set_root_dir(checkout)

    async def exercise() -> None:
        # 1. Explicit TreeRoute arguments must produce distinct cache keys even for identical page strings.
        tree_a = TreeRoute(source=TreeSource(kind="worktree"), path=(b"README.md",))
        tree_b = TreeRoute(source=TreeSource(kind="worktree"), path=(b"docs", b"guide.md"))
        ans_a = await counterpart_mod.page_counterpart("/view/alias", None, tree=tree_a)
        ans_b = await counterpart_mod.page_counterpart("/view/alias", None, tree=tree_b)
        assert ans_a["counterpart"] is not None
        assert ans_a["counterpart"]["url"].endswith("/README.md")
        assert ans_b["counterpart"] is None or not ans_b["counterpart"]["url"].endswith(
            "/README.md"
        )

        # 2. A root swap during `await _served_repository(...)` must NOT write stale entries into the cache.
        counterpart_mod.clear_counterpart_cache()
        real_served = counterpart_mod._served_repository

        async def swapped_served(*args: object, **kwargs: object) -> object:
            repo = await real_served(*args, **kwargs)  # type: ignore[arg-type]
            counterpart_mod.clear_counterpart_cache()
            return repo

        monkeypatch.setattr(counterpart_mod, "_served_repository", swapped_served)
        ans_swapped = await counterpart_mod.page_counterpart("/view/README.md", None)
        assert ans_swapped["counterpart"] is not None
        assert len(counterpart_mod._COUNTERPART_CACHE) == 0

    asyncio.run(exercise())
