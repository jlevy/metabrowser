"""``devtools/check_fdu_types.py`` checks what the default type check leaves out for fdu,
under the project's own settings."""

from __future__ import annotations

import tomllib
from pathlib import Path

from devtools.check_fdu_types import ROOT, fdu_configuration


def test_the_fdu_check_covers_every_fdu_exclusion_with_the_projects_settings() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    settings = project["tool"]["basedpyright"]
    checked = fdu_configuration()
    excluded = [path for path in settings["exclude"] if not path.startswith("explorations/")]
    assert [Path(path) for path in checked["include"]] == [ROOT / path for path in excluded]
    assert all((ROOT / path).is_file() for path in excluded)
    unchanged = set(settings) - {"include", "exclude", "executionEnvironments"}
    assert {key: checked[key] for key in unchanged} == {key: settings[key] for key in unchanged}
    assert "exclude" not in checked
    assert [Path(environment["root"]) for environment in checked["executionEnvironments"]] == [
        ROOT / environment["root"] for environment in settings["executionEnvironments"]
    ]
