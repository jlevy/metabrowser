"""The neutral lane runs what it says, reaches every way a backend is built, and is a lane.

`tests/neutral_provider.py` serves a whole run a provider that differs from the shipped
one in everything the contract leaves to a provider, and ``make test-neutral`` runs it
over ``NEUTRAL_TESTS`` in the ``Makefile``. These hold that list to every suite that
opens an inventory through the harness, so a new one joins the lane by construction,
and hold the lane out of ``src/``, so nothing a person runs can select it. In this
module's own run they check whichever provider the run serves: the selected one, or the
lane's.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from metabrowser import server
from metabrowser.cli.asgi_client import InProcessClient, wait_for_index
from metabrowser.inventory_engine.selection import InventoryProvider
from tests.inventory_harness import served_provider_name
from tests.neutral_provider import NEUTRAL_NAME

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS = REPO_ROOT / "tests"
# A test module that opens an inventory through the harness, which the lane wraps.
_HARNESS_IMPORT = re.compile(
    r"^from tests\.inventory_harness import|^import tests\.inventory_harness", re.M
)
# A module that tests one provider's own behaviour, and skips as a whole where it is not
# installed, rather than a host suite the lane can serve another provider: it calls
# `require_fdu()` at module level (`tests/fdu_lane.py`), which importing it alone does not.
_ONE_PROVIDER = re.compile(r"^require_fdu\(\)", re.M)


def _neutral_tests() -> frozenset[str]:
    """The modules ``make test-neutral`` runs, as the ``Makefile`` lists them."""

    listing = (REPO_ROOT / "Makefile").read_text(encoding="utf-8").split("NEUTRAL_TESTS :=", 1)[1]
    return frozenset(re.findall(r"tests/test_\w+\.py", listing.split("\n\n", 1)[0]))


def test_the_lane_runs_every_suite_that_opens_an_inventory_through_the_harness() -> None:
    listed = _neutral_tests()
    harness_users = {
        f"tests/{path.name}"
        for path in TESTS.glob("test_*.py")
        if _HARNESS_IMPORT.search(text := path.read_text(encoding="utf-8"))
        and not _ONE_PROVIDER.search(text)
    }
    assert sorted(harness_users - listed) == [], "add these to NEUTRAL_TESTS in the Makefile"
    assert sorted(module for module in listed if not (REPO_ROOT / module).is_file()) == []


def test_the_lane_is_no_provider_a_person_can_select() -> None:
    """No provider name is the lane's, and nothing in ``src/`` reaches the tests' lane."""

    assert NEUTRAL_NAME not in {provider.value for provider in InventoryProvider}
    reaching = [
        str(path.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "src").rglob("*.py")
        if re.search(
            r"\btests\.(provider_lane|neutral_provider|perturbed_provider)\b",
            path.read_text(encoding="utf-8"),
        )
    ]
    assert reaching == []


def test_the_application_lifespan_serves_the_provider_the_run_serves(tmp_path: Path) -> None:
    """The lifespan builds its backend through `InventoryRuntime`, not the harness, and the
    lane reaches it there too: what `/api/index/meta` names is the run's provider."""

    (tmp_path / "file.txt").write_text("file", encoding="utf-8")

    async def run() -> object:
        async with InProcessClient(server.app, label="lane") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            return (await client.get("/api/index/meta")).json()

    server._set_root_dir(tmp_path)
    meta = asyncio.run(run())
    assert isinstance(meta, dict)
    assert meta["provider"] == served_provider_name()
