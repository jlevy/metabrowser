"""``make test-fdu`` runs every module that opens inventory, and runs it against fdu.

The fdu lane runs the conformance registry and a declared list of product suites with
fdu selected, so a module left off the list would never meet the provider. A module that
opens inventory through the test harness, the factory, or a backend directly is the case
the lane exists for, so each one must be on ``FDU_CONFORMANCE`` or ``FDU_TESTS`` in the
``Makefile``; every listed module must exist; and the target must select fdu, require
it, and install it for every ``uv run``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

from devtools.check_goldens import makefile_list, recipe

ROOT: Final = Path(__file__).resolve().parents[1]
MAKEFILE: Final = (ROOT / "Makefile").read_text(encoding="utf-8")
# How a test module opens an inventory provider: through the harness, the factory, or a
# backend, as tests/inventory_harness.py does itself.
OPENS_INVENTORY: Final = re.compile(
    r"inventory_harness|create_inventory_backend|PythonInventoryBackend|FduInventoryBackend"
    r"|InventoryRuntime\("
)


def _listed() -> set[str]:
    return {*makefile_list(MAKEFILE, "FDU_CONFORMANCE"), *makefile_list(MAKEFILE, "FDU_TESTS")}


def test_every_module_that_opens_inventory_runs_in_the_fdu_lane() -> None:
    opening = {
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "tests").glob("test_*.py"))
        if path != Path(__file__).resolve()
        if OPENS_INVENTORY.search(path.read_text(encoding="utf-8"))
    }
    assert opening, "no test module opens inventory, so the pattern is wrong"
    missing = sorted(opening - _listed())
    assert missing == [], (
        f"{missing} open inventory but `make test-fdu` does not run them; add each to "
        "FDU_TESTS in the Makefile"
    )


def test_every_module_the_fdu_lane_lists_exists_once() -> None:
    conformance = makefile_list(MAKEFILE, "FDU_CONFORMANCE")
    suites = makefile_list(MAKEFILE, "FDU_TESTS")
    assert conformance and suites
    assert not set(conformance) & set(suites)
    assert len(set(suites)) == len(suites)
    assert sorted(path for path in _listed() if not (ROOT / path).is_file()) == []


def test_the_lane_selects_requires_and_installs_fdu_for_every_run() -> None:
    steps = recipe(MAKEFILE, "test-fdu")
    assert steps, "the Makefile has no test-fdu target"
    assert "--extra fdu" in steps.splitlines()[0]
    for line in steps.splitlines()[1:]:
        assert "$(FDU_UV_RUN)" in line or "$(FDU_PYTEST)" in line or line.startswith("\t\t")
    fdu_run = makefile_list(MAKEFILE, "FDU_UV_RUN")
    assert "--extra" in fdu_run and fdu_run[fdu_run.index("--extra") + 1] == "fdu"
    environment = makefile_list(MAKEFILE, "FDU_ENV")
    assert "METABROWSER_INVENTORY_PROVIDER=fdu" in environment
    assert "METABROWSER_REQUIRE_FDU=1" in environment
    assert "$(FDU_ENV)" in makefile_list(MAKEFILE, "FDU_PYTEST")
