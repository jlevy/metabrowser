"""Installed help preserves the flat CLI and carries usable documentation links."""

from __future__ import annotations

import re
from pathlib import Path
from posixpath import normpath
from urllib.parse import urlsplit

import pytest
from markdown_it import MarkdownIt
from typer.testing import CliRunner

from metabrowser.cli.help_topics import TOPICS, _manual_links, _source_ref
from metabrowser.cli.main import _app

_RUNNER = CliRunner()
_DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_index_lists_available_topics_with_sizes() -> None:
    result = _RUNNER.invoke(_app, ["--help-topic", "index"])
    assert result.exit_code == 0
    heading, *entries = result.stdout.splitlines()
    assert heading == "Manuals (metab --help-topic TOPIC)"
    assert [line.split()[0] for line in entries] == [topic.name for topic in TOPICS]
    assert all("~" in entry and " words" in entry for entry in entries)


def test_concept_topic_prints_markdown_when_piped() -> None:
    result = _RUNNER.invoke(_app, ["--help-topic", "concepts"], env={"FORCE_COLOR": "1"})
    assert result.exit_code == 0
    assert result.stdout.startswith("# Metabrowser Concepts\n")
    assert "(reference-cli.md)" in result.stdout
    assert "\x1b[" not in result.stdout


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--help-topic", "unknown"], "unknown topic 'unknown'"),
        ([".", "--help-topic", "index"], "ROOT is not used with --help-topic"),
        (["--help-topic", "index", "--walk"], "mode flags are mutually exclusive"),
        (["--help-topic", "index", "--settings"], "mode flags are mutually exclusive"),
        (["--help-topic", "index", "--no-open"], "--no-open not valid with --help-topic"),
    ],
)
def test_help_topic_rejects_invalid_invocations(arguments: list[str], message: str) -> None:
    result = _RUNNER.invoke(_app, arguments, env={"COLUMNS": "120"})
    assert result.exit_code == 2
    assert message in re.sub(r"\x1b\[[0-9;]*m", "", result.stderr)


def test_positional_help_still_names_a_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    help_folder = tmp_path / "help"
    help_folder.mkdir()
    monkeypatch.chdir(tmp_path)
    roots: list[Path] = []

    def record(root: Path, **_options: object) -> None:
        roots.append(root.resolve())

    monkeypatch.setattr("metabrowser.cli.main.run_serve", record)
    result = _RUNNER.invoke(_app, ["help", "--no-open"])
    assert result.exit_code == 0
    assert roots == [help_folder.resolve()]


def test_manual_output_rewrites_only_link_destinations() -> None:
    markdown = """# Example

[local](metabrowser-concepts.md#targets-roots-and-sources) [repo](../README.md#install) [relative fragment](#example)
[angle](<other file.md>) [remote](https://example.org/a)
[use a definition][example-doc]
![a history screenshot](../images/screenshot-commits.jpg)

[example-doc]: ./project/architecture/arch-cli.md#serve

`[repo](../README.md#install)`

> ```markdown
> [repo](../README.md#install)
> ```
"""
    result = _manual_links(markdown, ref="v1.2.3", terminal=False)
    github = "https://github.com/jlevy/metabrowser/blob/v1.2.3"
    assert result == (
        markdown.replace("[repo](../README.md#install)", f"[repo]({github}/README.md#install)", 1)
        .replace("<other file.md>", f"<{github}/docs/other%20file.md>")
        .replace(
            "(../images/screenshot-commits.jpg)",
            "(https://raw.githubusercontent.com/jlevy/metabrowser/v1.2.3/images/screenshot-commits.jpg)",
        )
        .replace(
            ": ./project/architecture/arch-cli.md#serve",
            f": {github}/docs/project/architecture/arch-cli.md#serve",
        )
    )
    rendered = _manual_links(markdown, ref="v1.2.3", terminal=True)
    assert f"[local]({github}/docs/metabrowser-concepts.md#targets-roots-and-sources)" in rendered


def test_installed_source_links_use_the_build_version() -> None:
    assert _source_ref("0.16.0") == "v0.16.0"
    assert _source_ref("0.16.0.dev154+2322bf8") == "2322bf8"
    assert _source_ref("0.16.0.dev154") == "main"


def test_every_relative_manual_link_resolves_in_the_bundled_set() -> None:
    parser = MarkdownIt("js-default")
    bundled = {topic.filename for topic in TOPICS}
    for filename in bundled:
        source = (_DOCS / filename).read_text(encoding="utf-8")
        output = _manual_links(source, ref="main", terminal=False)
        for block in parser.parse(output):
            for token in block.children or ():
                if token.type not in {"link_open", "image"}:
                    continue
                href = token.attrGet("src" if token.type == "image" else "href")
                assert isinstance(href, str)
                target = urlsplit(href)
                assert (
                    target.scheme
                    or target.netloc
                    or not target.path
                    or normpath(target.path) in bundled
                ), f"{filename} links outside the installed manuals with {href!r}"
