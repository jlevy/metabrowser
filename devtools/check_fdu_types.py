"""Type-check what imports the optional fdu package, where it is installed.

``pyproject.toml``'s ``[tool.basedpyright]`` excludes the experimental fdu provider and
its tests, because the default environment has no fdu to resolve them against, and
basedpyright skips an excluded file even when it is named on the command line. ``make
test-fdu`` installs the ``fdu`` extra and runs this, which checks those files, the
``exclude`` entries outside ``explorations/``, under the same settings otherwise: it
writes the project's own configuration with that ``include`` to a temporary file and
runs basedpyright against it. Exit status is basedpyright's.

    uv --config-file uv.toml run --frozen --extra fdu python -m devtools.check_fdu_types
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any, Final, cast

ROOT: Final = Path(__file__).resolve().parents[1]
# Excluded integrations with configurations of their own, which this does not check.
OWN_CONFIGURATION: Final = "explorations/"


def fdu_configuration(root: Path = ROOT) -> dict[str, Any]:
    """The project's basedpyright settings, including only what it excludes for fdu."""

    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    settings = dict(cast("dict[str, Any]", project["tool"]["basedpyright"]))
    excluded = cast("list[str]", settings.pop("exclude", []))
    checked = [path for path in excluded if not path.startswith(OWN_CONFIGURATION)]
    if not checked:
        raise SystemExit("pyproject.toml excludes nothing for fdu to check")
    settings["include"] = [str(root / path) for path in checked]
    environments = cast("list[dict[str, Any]]", settings.get("executionEnvironments", []))
    settings["executionEnvironments"] = [
        {
            **environment,
            "root": str(root / environment["root"]),
            **(
                {"extraPaths": [str(root / path) for path in environment["extraPaths"]]}
                if "extraPaths" in environment
                else {}
            ),
        }
        for environment in environments
    ]
    return settings


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="metabrowser-fdu-types-") as directory:
        config = Path(directory) / "pyrightconfig.json"
        config.write_text(json.dumps(fdu_configuration()), encoding="utf-8")
        return subprocess.run(["basedpyright", "-p", str(config)], cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
