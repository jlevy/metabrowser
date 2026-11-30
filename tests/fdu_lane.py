"""The fdu lane: tests that need the experimental fdu provider's package.

The ``fdu`` extra installs fdu, and only ``make test-fdu`` syncs it, so everywhere else
these tests skip with :data:`FDU_SKIP`, the skip of a tier ``docs/e2e-testing.md``
names, which ``tests/suite_gates.py`` lets stand in strict mode. ``make test-fdu`` sets
:data:`REQUIRE_FDU_ENV`, which turns that skip into a failure, so the lane cannot pass
by testing nothing.
"""

from __future__ import annotations

import importlib.util
import os
from typing import Final

import pytest

FDU_SKIP: Final = "needs the fdu extra, which make test-fdu installs"
REQUIRE_FDU_ENV: Final = "METABROWSER_REQUIRE_FDU"


def fdu_installed() -> bool:
    """Whether fdu can be imported here, asked without importing it."""

    return importlib.util.find_spec("fdu") is not None


def require_fdu() -> None:
    """Skip the calling module or test without fdu, or fail where the lane requires it.

    Call it at module scope with ``allow_module_level`` behavior, before importing fdu or
    the provider that imports it.
    """

    if fdu_installed():
        return
    if os.environ.get(REQUIRE_FDU_ENV) == "1":
        pytest.fail(f"{REQUIRE_FDU_ENV}=1, but fdu is not installed", pytrace=False)
    pytest.skip(FDU_SKIP, allow_module_level=True)


__all__ = ["FDU_SKIP", "REQUIRE_FDU_ENV", "fdu_installed", "require_fdu"]
