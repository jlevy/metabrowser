"""`metab docs`: list or read the Markdown manuals bundled with Metabrowser."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import attach_global_options, prepare_command_context
from metabrowser.cli.core.output import OutputManager


def _docs_action(
    ctx: typer.Context,
    topic: str | None = typer.Argument(
        None,
        metavar="TOPIC",
        help="Manual topic name to print (omit to list all topics).",
        show_default=False,
    ),
) -> None:
    """List or read bundled manuals."""
    context = prepare_command_context(
        ctx,
        allow_cache_dir=False,
        allow_config_dir=False,
        config_dir_error="--config-dir is not valid with `metab docs`",
    )
    if topic is None:
        from metabrowser.cli.help_topics import TOPICS, _docs_root, _read_topic, _size

        directory, _ref = _docs_root()
        output = OutputManager(context)

        def _render_index() -> None:
            p = output.stdout_palette
            output.text(p.title("Manuals (`metab docs <topic>`):"))
            width = max(len(entry.name) for entry in TOPICS)
            for entry in TOPICS:
                size = _size(_read_topic(directory, entry))
                padded = entry.name.ljust(width)
                output.text(f"  {p.command(padded)}  {p.dim(f'{size:>12}')}  {entry.description}")

        if output.is_structured:
            output.structured_data(
                {
                    "topics": [
                        {
                            "name": entry.name,
                            "words": len(_read_topic(directory, entry).split()),
                            "description": entry.description,
                        }
                        for entry in TOPICS
                    ]
                }
            )
            return
        _render_index()
        return

    import sys

    from metabrowser.cli.help_topics import TOPICS, _docs_root, _manual_links, _read_topic

    by_name = {entry.name: entry for entry in TOPICS}
    if topic not in by_name:
        raise typer.BadParameter(
            f"unknown topic {topic!r}; run `metab docs` to list available topics",
            ctx=ctx,
            param_hint="TOPIC",
        )
    directory, ref = _docs_root()
    markdown = _manual_links(
        _read_topic(directory, by_name[topic]),
        ref=ref,
        terminal=not context.is_structured and sys.stdout.isatty(),
    )
    output = OutputManager(context)
    if output.is_structured:
        output.structured_data(
            {
                "name": topic,
                "description": by_name[topic].description,
                "markdown": markdown,
            }
        )
        return
    typer.echo(markdown, nl=False)


def build_docs_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="docs", cls=MetabCommand)(_docs_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
