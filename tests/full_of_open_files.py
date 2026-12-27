"""Run a script in a child with more files open than ``select`` can wait on.

``select`` takes descriptor numbers below ``FD_SETSIZE`` and raises ``ValueError`` for
any other, and a new descriptor takes the lowest number that is free. A process with
that many files open, as a server can have, therefore meets the error wherever it waits
with ``select`` on something it has just opened. A wait in the product is tested as such
a process makes it by running it here.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

# What the child may take before the test fails instead. Not a budget: only a child that
# hangs uses it up, and it is under the suite's own timeout for one test.
CHILD_TIMEOUT_S = 30.0
# The child's exit status where its limit on open files is below what ``select`` takes.
_NO_NUMBER_SELECT_REFUSES = 77

# Run first in the child. It holds every descriptor number ``select`` can wait on, so
# whatever the script opens afterwards has a number ``select`` refuses. The limit is
# raised here, in a child, and never in the suite's worker: as far as leaves the script
# room above the numbers held.
_HOLD_WHAT_SELECT_TAKES = rf"""
def _hold_what_select_takes():
    import errno, os, resource, select, sys

    room = 4096
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft != resource.RLIM_INFINITY and soft < room:
        allowed = room if hard == resource.RLIM_INFINITY else min(room, hard)
        resource.setrlimit(resource.RLIMIT_NOFILE, (allowed, hard))
    held = []
    while True:
        try:
            held.append(os.open(os.devnull, os.O_RDONLY))
        except OSError as error:
            if error.errno != errno.EMFILE:
                raise
            sys.exit({_NO_NUMBER_SELECT_REFUSES})
        try:
            select.select([held[-1]], [], [], 0)
        except ValueError:
            return held


_held = _hold_what_select_takes()
"""


def run_full_of_open_files(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run *script* with *arguments* in a child that first fills ``select``'s range.

    Skips where the limit on open files cannot be raised past that range: no process
    there has a descriptor ``select`` refuses.
    """

    done = subprocess.run(
        [sys.executable, "-c", _HOLD_WHAT_SELECT_TAKES + script, *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=CHILD_TIMEOUT_S,
    )
    if done.returncode == _NO_NUMBER_SELECT_REFUSES:
        pytest.skip("the limit on open files is below the numbers select refuses")
    return done
