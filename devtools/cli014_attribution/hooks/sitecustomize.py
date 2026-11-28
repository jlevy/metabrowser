import sys
from pathlib import Path

if Path(sys.argv[0]).name == "metab":
    import attribution_hooks
