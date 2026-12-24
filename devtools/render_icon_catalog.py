"""Validate the SoftSchema icon catalog and render ``docs/design-system-icons.md`` tables.

``src/metabrowser/data/icons/icon-catalog.yaml`` is the structured source of truth for
every icon table in ``docs/design-system-icons.md``, validated against
``src/metabrowser/data/icons/icon-catalog-v1.schema.yaml``. Hand-authored prose stays
outside ``<!-- BEGIN/END GENERATED ICON TABLE: <slug> -->`` markers.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import math
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from softschema import SchemaView
from softschema.canonicalize import canonicalize_json_schema
from softschema.validate import parse_yaml_text, validate_structural

REPO_ROOT = Path(__file__).resolve().parent.parent
ICONS_DIR = REPO_ROOT / "src" / "metabrowser" / "data" / "icons"
SCHEMA_PATH = ICONS_DIR / "icon-catalog-v1.schema.yaml"
CATALOG_YAML_PATH = ICONS_DIR / "icon-catalog.yaml"
DOC_PATH = REPO_ROOT / "docs" / "design-system-icons.md"

CONTRACT_ID = "metabrowser.icons:IconCatalog/v1"
HEADER = "| Icon | Source | Meaning | Defined in | Ink | Size |"
SEPARATOR = "| --- | --- | --- | --- | --- | --- |"
TABLE_SLUGS: tuple[str, ...] = (
    "file-formats",
    "file-type-categories",
    "filesystem-objects",
    "source-kinds",
    "ordinary-folder",
    "git-and-github-objects",
    "status-change-letters",
    "status-failure-screen",
    "status-check-setup",
    "status-settings-tabs",
    "ui-chrome-and-actions",
    "keyboard-hints",
    "app-marks",
)

_MARKER_RE = re.compile(
    r"(<!-- BEGIN GENERATED ICON TABLE: ([a-z0-9-]+) -->\n)(.*?)(<!-- END GENERATED ICON TABLE: \2 -->)",
    re.DOTALL,
)
_VIEWBOX_RE = re.compile(r"""viewBox=(["'])([^"']+)\1""")
_STROKE_WIDTH_RE = re.compile(r"""stroke-width=(["'])([0-9]+(?:\.[0-9]+)?)\1""")
_ELEMENT_RE = re.compile(r"<(path|circle|rect|line|polyline|polygon)\b([^>]*)/?>")
_ATTR_RE = re.compile(r"""([a-zA-Z0-9_-]+)=(["'])([^"']*)\2""")
_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _canonical_json(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("canonical JSON does not allow NaN or Infinity")
        if value == 0.0:
            return "0"
        return repr(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, list):
        items = cast(list[Any], value)
        return "[" + ",".join(_canonical_json(item) for item in items) + "]"
    if isinstance(value, dict):
        mapping = cast(dict[str, Any], value)
        keys = sorted(mapping, key=lambda key: key.encode("utf-16be"))
        return (
            "{"
            + ",".join(f"{_canonical_json(key)}:{_canonical_json(mapping[key])}" for key in keys)
            + "}"
        )
    raise TypeError(f"canonical JSON does not support {type(value).__name__}")


def logical_schema_digest(schema: dict[str, Any]) -> str:
    """Compute the logical ``x-softschema.schema_sha256`` digest for *schema*."""

    digest_input = dict(schema)
    metadata = dict(cast(dict[str, Any], digest_input["x-softschema"]))
    metadata.pop("schema_sha256", None)
    digest_input["x-softschema"] = metadata
    canonical = canonicalize_json_schema(digest_input)
    return hashlib.sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()


def load_schema(schema_path: Path = SCHEMA_PATH) -> dict[str, Any]:
    """Parse and digest-check the icon catalog SoftSchema YAML."""

    decoded = parse_yaml_text(schema_path.read_text(encoding="utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError(f"{schema_path}: schema root must be a mapping")
    schema = cast(dict[str, Any], decoded)
    view = SchemaView(schema)
    if view.contract_id != CONTRACT_ID:
        raise ValueError(
            f"{schema_path}: expected contract {CONTRACT_ID!r}, got {view.contract_id!r}"
        )
    meta = cast(dict[str, Any], schema.get("x-softschema", {}))
    expected_digest = logical_schema_digest(schema)
    actual_digest = meta.get("schema_sha256")
    if actual_digest != expected_digest:
        raise ValueError(
            f"{schema_path}: x-softschema.schema_sha256 is {actual_digest!r}; "
            f"expected {expected_digest!r}"
        )
    return schema


def validate_catalog(
    *,
    catalog_path: Path = CATALOG_YAML_PATH,
    schema_path: Path = SCHEMA_PATH,
) -> dict[str, Any]:
    """Load and validate ``icon-catalog.yaml`` against ``icon-catalog-v1.schema.yaml``."""

    load_schema(schema_path)
    decoded = parse_yaml_text(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError(f"{catalog_path}: catalog root must be a mapping")
    catalog = cast(dict[str, Any], decoded)
    result = validate_structural(catalog, schema_path, strict_extras=True)
    if not result.ok:
        messages = "; ".join(
            f"{err.get('path', '$')}: {err.get('message', err)}" for err in result.errors
        )
        raise ValueError(f"{catalog_path} failed SoftSchema validation: {messages}")
    return catalog


def _icon_cell(entry: dict[str, Any]) -> str:
    icon_id = f"`{entry['id']}`"
    upstream = cast(dict[str, Any] | None, entry.get("upstream"))
    if upstream is None:
        return icon_id
    if "label" in upstream:
        return f"{icon_id}, {upstream['label']}"
    family = upstream["family"]
    if family == "lucide":
        return f"{icon_id}, Lucide `{upstream['id']}`"
    if family == "octicon":
        return f"{icon_id}, Octicons `{upstream['id']}`"
    if family == "bespoke":
        return f"{icon_id}, bespoke"
    return f"{icon_id}, `{upstream['id']}`"


def render_table(icons: Sequence[dict[str, Any]], slug: str) -> str:
    """Render one 6-column Markdown inventory table for *slug*."""

    rows = [entry for entry in icons if entry["table"] == slug]
    lines = [HEADER, SEPARATOR]
    for entry in rows:
        defined_in = ", ".join(f"`{path}`" for path in entry["defined_in"])
        lines.append(
            f"| {_icon_cell(entry)} | {entry['source']} | {entry['meaning']} "
            f"| {defined_in} | {entry['ink']} | {entry['size']} |"
        )
    return "\n" + "\n".join(lines) + "\n\n"


def render_document(doc_text: str, icons: Sequence[dict[str, Any]]) -> str:
    """Replace every marked table in *doc_text* with output generated from *icons*."""

    seen: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        slug = match.group(2)
        if slug not in TABLE_SLUGS:
            raise ValueError(f"unknown generated icon table marker: {slug!r}")
        if slug in seen:
            raise ValueError(f"duplicate generated icon table marker: {slug!r}")
        seen.add(slug)
        return f"{match.group(1)}{render_table(icons, slug)}{match.group(4)}"

    rendered = _MARKER_RE.sub(replace, doc_text)
    missing = [slug for slug in TABLE_SLUGS if slug not in seen]
    if missing:
        raise ValueError(f"missing generated icon table markers: {', '.join(missing)}")
    return rendered


# ── Deterministic SVG geometry helpers ───────────────────────────────


def _cubic_extrema(p0: float, p1: float, p2: float, p3: float) -> tuple[float, float]:
    values = [p0, p3]
    a = -p0 + 3 * p1 - 3 * p2 + p3
    b = 2 * (p0 - 2 * p1 + p2)
    c = p1 - p0
    if abs(a) < 1e-12:
        if abs(b) > 1e-12:
            t = -c / b
            if 0 < t < 1:
                mt = 1 - t
                values.append(mt**3 * p0 + 3 * mt**2 * t * p1 + 3 * mt * t**2 * p2 + t**3 * p3)
    else:
        disc = b * b - 4 * a * c
        if disc >= 0:
            root = math.sqrt(disc)
            for t in ((-b + root) / (2 * a), (-b - root) / (2 * a)):
                if 0 < t < 1:
                    mt = 1 - t
                    values.append(mt**3 * p0 + 3 * mt**2 * t * p1 + 3 * mt * t**2 * p2 + t**3 * p3)
    return min(values), max(values)


def _quad_extrema(p0: float, p1: float, p2: float) -> tuple[float, float]:
    values = [p0, p2]
    denom = p0 - 2 * p1 + p2
    if abs(denom) > 1e-12:
        t = (p0 - p1) / denom
        if 0 < t < 1:
            mt = 1 - t
            values.append(mt * mt * p0 + 2 * mt * t * p1 + t * t * p2)
    return min(values), max(values)


def _arc_points(
    x1: float,
    y1: float,
    rx: float,
    ry: float,
    phi_deg: float,
    large_arc: bool,
    sweep: bool,
    x2: float,
    y2: float,
) -> list[tuple[float, float]]:
    if (x1 == x2 and y1 == y2) or rx == 0 or ry == 0:
        return [(x1, y1), (x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale
    num = max(0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p)
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    factor = math.sqrt(num / den) if den > 1e-12 else 0.0
    if large_arc == sweep:
        factor = -factor
    cxp = factor * (rx * y1p / ry)
    cyp = factor * (-ry * x1p / rx)
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        val = max(-1.0, min(1.0, dot / mag)) if mag > 1e-12 else 1.0
        ang = math.acos(val)
        return -ang if ux * vy - uy * vx < 0 else ang

    t1 = angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle(
        (x1p - cxp) / rx,
        (y1p - cyp) / ry,
        (-x1p - cxp) / rx,
        (-y1p - cyp) / ry,
    )
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    pts: list[tuple[float, float]] = []
    steps = max(16, int(abs(dt) / (math.pi / 32)))
    for i in range(steps + 1):
        theta = t1 + dt * (i / steps)
        xt = rx * math.cos(theta)
        yt = ry * math.sin(theta)
        pts.append((cos_p * xt - sin_p * yt + cx, sin_p * xt + cos_p * yt + cy))
    return pts


def _path_points_and_bounds(d: str, include: Any) -> None:
    tokens = _PATH_TOKEN_RE.findall(d)
    idx = 0
    cmd = ""
    cx = cy = sx = sy = 0.0
    prev_c2: tuple[float, float] | None = None
    prev_cmd = ""

    def next_num() -> float:
        nonlocal idx
        value = float(tokens[idx])
        idx += 1
        return value

    def has_num() -> bool:
        return idx < len(tokens) and tokens[idx][0] not in "MmLlHhVvCcSsQqTtAaZz"

    while idx < len(tokens):
        if tokens[idx][0] in "MmLlHhVvCcSsQqTtAaZz":
            cmd = tokens[idx]
            idx += 1
        rel = cmd.islower()
        upper = cmd.upper()
        if upper == "Z":
            cx, cy = sx, sy
            prev_c2 = None
            prev_cmd = upper
            continue
        if upper == "M":
            first = True
            while has_num():
                x, y = next_num(), next_num()
                if rel:
                    x, y = cx + x, cy + y
                cx, cy = x, y
                if first:
                    sx, sy = cx, cy
                    first = False
                include(cx, cy)
            prev_c2 = None
            prev_cmd = "L"
            cmd = "l" if rel else "L"
        elif upper == "L":
            while has_num():
                x, y = next_num(), next_num()
                if rel:
                    x, y = cx + x, cy + y
                cx, cy = x, y
                include(cx, cy)
            prev_c2 = None
            prev_cmd = upper
        elif upper == "H":
            while has_num():
                x = next_num()
                cx = cx + x if rel else x
                include(cx, cy)
            prev_c2 = None
            prev_cmd = upper
        elif upper == "V":
            while has_num():
                y = next_num()
                cy = cy + y if rel else y
                include(cx, cy)
            prev_c2 = None
            prev_cmd = upper
        elif upper == "C":
            while has_num():
                x1, y1, x2, y2, x, y = (next_num() for _ in range(6))
                if rel:
                    x1, y1 = cx + x1, cy + y1
                    x2, y2 = cx + x2, cy + y2
                    x, y = cx + x, cy + y
                xmin, xmax = _cubic_extrema(cx, x1, x2, x)
                ymin, ymax = _cubic_extrema(cy, y1, y2, y)
                include(xmin, ymin)
                include(xmax, ymax)
                prev_c2 = (x2, y2)
                cx, cy = x, y
                prev_cmd = upper
        elif upper == "S":
            while has_num():
                if prev_cmd in {"C", "S"} and prev_c2 is not None:
                    x1, y1 = 2 * cx - prev_c2[0], 2 * cy - prev_c2[1]
                else:
                    x1, y1 = cx, cy
                x2, y2, x, y = (next_num() for _ in range(4))
                if rel:
                    x2, y2 = cx + x2, cy + y2
                    x, y = cx + x, cy + y
                xmin, xmax = _cubic_extrema(cx, x1, x2, x)
                ymin, ymax = _cubic_extrema(cy, y1, y2, y)
                include(xmin, ymin)
                include(xmax, ymax)
                prev_c2 = (x2, y2)
                cx, cy = x, y
                prev_cmd = upper
        elif upper == "Q":
            while has_num():
                x1, y1, x, y = (next_num() for _ in range(4))
                if rel:
                    x1, y1 = cx + x1, cy + y1
                    x, y = cx + x, cy + y
                xmin, xmax = _quad_extrema(cx, x1, x)
                ymin, ymax = _quad_extrema(cy, y1, y)
                include(xmin, ymin)
                include(xmax, ymax)
                prev_c2 = (x1, y1)
                cx, cy = x, y
                prev_cmd = upper
        elif upper == "T":
            while has_num():
                if prev_cmd in {"Q", "T"} and prev_c2 is not None:
                    x1, y1 = 2 * cx - prev_c2[0], 2 * cy - prev_c2[1]
                else:
                    x1, y1 = cx, cy
                x, y = next_num(), next_num()
                if rel:
                    x, y = cx + x, cy + y
                xmin, xmax = _quad_extrema(cx, x1, x)
                ymin, ymax = _quad_extrema(cy, y1, y)
                include(xmin, ymin)
                include(xmax, ymax)
                prev_c2 = (x1, y1)
                cx, cy = x, y
                prev_cmd = upper
        elif upper == "A":
            while has_num():
                rx, ry, phi = next_num(), next_num(), next_num()
                large_arc = next_num() != 0.0
                sweep = next_num() != 0.0
                x, y = next_num(), next_num()
                if rel:
                    x, y = cx + x, cy + y
                for px, py in _arc_points(cx, cy, rx, ry, phi, large_arc, sweep, x, y):
                    include(px, py)
                cx, cy = x, y
                prev_c2 = None
                prev_cmd = upper


def svg_view_box(svg_markup: str) -> str | None:
    """Return the SVG's ``viewBox`` attribute value, if present."""

    match = _VIEWBOX_RE.search(svg_markup)
    return match.group(2) if match else None


def svg_stroke_width(svg_markup: str) -> float | None:
    """Return the root SVG's ``stroke-width`` attribute value, if present."""

    opened = svg_markup.find("<svg")
    if opened < 0:
        return None
    closed = svg_markup.find(">", opened)
    if closed < 0:
        return None
    match = _STROKE_WIDTH_RE.search(svg_markup[opened : closed + 1])
    return float(match.group(2)) if match else None


def svg_ink_bounds(svg_markup: str) -> dict[str, float] | None:
    """Compute geometric ``{x, y, width, height}`` bounds in viewBox units."""

    xs: list[float] = []
    ys: list[float] = []

    def include(x: float, y: float) -> None:
        xs.append(x)
        ys.append(y)

    for match in _ELEMENT_RE.finditer(svg_markup):
        tag = match.group(1)
        attrs = {name: value for name, _quote, value in _ATTR_RE.findall(match.group(2))}
        if tag == "path" and "d" in attrs:
            _path_points_and_bounds(attrs["d"], include)
        elif tag == "circle":
            cx = float(attrs.get("cx", "0"))
            cy = float(attrs.get("cy", "0"))
            r = float(attrs.get("r", "0"))
            include(cx - r, cy - r)
            include(cx + r, cy + r)
        elif tag == "rect":
            x = float(attrs.get("x", "0"))
            y = float(attrs.get("y", "0"))
            w = float(attrs.get("width", "0"))
            h = float(attrs.get("height", "0"))
            include(x, y)
            include(x + w, y + h)
        elif tag == "line":
            include(float(attrs.get("x1", "0")), float(attrs.get("y1", "0")))
            include(float(attrs.get("x2", "0")), float(attrs.get("y2", "0")))
        elif tag in {"polyline", "polygon"} and "points" in attrs:
            nums = [float(n) for n in _NUMBER_RE.findall(attrs["points"])]
            for i in range(0, len(nums) - 1, 2):
                include(nums[i], nums[i + 1])
    if not xs:
        return None
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    return {
        "x": round(min_x, 2),
        "y": round(min_y, 2),
        "width": round(max_x - min_x, 2),
        "height": round(max_y - min_y, 2),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and render the icon catalog.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="Write rendered tables to the doc.")
    group.add_argument("--check", action="store_true", help="Validate schema and check doc drift.")
    args = parser.parse_args(argv)

    try:
        catalog = validate_catalog()
        icons = cast(list[dict[str, Any]], catalog["icon_catalog"]["icons"])
        original = DOC_PATH.read_text(encoding="utf-8")
        rendered = render_document(original, icons)
    except Exception as exc:
        print(f"icon-catalog: {exc}", file=sys.stderr)
        return 1

    if args.write:
        DOC_PATH.write_text(rendered, encoding="utf-8")
        print(f"icon-catalog: wrote {len(icons)} rows to {DOC_PATH.relative_to(REPO_ROOT)}")
        return 0

    if rendered != original:
        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                rendered.splitlines(keepends=True),
                fromfile=str(DOC_PATH.relative_to(REPO_ROOT)),
                tofile="rendered",
            )
        )
        print("icon-catalog: docs/design-system-icons.md is out of date:", file=sys.stderr)
        print(diff, file=sys.stderr)
        return 1

    print(f"icon-catalog: {len(icons)} rows OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
