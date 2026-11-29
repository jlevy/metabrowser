"""Pin browserless first-draw sessions against real bounded structured projections."""

from __future__ import annotations

import json
from typing import Any

from metabrowser.structured_nodes import project_structured
from tests.golden_harness import check_recording, run_session


def test_recording_matches_the_bounded_projection() -> None:
    mixed = {
        "wide": {f"field-{index}": index for index in range(20)},
        "deep": {"a": {"b": {"c": {"leaf": 1}}}},
        "small": {"yes": True, "no": False},
        "roles": ["host", "editor", "reader"],
    }
    shapes = {
        "mixed": mixed,
        "large-root": {f"field-{index}": index for index in range(40)},
        "incomplete": {f"group-{index}": list(range(20)) for index in range(7)},
    }

    def semantic(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: semantic(item)
                for key, item in value.items()
                if key not in ("source_range", "preview_tokens")
            }
        if isinstance(value, list):
            return [semantic(item) for item in value]
        return value

    recording: dict[str, Any] = {}
    for name, value in shapes.items():
        data = json.dumps(value).encode()
        recording[name] = {
            "raw": value,
            "pages": {
                str(limit): semantic(
                    project_structured(data, "json", depth=3, limit=limit, presentation="json")
                )
                for limit in (14, 16)
            },
        }
        if name == "large-root":
            recording[name]["continuation"] = semantic(
                project_structured(data, "json", depth=3, offset=14, limit=14, presentation="json")
            )
        if recording[name]["pages"]["14"] == recording[name]["pages"]["16"]:
            del recording[name]["pages"]["14"]
    custom = {"outer": {"inner": {"last": {"leaf": 1}}}}
    recording["mixed"]["custom"] = {
        "raw": custom,
        "pages": {
            str(depth): semantic(
                project_structured(
                    json.dumps(custom).encode(), "json", depth=depth, limit=16, presentation="json"
                )
            )
            for depth in (1, 2, 4)
        },
    }
    check_recording(
        "structured-initial-expansion.json",
        recording,
        transcript="cli-ui-structured-initial-expansion.tryscript.md",
    )


def test_initial_expansion_session() -> None:
    transcript = run_session("structured-initial-expansion-session.js")
    assert len(transcript["contexts"]) == 6
    assert transcript["manual"] == "A collapsed descendant stays closed after reopening its parent."
    assert transcript["reads"] == "One bounded projection per mount; no automatic continuation."
