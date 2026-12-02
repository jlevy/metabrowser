"""The link card on a real served page, in a real Chrome.

What a card says, when a rest asks for it, and which rests show none run browserlessly on
the exact module and app.js's own tooltip (``tests/dom/link-previews-session.js``, the
``shell.link-previews`` parity row). What only a browser can tell is held here, through
Chrome's own pointer and keys on a document the server renders: that the card comes up
after its appear delay, plus the metadata read for a file, placed on its link and
holding still while the pointer moves within it, that it says what the link opens from the
data the page reads, a pull request's title once its catalog holds it though a rest came
first, and an outside link's where it goes, and that focus and a pointer that leaves show
none (docs/design-system.md, "Tooltips on Links").

So this serves a checkout of the GitHub stand-in, whose ``origin`` names
``github.com/octo/demo``, with a fake ``gh`` whose catalog holds pull request 8, and a
document linking a file with its author's title, a folder, pull request 8 twice (once by
its title), the checkout's head commit, the list of pull requests, and a page on another
site, then, past a screenful of words, the file again, whose card has no room below it,
beside the README, which the pointer reaches last, straight from the file's link while the
file's card is up, and whose own card must then show (the shell's bug H1, fixed).
``tests/dom/link-card-chrome.mjs`` rests Chrome's pointer on each link.

On both, the card's own code loads only at the page's first rest on a link, and that rest
still shows its card, in the window every rest's comes in moved by the load; a second test
serves a plain folder with no GitHub identity and checks a file's metadata, the outside
destination, the shared icon for a GitHub issue, and that no resolver is asked for
(docs/design-system.md, "Tooltips on Links", on every page).

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``). The test owns
everything it starts: the server stops when its stdin closes, and the measuring Node
process leads a process group of its own, which Chrome joins, so a run stopped at its
bound stops all of it (tests/process_group.py).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.github_pull_fixture import (
    CANONICAL,
    Origin,
    clone_checkout,
    git_env,
    install_fake_gh,
    pull_bodies,
)
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_git, require_node
from tests.test_github_pulls_stacks_chrome import stacks_scenario
from tests.test_nav_metadata_chrome import (
    _BANNER_BUDGET_S,
    _SERVER_STOP_S,
    _SERVING_BUDGET_S,
    _log_tail,
    _private,
    _read_port,
    _stop_server,
    _wait_until_serving,
)
from tests.test_nav_reveal_chrome import _serve

SESSION = Path(__file__).resolve().parent / "dom" / "link-card-chrome.mjs"
# A Chrome start, which tests/dom/chrome-session.mjs bounds at 30 s and the run's warm-up
# makes warm, then the page's load and its rests, each wait bounded in the script; under
# the suite's inner bound (tests/test_suite_gates.py, MAX_INNER_BOUND_S). On 2026-11-26
# in a Linux container the session took 21 s, nearly all of it the rests' own delays.
_MEASUREMENT_BUDGET_S = 48.0
LIFECYCLE_S = (
    _BANNER_BUDGET_S
    + _SERVING_BUDGET_S
    + _MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + 2 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)

PULL = 8
DOCUMENT = "docs/cards.md"
AUTHOR_TITLE = "The project's guide"
# Paragraphs of words between the list and the last links: more than the 600 px a
# 1280 x 800 headless window gives the page, so they can sit at the pane's foot.
FILLER_PARAGRAPHS = 30


def add_card_document(checkout: Path, pull: dict[str, Any]) -> dict[str, object]:
    """Write the document the pointer rests on; what the session expects its cards to say.

    *pull* is the API's pull request 8, which the document links a second time by its
    title, which that link's card leaves out.
    """

    head, subject = subprocess.run(
        ["git", "-C", str(checkout), "log", "-1", "--format=%H%n%s"],
        check=True,
        capture_output=True,
        text=True,
        env=git_env(checkout.parent),
    ).stdout.splitlines()
    title = pull["title"]
    filler = "".join(f"Plain words, paragraph {index}.\n\n" for index in range(FILLER_PARAGRAPHS))
    (checkout / DOCUMENT).write_text(
        "# Cards\n\n"
        "Plain words, where the pointer waits between links.\n\n"
        f'- [The guide](guide.md "{AUTHOR_TITLE}")\n'
        "- [The source folder](../src/)\n"
        f"- [Pull request {PULL}]({CANONICAL}/pull/{PULL})\n"
        f"- [{title}]({CANONICAL}/pull/{PULL})\n"
        f"- [The head commit]({CANONICAL}/commit/{head})\n"
        f"- [The pull requests]({CANONICAL}/pulls)\n"
        "- [Another site](https://example.com/elsewhere)\n\n"
        f"{filler}"
        "At the foot, [the guide again](guide.md) and [the readme](../README.md).\n",
        encoding="utf-8",
    )
    return {
        "pull": PULL,
        "pullTitle": title,
        # As the catalog names it (pull_catalog.py, `catalog_search`).
        "pullState": "merged" if pull["merged"] else pull["state"],
        "commit": head,
        "commitSubject": subject,
        "authorTitle": AUTHOR_TITLE,
    }


# The plain folder's document and its linked document's title.
PLAIN_DOCUMENT = "notes/index.md"
PLAIN_FILE = "notes/other.md"
PLAIN_TITLE = "The note after this one"


def add_plain_folder(folder: Path) -> dict[str, object]:
    """Write a plain folder's document, linking another file and another site; what the
    session expects their cards to say."""

    notes = folder / "notes"
    notes.mkdir(parents=True)
    (notes / "other.md").write_text(
        f"---\ntitle: {PLAIN_TITLE}\n---\n\n# Other\n\nThe next note.\n", encoding="utf-8"
    )
    (folder / PLAIN_DOCUMENT).write_text(
        "# Notes\n\n"
        "Plain words, where the pointer waits between links.\n\n"
        f'- [The other note](other.md "{AUTHOR_TITLE}")\n'
        "- [Another site](https://example.com/elsewhere)\n"
        "- [An external issue](https://github.com/octo/demo/issues/12)\n\n"
        "Some preceding words [**Document** links continue across several words](other.md).\n\n"
        "Some preceding words [**GitHub** links continue across several words]"
        "(https://github.com/octo/demo/issues/12).\n",
        encoding="utf-8",
    )
    return {
        "plain": True,
        "file": PLAIN_FILE,
        "fileText": "The other note",
        "authorTitle": AUTHOR_TITLE,
        "documentTitle": PLAIN_TITLE,
    }


def _serve_and_rest(
    root: Path,
    env: dict[str, str],
    document: str,
    expected: dict[str, object],
    tmp_path: Path,
    chrome_profile: Path,
) -> None:
    """Serve *root*, rest Chrome's pointer on *document*'s links, and hold what it found."""

    chrome = require_chrome()
    node = require_node()
    tools = _private(tmp_path / "tools")
    (tools / "git").symlink_to(require_git())
    env["PATH"] = os.pathsep.join(filter(None, [env.get("PATH"), str(tools)]))
    env["METABROWSER_CACHE_DIR"] = str(_private(tmp_path / "cache"))
    env["METABROWSER_CONFIG_DIR"] = str(_private(tmp_path / "config"))
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    log = tmp_path / "server.log"
    server = _serve(root, env, log)
    try:
        port = _read_port(server, log)
        _wait_until_serving(server, port, log)
        run = run_in_own_group(
            [
                node,
                str(SESSION),
                f"http://127.0.0.1:{port}/view/{document}",
                json.dumps(expected),
            ],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop_server(server)
    if run.timed_out:
        pytest.fail(f"ran past {_MEASUREMENT_BUDGET_S:g} s; its steps:\n{run.stderr}")
    # Each rest's time and card, and the count of checks, shown with the output when it fails.
    print(run.stderr + run.stdout)
    assert run.returncode == 0, f"{run.stderr[-6000:]}\nserver: {_log_tail(log)}"
    passed = re.fullmatch(r"link card in Chrome: (\d+) checks passed\n", run.stdout)
    assert passed is not None and int(passed.group(1)) > 0, run.stdout


def test_a_link_card_on_a_served_document_in_chrome(
    tmp_path: Path, pull_origin: Origin, chrome_profile: Path
) -> None:
    require_chrome()
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    expected = add_card_document(checkout, pull_bodies(pull_origin)[PULL]["pull"])
    fake = install_fake_gh(tmp_path, stacks_scenario(pull_origin))
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(fake)
    env["PATH"] = str(tmp_path / "fake-gh-bin")
    _serve_and_rest(checkout, env, DOCUMENT, expected, tmp_path, chrome_profile)


def test_a_link_card_on_a_plain_folders_document_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    """A folder with no GitHub identity: its document's links have their cards all the same."""

    require_chrome()
    folder = _private(tmp_path / "folder")
    expected = add_plain_folder(folder)
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["PATH"] = ""
    _serve_and_rest(folder, env, PLAIN_DOCUMENT, expected, tmp_path, chrome_profile)
