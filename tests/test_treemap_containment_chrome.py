"""What Chrome draws of the Treemap: painted cells, labels, the pointer, and the keys.

The layout's rectangles are contained by construction, and the paint list, mark ops, and hit
grid follow from them, which ``tests/dom/treemap-layout-behavior.js`` and
``tests/dom/treemap-paint-hit-behavior.js`` hold browserlessly. What only a browser can say
is what it draws: ``tests/dom/treemap-containment-chrome.mjs`` serves a wide, deep folder of
files whose sizes span four orders of magnitude, reads the Overview's compact map, then opens
the Treemap tab and reads it at a wide and a narrow window. This holds that:

- the map paints hundreds of cells, nested past two levels, and in the compact map and a
  narrow window many of them under 8 px on a side;
- the canvas holds each sampled cell's fill at its center, the color its style resolved to
  from its probe, and cells of different styles paint different colors;
- in the other theme the map paints every cell again, in that theme's fills;
- no label passes its cell or the viewport's padding box;
- the DOM stays small: one label per labelled cell, one focus proxy, no element per cell,
  and no element per icon, which the icons canvas draws;
- the pointer on a small unlabelled file hovers it, names it in the tooltip with its
  icon, size, and age in the navigation's classes, and a click opens it;
- files too small for their names show their icons alone on the icons canvas, each drawn
  inside its cell, and measured by bytes the sized files among them;
- a name with no break in it wraps inside the tooltip;
- the focus proxy is the one focusable element, named, and ArrowRight moves it.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``), and CI runs
it. The session leads a process group of its own, which Chrome and the server join, and the
whole group is stopped however it ends (tests/process_group.py).
"""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "treemap-containment-chrome.mjs"
# A server start, one Chrome, two page loads, two switches to the Treemap tab, five
# readings, two hovers, a click, and a key: the Treemap legend's Chrome test's bound (set out
# there) for one load and switch, and as much again for the second, each wait inside it
# bounded at 30 s or less.
SESSION_TIMEOUT_S = 150
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)
_METAB = Path(sys.executable).with_name("metab")

# Six top-level folders, three levels deep, three subfolders and six files in each, with
# sizes from 1 byte to 30 KB: 1,500 files, enough to fill the map's cell budget with cells
# from a few pixels on a side to a few hundred.
_TOP = 6
_DEPTH = 3
_FANOUT = 3
_FILES = 6


def _tree(folder: Path, depth: int, seed: int) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    written = 0
    for n in range(_FILES):
        size = 1 + ((seed * 7919 + n * 104729) % 30_000) // (1 + (n % 4) * 40)
        # Three types, so cells of different styles sit side by side.
        (folder / f"f{n}.{('py', 'md', 'json')[n % 3]}").write_bytes(b"x" * size)
        written += 1
    if depth > 0:
        for d in range(_FANOUT):
            written += _tree(folder / f"d{d}", depth - 1, seed * 31 + d + 1)
    return written


# A file whose name has nowhere a line may break, large enough for a cell
# to point at, so its tooltip has a name to wrap.
_LONG_NAME = "AFileNameWithNoBreak" * 6 + ".md"
_SIZED = 8


def _served_folder(root: Path) -> int:
    (root / ".git").mkdir(parents=True)
    (root / "top0").mkdir(parents=True)
    (root / "top0" / _LONG_NAME).write_bytes(b"x" * 60_000)
    # Files a little larger than the tree's, which the wide window draws about 24 px on a
    # side: short of a label's 40, so they show their icons alone.
    (root / "sized").mkdir()
    for n in range(_SIZED):
        (root / "sized" / f"s{n}.py").write_bytes(b"x" * 20_000)
    return 1 + _SIZED + sum(_tree(root / f"top{t}", _DEPTH, t + 1) for t in range(_TOP))


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _contained(reading: dict[str, Any], label: str, *, small: bool) -> None:
    assert reading["cells"] >= 300, (label, reading)
    assert reading["tiny"] >= (50 if small else 0), (label, reading)
    assert reading["deepest"] >= 3, (label, reading)
    assert reading["escapes"] == 0, (label, reading)
    assert reading["iconsDrawn"] == reading["icons"], (label, reading)
    assert reading["iconEscapes"] == 0 and reading["iconElements"] == 0, (label, reading)
    # Tiny antialiased glyphs may have no stroke opaque enough for a reliable RGB
    # sample. Wide maps expose full strokes from multiple families in both themes.
    if not small:
        assert reading["iconColorsSampled"] > 0 and reading["iconTones"] >= 2, (label, reading)
        for swatch in reading["iconSwatches"]:
            assert swatch["svgPixel"] == swatch["bitmapPixel"] == [*swatch["direct"], 255], (
                label,
                swatch,
            )
    assert reading["wrongIconColors"] == [], (label, reading)
    assert reading["sampled"] >= 20, (label, reading)
    assert reading["wrongFill"] == 0, (label, reading)
    assert reading["distinct"] == reading["styles"] >= 2, (label, reading)
    assert reading["focusable"] == 1, (label, reading)
    assert reading["focusOrder"] == reading["actionable"], (label, reading)
    # Labels, the focus proxy, the canvases, and probes: far fewer elements than cells.
    assert reading["domElements"] < reading["cells"] / 2, (label, reading)


def test_treemap_paints_labels_and_answers_the_pointer_and_keys_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    root = tmp_path / "served"
    assert _served_folder(root) > 1000
    state = tmp_path / "state"
    state.mkdir()
    result = run_in_own_group(
        [require_node(), str(SESSION), str(_METAB), str(root), str(_free_port()), str(state)],
        timeout_s=SESSION_TIMEOUT_S,
        env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
    )
    assert not result.timed_out, (
        f"the session ran past {SESSION_TIMEOUT_S} s: {result.stderr or result.stdout}"
    )
    assert result.returncode == 0, result.stderr or result.stdout
    # Shown with a failure: every reading, and each phase's time.
    print(result.stdout, result.stderr)
    measured: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])
    # At 1280 by 900 every file of this folder has room; the compact map and the narrow
    # window draw most of them under 8 px.
    _contained(measured["compact"], "the Overview's compact map", small=True)
    _contained(measured["wide"], "1280 by 900", small=False)
    _contained(measured["narrow"], "760 by 600", small=True)
    themed = measured["themed"]
    _contained(themed, "1280 by 900 in the other theme", small=False)
    wide = measured["wide"]
    assert themed["theme"] != wide["theme"], (wide["theme"], themed["theme"])
    shared = wide["resolved"].keys() & themed["resolved"].keys()
    assert len(shared) >= 2, (wide["resolved"], themed["resolved"])
    assert all(wide["resolved"][key] != themed["resolved"][key] for key in shared), (
        wide["resolved"],
        themed["resolved"],
    )
    assert measured["pointer"]["hovered"], measured["pointer"]
    assert measured["pointer"]["tooltip"], measured["pointer"]
    assert measured["pointer"]["opened"], measured["pointer"]
    assert measured["pointer"]["parts"] == {"icon": True, "size": True, "age": True}, measured
    by_bytes = measured["bytes"]
    assert by_bytes["icons"] >= _SIZED, by_bytes
    _contained(by_bytes, "1280 by 900 by bytes", small=False)
    long_name = measured["longName"]
    assert long_name["found"] and long_name["shown"], long_name
    assert not long_name["overflows"] and long_name["lines"] >= 2, long_name
    assert measured["keyboard"] == {"focused": True, "moved": True, "named": True}, measured
