"""Run metab under cProfile; SIGUSR1 writes the profile so far to argv[1].

    uv --config-file uv.toml run --frozen python explorations/gui-demo/profile_metab.py \
        OUT.prof DIR --no-open --port PORT

To profile one request, send SIGUSR1 before it and again after it, and subtract the
first profile's totals from the second's: what is left is the request's own work.

On Python 3.12 and later cProfile uses sys.monitoring, which is process-wide, so worker
threads (asyncio.to_thread) are profiled too. A diagnosis tool for cold first requests;
nothing depends on it.
"""

import cProfile
import signal
import sys

out = sys.argv.pop(1)
prof = cProfile.Profile()


def dump(*_: object) -> None:
    prof.disable()
    prof.dump_stats(out)
    prof.enable()


signal.signal(signal.SIGUSR1, dump)
from metabrowser.cli.entrypoint import main

prof.enable()
sys.exit(main())
