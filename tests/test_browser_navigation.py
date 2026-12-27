"""Behavioral contracts for canonical browser navigation."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.cli.app import create_cli
from metabrowser.view_routes import (
    decode_safe_view_path,
    format_commit_href,
    format_inventory_view_href,
    format_view_href,
)
from tests.held_port import listener_on
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTE_SHIM = Path(__file__).resolve().parent / "dom" / "navigation-route-behavior.js"
runner = CliRunner()
_cli: Any = create_cli()


def test_navigation_target_url_codec() -> None:
    """The strict route module safely round-trips one canonical URL shape."""

    require_node()

    result = subprocess.run(
        ["node", str(ROUTE_SHIM), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, (
        "navigation route behavioral shim failed:\n"
        f"stdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )


def test_application_has_no_hash_as_file_router() -> None:
    source = server.STATIC_DIR.joinpath("app.js").read_text()

    for removed in (
        "parseHashRoute",
        "splitHashRoute",
        "commitRoute",
        'addEventListener("hashchange"',
        "skipHistory",
    ):
        assert removed not in source
    assert "MetabrowserNavigationRoute.createController" in source
    assert "navigationController.canonicalizePath" in source
    assert 'new CustomEvent("metabrowser:navigation-fragment"' in source


def test_direct_view_routes_serve_the_shell_for_safe_targets(tmp_path: Path) -> None:
    """Root, files, missing paths, and either folder form can be refreshed."""

    folder = tmp_path / "nested folder"
    folder.mkdir()
    (folder / "雪 #1.md").write_text("# Snow")
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    for route in (
        "/view/",
        "/view/nested%20folder",
        "/view/nested%20folder/",
        "/view/nested%20folder/%E9%9B%AA%20%231.md",
        "/view/percent%252Fname.md",
        "/view/not-yet-created.md",
    ):
        response = client.get(route)
        assert response.status_code == 200, route
        assert f"<title>{tmp_path.name} \u2022 Metabrowser</title>" in response.text
        assert "/static/navigation.js?v=" in response.text


@pytest.mark.parametrize(
    "route",
    [
        "/view/%2E%2E/secret.md",
        "/view/a%2Fb.md",
        "/view/a%00b.md",
        "/view/a%2.md",
        "/view/docs//a.md",
    ],
)
def test_direct_view_routes_reject_malformed_or_unsafe_encodings(
    tmp_path: Path, route: str
) -> None:
    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get(route)
    assert response.status_code == 400


@pytest.mark.skipif(os.name == "nt", reason="POSIX filenames retain undecodable bytes")
def test_view_routes_round_trip_an_undecodable_posix_filename(tmp_path: Path) -> None:
    """The shell route and both formatters cover every inventory identity."""

    native = os.fsdecode(b"a\xffb.md")

    assert format_view_href(native) == "/view/a%FFb.md"
    assert format_inventory_view_href("a%FFb.md") == "/view/a%FFb.md"
    assert format_inventory_view_href("a%25FFb.md") == "/view/a%25FFb.md"
    assert decode_safe_view_path(b"/view/a%FFb.md") == native

    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get("/view/a%FFb.md")
    assert response.status_code == 200
    assert f"<title>{tmp_path.name} \u2022 Metabrowser</title>" in response.text


@pytest.mark.skipif(os.name == "nt", reason="a Windows name cannot hold a backslash")
def test_view_routes_round_trip_a_posix_backslash_filename(tmp_path: Path) -> None:
    """A backslash is an ordinary POSIX filename byte, escaped `%5C` in the inventory.

    The route carries it so the codec stays total over the inventory. It is one
    segment's byte, never a separator, so `..\\` cannot climb out of the root.
    """

    (tmp_path / "a\\b.md").write_text("x")
    assert format_view_href("a\\b.md") == "/view/a%5Cb.md"
    assert format_inventory_view_href("a%5Cb.md") == "/view/a%5Cb.md"
    assert format_inventory_view_href("a%255Cb.md") == "/view/a%255Cb.md"
    assert decode_safe_view_path(b"/view/a%5Cb.md") == "a\\b.md"
    assert decode_safe_view_path(b"/view/..%5C..%5Csecret.md") == "..\\..\\secret.md"
    assert decode_safe_view_path(b"/view/a\\b.md") is None
    with pytest.raises(ValueError):
        format_commit_href("main", "a\\b.md")

    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get("/view/a%5Cb.md")
    assert response.status_code == 200
    assert f"<title>{tmp_path.name} \u2022 Metabrowser</title>" in response.text


def test_direct_view_route_rejects_symlinks_outside_root(tmp_path: Path) -> None:
    served = tmp_path / "served"
    served.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("secret")
    (served / "linked.md").symlink_to(outside)
    server._set_root_dir(served)
    response = TestClient(server.app).get("/view/linked.md")
    assert response.status_code == 400


def test_unprefixed_repository_paths_do_not_become_shell_routes(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Read me")
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    assert client.get("/README.md").status_code == 404
    root_redirect = client.get("/view", follow_redirects=False)
    assert root_redirect.status_code == 307
    assert root_redirect.headers["location"].endswith("/view/")


def test_bare_origin_redirects_to_the_canonical_served_root(tmp_path: Path) -> None:
    """The origin is not a second landing URL that renders an empty preview."""

    (tmp_path / "README.md").write_text("# Read me")
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "/view/"
    followed = client.get("/")
    assert followed.status_code == 200
    assert f"<title>{tmp_path.name} \u2022 Metabrowser</title>" in followed.text


def test_header_root_link_uses_the_canonical_view_route(tmp_path: Path) -> None:
    """Going home must select the served root, not the bare origin."""

    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get("/view/")
    assert '<a href="/view/" class="header-path"' in response.text
    assert '<a href="/" class="header-path"' not in response.text


def test_header_root_link_is_named_home_and_the_folder(tmp_path: Path) -> None:
    """The folder's name is called "Home:" and the name it shows.

    app.js keeps a plain activation of the name in the page and shows the folder's home
    view as a fresh load of `/view/` does (tests/dom/preview-pane-state-session.js,
    `goingHome`; docs/design-system.md, "Home"). The link is labelled by a hidden "Home:"
    and by its own content, so the name a reader sees, a mirror's ref and commit with it,
    is always in the name a screen reader hears; the server writes both before any script
    runs. ``tests/test_folder_home_chrome.py`` reads the name Chrome computes. The header
    anchors the `0` key's badge, which sits beside the name because the name clips.
    """

    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get("/view/")
    anchor = response.text[response.text.index('class="header-path"') :]
    anchor = anchor[: anchor.index(">")]
    assert 'id="header-home"' in anchor
    assert 'aria-labelledby="header-home-label header-home-name"' in anchor
    assert "aria-label=" not in anchor
    assert "aria-describedby=" not in anchor
    assert '<span id="header-home-label" hidden>Home:</span>' in response.text
    assert '<header class="app-header" data-kbd-badge-anchor>' in response.text
    assert "Go home" not in response.text


def test_header_shows_the_root_folder_name_and_keeps_the_whole_path(tmp_path: Path) -> None:
    """The navigation column spends its width on the name, not the path.

    The directories above the served root are the same on every row of
    every view, and the column is the narrowest in the app. Nothing is
    lost: ``data-served-root`` is both what the file header reads back to
    draw the root's address — so the two headers cannot disagree about the
    root — and what the repository details show.

    The heading carries no tooltip attribute of its own, deliberately. It
    has a richer tooltip in app.js, and an element announcing through two
    mechanisms is what the one-tooltip rule exists to prevent.
    """

    root = (tmp_path / "wrk" / "foo").resolve()
    root.mkdir(parents=True)
    server._set_root_dir(root)
    response = TestClient(server.app).get("/view/")
    assert '<span class="path-base">foo</span>' in response.text
    assert '<span class="path-dir">' not in response.text
    assert f'data-served-root="{root}"' in response.text
    # One tooltip mechanism on this element, and it is app.js's own.
    header_anchor = response.text[response.text.index('class="header-path"') :]
    header_anchor = header_anchor[: header_anchor.index(">")]
    assert "data-tip-text=" not in header_anchor
    assert "title=" not in header_anchor


def test_settings_menu_trigger_has_an_accessible_name_without_a_tooltip(
    tmp_path: Path,
) -> None:
    """The menu title makes a second product-name tooltip redundant."""

    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get("/view/")

    settings_button = response.text[response.text.index('id="settings-btn"') :]
    settings_button = settings_button[: settings_button.index(">")]
    assert 'aria-haspopup="true"' in settings_button
    assert 'aria-label="Metabrowser menu"' in settings_button
    assert "data-tip-text=" not in settings_button
    assert "title=" not in settings_button


def test_serve_cli_emits_segment_encoded_direct_view_url(tmp_path: Path) -> None:
    target = tmp_path / "docs" / "雪 #1%.md"
    target.parent.mkdir()
    target.write_text("# Snow")

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_class,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(
            _cli,
            ["serve", str(tmp_path), "--path", "docs/雪 #1%.md", "--no-open"],
        )

    assert result.exit_code == 0, result.exception
    assert "http://127.0.0.1:8411/view/docs/%E9%9B%AA%20%231%25.md" in result.output
    server_class.assert_called_once()


def test_startup_urls_do_not_land_on_a_redirect(tmp_path: Path) -> None:
    """Readiness probes retry a redirect, so no startup URL may point at one.

    ``wait_for_http_ok_then`` opens the browser only on 2xx and gives up only on
    4xx, so a startup URL that redirects would poll until it times out.
    """

    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    for logical_path in ("", "docs/guide.md"):
        route = format_view_href(logical_path)
        assert client.get(route, follow_redirects=False).status_code == 200, route


def test_serve_cli_emits_the_canonical_root_url_without_a_selected_path(
    tmp_path: Path,
) -> None:
    """A bare startup prints `/view/` rather than the redirecting origin."""

    (tmp_path / "README.md").write_text("# Read me")

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_class,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_cli, ["serve", str(tmp_path), "--no-open"])

    assert result.exit_code == 0, result.exception
    # The URL is read as a token rather than by what follows it: a checkout
    # appends a build marker after it, and the claim here is about the URL
    # ending at /view/ rather than about it ending the line.
    serving = next(line for line in result.output.splitlines() if " at http" in line)
    url = serving.split(" at ", 1)[1].split()[0]
    assert url == "http://127.0.0.1:8411/view/"
    server_class.assert_called_once()


def test_a_root_under_the_home_directory_is_shown_with_a_tilde(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The prefix is identical on every page, so every character it spends is
    width taken from the part of the address that changes.

    A shortening and not a rewrite: it happens only where it is a fact, and
    falls through to the absolute path everywhere else.
    """

    home = (tmp_path / "home" / "someone").resolve()
    (home / "wrk" / "project").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))

    server._set_root_dir(home / "wrk" / "project")
    assert server._display_root_str() == str(Path("~") / "wrk" / "project")
    # The absolute root is still what the API reports and paths resolve on.
    assert server._served_root_str() == str(home / "wrk" / "project")

    server._set_root_dir(home)
    assert server._display_root_str() == "~"

    outside = (tmp_path / "elsewhere").resolve()
    outside.mkdir()
    server._set_root_dir(outside)
    assert server._display_root_str() == str(outside)


def test_the_header_prefix_gives_way_from_its_start_and_reads_at_row_weight() -> None:
    """Two properties of the root's address, both about what survives.

    It truncates from the START, because the end of a path is the half that
    says where you are and the beginning is the same on every page. And it is
    at the weight of the crumbs after it, because one address at two weights
    reads as two things. The root's crumb and, on the root's own page, the
    dimmed directory that holds the root are one rule, so both hold.
    """

    css = (Path(server.STATIC_DIR) / "styles.css").read_text()
    start = css.index(".file-header-root,\n.folder-breadcrumb .folder-crumb-root {")
    block = css[start : css.index("}", start)]
    assert "direction: rtl" in block
    assert "text-overflow: ellipsis" in block
    assert "font-weight" not in block, (
        "the address inherits the container's weight rather than setting its own"
    )
