"""Plugin modes: diagnostics for the plugin discovery layer.

Three modes on the ``metab`` CLI (parsing lives in
:mod:`metabrowser.cli.main`):

* ``metab --plugins``: table of every discovered plugin.
* ``metab --plugin NAME``: full manifest dump for one plugin.
* ``metab --doctor``: sanity-check every plugin, validating the
  manifest, confirming sidekick handlers import, and checking for
  asset and kind-id collisions across plugins and for view keys the
  server drops from a kind's merged views. It reports the plugin
  dependency graph (``requires``), whose unmet or cyclic edges
  discovery has already refused, and checks the packaged cache
  record contracts. Exit code != 0 when any plugin
  or contract is broken. After the verdict it reports each
  repository provider's tools, GitHub CLI's path, version,
  account, and scopes, which never change the exit code.

These modes answer the operator question 'is my plugin loaded?'
without having to start the server. They use the same discovery
sources serving does, including ``METABROWSER_PLUGINS_DIRS`` from
the process environment, so serving and ``--plugins`` agree by
default; there is no need to repeat ``--plugins-dir`` flags between
invocations. A ``.env`` file cannot name a plugin directory: see
``metabrowser.dotenv``.
"""

from __future__ import annotations

import asyncio
import importlib
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from metabrowser.cli.core.context import CommandContext
from metabrowser.cli.core.help import MAX_HELP_WIDTH
from metabrowser.cli.core.output import OutputManager, Palette, sanitize_terminal_text
from metabrowser.cli.plugin_paths import resolve_extra_plugin_dirs
from metabrowser.errors import CLIError
from metabrowser.keymap import check_view_keys
from metabrowser.plugin_loader.availability import PluginAvailability
from metabrowser.plugin_loader.discovery import LoadedPlugin, discover_plugins
from metabrowser.plugin_loader.manifest import DataHookSpec, merge_views, view_entry

if TYPE_CHECKING:
    from metabrowser.cache.providers import ProviderStatus
    from metabrowser.cli.doctor import Check


def _dim_dash(cell: str, palette: Palette) -> str:
    return palette.dim(cell) if cell == "-" else cell


def _style_source(cell: str, palette: Palette) -> str:
    return palette.dim(cell) if cell == "builtin" else palette.option(cell)


def _style_status(cell: str, palette: Palette) -> str:
    return palette.dim(cell) if cell in {"disabled", "off"} else palette.success(cell)


def _active_data_hooks(plugin: LoadedPlugin) -> list[DataHookSpec]:
    """Return only hooks the server will register for this plugin source."""
    if plugin.source.startswith("local:"):
        return []
    return list(plugin.manifest.data_hook)


def _disabled_data_hooks(plugin: LoadedPlugin) -> list[DataHookSpec]:
    """Return hooks suppressed by the operator-directory trust boundary."""
    if plugin.source.startswith("local:"):
        return list(plugin.manifest.data_hook)
    return []


def _plugin_summary(
    plugin: LoadedPlugin,
    *,
    availability: PluginAvailability | None = None,
) -> dict[str, object]:
    """Return the stable plugin summary used by registry listings."""
    effective = availability if availability is not None else plugin.availability
    enabled = True if effective is None else effective.enabled
    return {
        "name": plugin.name,
        "display_name": plugin.manifest.plugin.display_name,
        "version": plugin.manifest.plugin.version,
        "source": plugin.source,
        "enabled": enabled,
        "availability_summary": effective.summary if effective is not None else None,
        "remedy": effective.to_remedy_json() if effective is not None else None,
        "static_root": str(plugin.static_root),
        "kinds": sorted({kind.id for kind in plugin.manifest.kind}),
        "requires": list(plugin.manifest.plugin.requires),
        "python_requires": list(plugin.manifest.plugin.python_requires),
        "views": [view.id for view in plugin.manifest.view],
        "view_count": len(plugin.manifest.view),
        "data_hooks": [hook.route for hook in _active_data_hooks(plugin)],
        "disabled_data_hooks": [hook.route for hook in _disabled_data_hooks(plugin)],
    }


def _plugin_assets(plugin: LoadedPlugin) -> list[str]:
    """Return sorted asset paths relative to the plugin root, omitting Python bytecode."""
    if not plugin.static_root.is_dir():
        return []
    assets: list[str] = []
    for child in sorted(plugin.static_root.rglob("*")):
        if not child.is_file():
            continue
        rel = child.relative_to(plugin.static_root)
        if "__pycache__" in rel.parts or child.suffix in {".pyc", ".pyo"}:
            continue
        assets.append(rel.as_posix())
    return assets


def _plugin_details(
    plugin: LoadedPlugin,
    *,
    availability: PluginAvailability | None = None,
) -> dict[str, object]:
    """Return the resolved plugin details exposed by ``--plugin NAME --json``."""
    effective = availability if availability is not None else plugin.availability
    enabled = True if effective is None else effective.enabled
    details: dict[str, object] = {
        "name": plugin.name,
        "display_name": plugin.manifest.plugin.display_name,
        "version": plugin.manifest.plugin.version,
        "sdk_version": plugin.manifest.plugin.sdk_version,
        "source": plugin.source,
        "enabled": enabled,
        "availability_summary": effective.summary if effective is not None else None,
        "remedy": effective.to_remedy_json() if effective is not None else None,
        "static_root": str(plugin.static_root),
        "requires": list(plugin.manifest.plugin.requires),
        "python_requires": list(plugin.manifest.plugin.python_requires),
        # A field a manifest can leave out is shown only where the manifest declares it,
        # so a plugin's details say what that plugin asks for.
        "kinds": [
            kind.model_dump(
                mode="json", exclude_none=True, exclude=None if kind.binary else {"binary"}
            )
            for kind in plugin.manifest.kind
        ],
        "views": [
            view.model_dump(
                mode="json",
                exclude={
                    name
                    for name in ("offer", "directory_offer", "before")
                    if getattr(view, name) is None
                },
            )
            for view in plugin.manifest.view
        ],
        "data_hooks": [hook.model_dump(mode="json") for hook in _active_data_hooks(plugin)],
        "disabled_data_hooks": [
            hook.model_dump(mode="json") for hook in _disabled_data_hooks(plugin)
        ],
        "table_sources": [
            spec.model_dump(
                mode="json", exclude={"directory_offer"} if spec.directory_offer is None else None
            )
            for spec in plugin.manifest.table_source
        ],
        "assets": _plugin_assets(plugin),
    }
    if plugin.manifest.external_tools:
        details["external_tools"] = [
            spec.model_dump(mode="json", exclude_none=True)
            for spec in plugin.manifest.external_tools
        ]
    return details


def _echo_discovery_errors(errors: list[str]) -> None:
    """Write human-readable discovery failures to stderr."""
    typer.echo("", err=True)
    typer.echo("Discovery errors:", err=True)
    for error in errors:
        typer.echo(f"  • {error}", err=True)


def list_plugins(
    plugins_dir: list[Path] | None = None,
    *,
    output: OutputManager | None = None,
    verbose: bool = False,
) -> None:
    """List every discovered plugin (name, source, kinds, view count, hook count)."""
    extra = resolve_extra_plugin_dirs(plugins_dir)
    result = discover_plugins(extra_dirs=extra)
    out = output if output is not None else OutputManager(CommandContext())

    all_entries = result.all_plugins()

    if out.is_structured:
        payload = {
            "plugins": [
                _plugin_summary(plugin, availability=availability)
                for plugin, availability in all_entries
            ],
            "errors": result.errors,
        }
        out.structured_data(payload)
        if result.errors:
            raise typer.Exit(code=1)
        return

    rows: list[list[str]] = []
    verbose_hooks: list[tuple[str, list[str]]] = []
    disabled_notes: list[tuple[str, PluginAvailability]] = []
    for p, availability in all_entries:
        enabled = True if availability is None else availability.enabled
        kinds = sorted({k.id for k in p.manifest.kind})
        active_hooks = _active_data_hooks(p)
        if verbose and active_hooks:
            verbose_hooks.append((p.name, [h.route for h in active_hooks]))
        if not enabled and availability is not None:
            disabled_notes.append((p.name, availability))
        rows.append(
            [
                p.name,
                p.source,
                "active" if enabled else "off",
                ",".join(kinds) if kinds else "-",
                ",".join(p.manifest.plugin.requires) or "-",
                str(len(p.manifest.view)),
                str(len(active_hooks)) if active_hooks else "-",
            ]
        )
    headers = ["NAME", "SOURCE", "STATUS", "KINDS", "REQUIRES", "VIEWS", "HOOKS"]
    if rows:
        # Wrap wide comma-separated REQUIRES cells across continuation rows whenever the
        # table would exceed MAX_HELP_WIDTH (88 cols) so no line overflows or truncates.
        column_gap = 1
        col_widths = [
            max(len(headers[i]), *(len(row[i]) for row in rows)) for i in range(len(headers))
        ]
        total_width = sum(col_widths) + column_gap * (len(headers) - 1)
        if total_width > MAX_HELP_WIDTH:
            req_idx = 4
            other_width = sum(w for i, w in enumerate(col_widths) if i != req_idx) + column_gap * (
                len(headers) - 1
            )
            max_req_width = max(len(headers[req_idx]), MAX_HELP_WIDTH - other_width)
            wrapped_rows: list[list[str]] = []
            for row in rows:
                req_cell = row[req_idx]
                if len(req_cell) <= max_req_width or "," not in req_cell:
                    wrapped_rows.append(row)
                    continue
                tokens = req_cell.split(",")
                lines: list[str] = []
                current = ""
                for idx, tok in enumerate(tokens):
                    suffix = "," if idx < len(tokens) - 1 else ""
                    piece = f"{tok}{suffix}"
                    if current and len(current) + len(piece) > max_req_width:
                        lines.append(current)
                        current = piece
                    else:
                        current = f"{current}{piece}"
                if current:
                    lines.append(current)
                wrapped_rows.append([*row[:req_idx], lines[0], *row[req_idx + 1 :]])
                for cont in lines[1:]:
                    wrapped_rows.append(["", "", "", "", cont, "", ""])
            rows = wrapped_rows
        out.table(
            headers,
            rows,
            alignments=("left", "left", "left", "left", "left", "right", "right"),
            cell_styles=(
                lambda cell, pal: pal.command(cell),
                _style_source,
                _style_status,
                _dim_dash,
                _dim_dash,
                _dim_dash,
                _dim_dash,
            ),
            column_gap=column_gap,
        )
        if disabled_notes:
            pal = out.stdout_palette
            out.text("")
            out.text(pal.title("Disabled plugins:"))
            for plugin_name, availability in disabled_notes:
                safe_name = sanitize_terminal_text(plugin_name)
                safe_summary = sanitize_terminal_text(availability.summary)
                wrapped_summary = textwrap.fill(
                    safe_summary,
                    width=MAX_HELP_WIDTH,
                    initial_indent=f"  {safe_name}: ",
                    subsequent_indent="    ",
                    break_on_hyphens=False,
                    break_long_words=True,
                )
                styled_summary = wrapped_summary.replace(
                    f"  {safe_name}: ",
                    f"  {pal.command(safe_name)}: ",
                    1,
                )
                out.text(styled_summary)
                if availability.remedy is not None:
                    step = availability.remedy.command or availability.remedy.url
                    fix = sanitize_terminal_text(availability.remedy.text)
                    if step:
                        fix = f"{fix} {sanitize_terminal_text(step)}"
                    wrapped_fix = textwrap.fill(
                        fix,
                        width=MAX_HELP_WIDTH,
                        initial_indent="    fix: ",
                        subsequent_indent="         ",
                        break_on_hyphens=False,
                        break_long_words=True,
                    )
                    out.text(wrapped_fix)
        if verbose and verbose_hooks:
            pal = out.stdout_palette
            out.text("")
            out.text(pal.title("Data hooks:"))
            for plugin_name, routes in verbose_hooks:
                wrapped = textwrap.fill(
                    ", ".join(sanitize_terminal_text(route) for route in routes),
                    width=MAX_HELP_WIDTH,
                    initial_indent="    ",
                    subsequent_indent="    ",
                    break_on_hyphens=False,
                    break_long_words=False,
                )
                out.text(f"  {pal.command(sanitize_terminal_text(plugin_name))}:")
                out.text(wrapped)
    else:
        out.text(out.stdout_palette.dim("(no plugins discovered)"))
    if result.errors:
        _echo_discovery_errors(result.errors)
        raise typer.Exit(code=1)


def show_plugin(
    name: str,
    plugins_dir: list[Path] | None = None,
    *,
    output: OutputManager | None = None,
) -> None:
    """Print the full resolved manifest for one plugin."""
    extra = resolve_extra_plugin_dirs(plugins_dir)
    result = discover_plugins(extra_dirs=extra)
    out = output if output is not None else OutputManager(CommandContext())

    all_entries = result.all_plugins()
    found = next(((p, avail) for p, avail in all_entries if p.name == name), None)
    if found is None:
        names = sorted(p.name for p, _ in all_entries)
        message = (
            f"plugin '{name}' not discovered. Found: {', '.join(names) if names else '(none)'}"
        )
        if out.is_structured:
            out.structured_data(
                {"error": message, "discovery_errors": result.errors},
                err=True,
            )
            raise typer.Exit(code=1)
        raise CLIError(message)

    plugin, availability = found

    if out.is_structured:
        out.structured_data(
            {
                "plugin": _plugin_details(plugin, availability=availability),
                "errors": result.errors,
            }
        )
        if result.errors:
            raise typer.Exit(code=1)
        return

    pal = out.stdout_palette
    safe = sanitize_terminal_text
    enabled = True if availability is None else availability.enabled
    out.text(f"{pal.dim('name:')}            {pal.command(safe(plugin.name))}")
    out.text(
        f"{pal.dim('display_name:')}    {safe(plugin.manifest.plugin.display_name) or '(none)'}"
    )
    out.text(f"{pal.dim('version:')}         {safe(plugin.manifest.plugin.version)}")
    out.text(f"{pal.dim('sdk_version:')}     {safe(plugin.manifest.plugin.sdk_version)}")
    out.text(f"{pal.dim('source:')}          {_style_source(safe(plugin.source), pal)}")
    if availability is not None:
        status_label = _style_status("enabled" if enabled else "disabled", pal)
        out.text(f"{pal.dim('status:')}          {status_label} ({safe(availability.summary)})")
        if availability.remedy is not None:
            step = availability.remedy.command or availability.remedy.url
            fix = safe(availability.remedy.text) + (f" {safe(step)}" if step else "")
            out.text(f"{pal.dim('fix:')}             {fix}")
    out.text(f"{pal.dim('static_root:')}     {safe(str(plugin.static_root))}")
    out.text(
        f"{pal.dim('requires:')}        "
        f"{', '.join(safe(req) for req in plugin.manifest.plugin.requires) or '(none)'}"
    )
    out.text(
        f"{pal.dim('python_requires:')} "
        f"{', '.join(safe(req) for req in plugin.manifest.plugin.python_requires) or '(none)'}"
    )
    out.text("")
    out.text(pal.title("kinds:"))
    for k in plugin.manifest.kind:
        match = k.match.model_dump(exclude_none=True)
        out.text(f"  - id={safe(k.id)} priority={k.priority} match={safe(repr(match))}")
    out.text("")
    out.text(pal.title("views:"))
    for v in plugin.manifest.view:
        notes = ["default"] if v.default else []
        if v.key is not None:
            notes.append(f"key {v.key.upper()}")
        suffix = f" ({', '.join(notes)})" if notes else ""
        out.text(f"  - {safe(v.kind)}/{safe(v.id)} '{safe(v.label)}'{suffix}")
    out.text("")
    out.text(pal.title("data hooks:"))
    active_hooks = _active_data_hooks(plugin)
    disabled_hooks = _disabled_data_hooks(plugin)
    for h in active_hooks:
        methods = ",".join(h.methods)
        out.text(f"  - {safe(h.route)} [{methods}] -> {safe(h.sidekick)}")
    if disabled_hooks:
        routes = ", ".join(safe(h.route) for h in disabled_hooks)
        out.text(f"  (disabled for operator-directory plugins: {routes})")
    elif not active_hooks:
        out.text("  (none)")
    if plugin.manifest.table_source:
        out.text("")
        out.text(pal.title("table sources:"))
        for spec in plugin.manifest.table_source:
            out.text(f"  - {safe(spec.kind)} -> {safe(spec.adapter)}")
    if plugin.manifest.external_tools:
        out.text("")
        out.text(pal.title("external tools:"))
        for tool in plugin.manifest.external_tools:
            req_label = "required" if tool.required else "optional"
            floor = f" >= {safe(tool.min_version)}" if tool.min_version else ""
            out.text(
                f"  - {safe(tool.id)} ({safe(tool.binary)}{floor}, {req_label}, "
                f"channel={safe(tool.meter_channel)})"
            )
    out.text("")
    out.text(pal.title("assets in static_root:"))
    for asset in _plugin_assets(plugin):
        out.text(f"  - {safe(asset)}")
    if result.errors:
        _echo_discovery_errors(result.errors)
        raise typer.Exit(code=1)


def _cache_contract_problems() -> list[str]:
    """Return what is wrong with the cache record contracts this installation ships.

    The repository cache validates every record it reads and writes against these
    packaged schemas, so a damaged or incomplete installation fails here rather than at
    the first acquisition. The import is local because this module loads on every
    ``metab`` start, and the contract registry pulls in the schema libraries that
    ``--version`` and ``import metabrowser`` are tested not to load.
    """
    from metabrowser.cache.contracts import cache_contract_registry, check_packaged_schemas

    problems: list[str] = []
    try:
        cache_contract_registry()
    except (OSError, RuntimeError, ValueError) as exc:
        problems.append(f"cache record contracts: {exc}")
    try:
        drifted = check_packaged_schemas()
    except (OSError, RuntimeError, ValueError) as exc:
        problems.append(f"cache record schemas: {exc}")
    else:
        # Each entry is "<schema file>: <diff>"; the file name is what a reader can act on.
        problems.extend(
            f"cache record schema '{entry.partition(':')[0]}' does not match its model"
            for entry in drifted
        )
    return problems


def _view_key_problems(plugins: list[LoadedPlugin]) -> list[str]:
    """Return the view keys the server drops from each kind's merged view list.

    The server serves the first view's key and drops a later duplicate or a key the
    shell reserves for the kind, without refusing the plugin, so this is where an
    author learns of it. The list is merged as the server merges it, from the built-in
    registry and the discovered manifests in discovery order. Each problem names the
    plugin whose view lost its key and, for a duplicate, the plugin whose view holds
    it. A view's plugin is the last manifest to declare its id, because an override
    replaces the earlier entry, so a plugin that overrides a built-in view and takes a
    letter is named as the holder. The registry import is local for the reason
    ``_cache_contract_problems`` gives: ``file_kinds`` loads the frontmatter parser that
    ``--version`` is tested not to load, and only ``--doctor`` needs the registry here.
    """
    from metabrowser.file_kinds import VIEW_REGISTRY

    plugin_views: dict[str, list[dict[str, Any]]] = {}
    owners: dict[tuple[str, str], str] = {}
    for plugin in plugins:
        for view in plugin.manifest.view:
            plugin_views.setdefault(view.kind, []).append(view_entry(view))
            owners[(view.kind, view.id)] = plugin.name
    problems: list[str] = []
    for kind in sorted(VIEW_REGISTRY.keys() | plugin_views.keys()):
        merged = merge_views(VIEW_REGISTRY.get(kind, []), plugin_views.get(kind, []))
        for problem in check_view_keys(kind, merged).problems:
            owner = owners.get((kind, problem.view_id))
            holder = owners.get((kind, problem.holder)) if problem.holder is not None else None
            line = problem.describe(holder)
            problems.append(f"plugin '{owner}': {line}" if owner else line)
    return problems


def _table_source_problems(plugin: LoadedPlugin) -> list[str]:
    """What keeps a plugin's ``[[table_source]]`` adapters from serving.

    An operator-directory plugin runs no Python, so the server ignores its declarations,
    as it does its data hooks; any other plugin's adapter must import and be callable.
    """
    if not plugin.manifest.table_source:
        return []
    if plugin.source.startswith("local:"):
        return [
            f"plugin '{plugin.name}' declares table sources, but operator-directory plugins "
            "are JavaScript-only; package the plugin behind an installed metabrowser.plugins "
            "entry point"
        ]
    problems: list[str] = []
    for spec in plugin.manifest.table_source:
        module_name, _, attr = spec.adapter.partition(":")
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            problems.append(
                f"plugin '{plugin.name}' table_source '{spec.kind}': "
                f"cannot import '{module_name}': {exc}"
            )
            continue
        if not callable(getattr(module, attr, None)):
            problems.append(
                f"plugin '{plugin.name}' table_source '{spec.kind}': "
                f"'{spec.adapter}' is not a callable"
            )
    return problems


def _provider_sections() -> tuple[ProviderStatus, ...]:
    """Each repository provider's report on its own tools, such as GitHub CLI's sign-in.

    A report, not a check: only a provider's URLs need its tools, so no state of one
    changes the doctor's exit status. Imported here, as ``_view_key_problems`` imports the
    registry, so ``--version`` loads none of it.
    """
    from metabrowser.cache.providers import provider_statuses

    return asyncio.run(provider_statuses())


def doctor_plugins(
    plugins_dir: list[Path] | None = None,
    *,
    output: OutputManager | None = None,
) -> None:
    """Validate every discovered plugin and the packaged cache record contracts, report
    where ``--present`` opens a target, report each repository provider's tools, such as
    GitHub CLI's sign-in, and run the setup checks of :mod:`metabrowser.cli.doctor`.

    Exit non-zero on any plugin, contract, or preference problem, or a setup check's
    ``problem``; a provider's state and a check's ``warning`` never change it.
    The provider sections and the checks follow the verdict, on stdout after a clean run
    and on stderr after the problems.
    """
    extra = resolve_extra_plugin_dirs(plugins_dir)
    result = discover_plugins(extra_dirs=extra)

    problems: list[str] = list(result.errors)
    problems.extend(_cache_contract_problems())

    # Cross-plugin: check kind ids declared at priority 100+ aren't claimed by
    # multiple plugins simultaneously (built-ins at priority 0 are allowed to
    # be overridden, that's the point).
    kind_owners: dict[str, list[str]] = {}
    for p in result.plugins:
        for k in p.manifest.kind:
            if k.priority < 100:
                continue
            kind_owners.setdefault(k.id, []).append(p.name)
    for kind_id, owners in kind_owners.items():
        if len(set(owners)) > 1:
            problems.append(
                f"kind '{kind_id}' claimed at priority>=100 by multiple plugins: {sorted(set(owners))}"
            )

    all_discovered_plugins = [plugin for plugin, _ in result.all_plugins()]

    # Per-plugin: sidekick imports resolve (checked for disabled non-local plugins too so
    # broken sidekicks are caught even when an optional external tool is not installed).
    for p in all_discovered_plugins:
        if p.source.startswith("local:") and p.manifest.plugin.availability:
            problems.append(
                f"plugin '{p.name}' declares a Python availability check, but operator-directory "
                "plugins are JavaScript-only; package the plugin behind an installed "
                "metabrowser.plugins entry point"
            )
        if p.source.startswith("local:") and p.manifest.plugin.register_module:
            problems.append(
                f"plugin '{p.name}' declares a Python register module, but operator-directory "
                "plugins are JavaScript-only; package the plugin behind an installed "
                "metabrowser.plugins entry point"
            )
        if p.source.startswith("local:") and p.manifest.data_hook:
            problems.append(
                f"plugin '{p.name}' declares Python data hooks, but operator-directory "
                "plugins are JavaScript-only; package the plugin behind an installed "
                "metabrowser.plugins entry point"
            )
            continue
        for hook in p.manifest.data_hook:
            module_name, _, attr = hook.sidekick.partition(":")
            try:
                mod = importlib.import_module(module_name)
            except ImportError as exc:
                problems.append(
                    f"plugin '{p.name}' data_hook '{hook.route}': "
                    f"cannot import '{module_name}': {exc}"
                )
                continue
            if not hasattr(mod, attr):
                problems.append(
                    f"plugin '{p.name}' data_hook '{hook.route}': "
                    f"module '{module_name}' has no attribute '{attr}'"
                )
            elif not callable(getattr(mod, attr)):
                problems.append(
                    f"plugin '{p.name}' data_hook '{hook.route}': "
                    f"'{module_name}:{attr}' is not callable"
                )

    # Per-plugin: table source adapters and external_tool Python escape hatches import.
    for p in all_discovered_plugins:
        problems.extend(_table_source_problems(p))
        if not p.source.startswith("local:"):
            for tool in p.manifest.external_tools:
                for field_name, target_spec in (
                    ("capability_probe", tool.capability_probe),
                    ("semantics", tool.semantics),
                ):
                    if target_spec is None:
                        continue
                    module_name, _, attr = target_spec.partition(":")
                    try:
                        mod = importlib.import_module(module_name)
                    except ImportError as exc:
                        problems.append(
                            f"plugin '{p.name}' external_tool '{tool.id}' {field_name}: "
                            f"cannot import '{module_name}': {exc}"
                        )
                        continue
                    if not callable(getattr(mod, attr, None)):
                        problems.append(
                            f"plugin '{p.name}' external_tool '{tool.id}' {field_name}: "
                            f"'{target_spec}' is not callable"
                        )

    # Per-plugin: index.js exists.
    for p in _plugins_with_index_check(all_discovered_plugins):
        problems.append(p)

    # Cross-plugin: view keys stay clear of each other and the shell within a kind.
    problems.extend(_view_key_problems(result.plugins))

    providers = _provider_sections()
    plugin_problems = tuple(problems)
    # Where `--present` opens a target, and the app it would find (`cli/present.py`).
    from metabrowser.cli.present import doctor_open_in

    open_in = doctor_open_in()
    # The plugins, open_in, this metab, Git, and the two directories as checks
    # (`cli/doctor.py`); imported here, as the registry is, so `--version` loads none of it.
    from metabrowser.cli.doctor import doctor_checks, external_tool_checks

    availability_checks = tuple(
        availability.to_doctor_check(
            plugin_name=plugin.name,
            display_name=plugin.manifest.plugin.display_name,
        )
        for plugin, availability in result.all_plugins()
        if availability is not None and plugin.manifest.plugin.availability is not None
    )
    availability_check_ids = frozenset(check.id for check in availability_checks)
    tool_checks = external_tool_checks(
        include_capabilities=True,
        exclude_ids=availability_check_ids,
    )

    checks = doctor_checks(
        plugin_count=len(result.plugins),
        plugin_problems=plugin_problems,
        open_in=open_in,
        plugin_dirs=extra,
        disabled_plugin_count=len(result.disabled),
        extra_checks=(*availability_checks, *tool_checks),
    )
    # The text report's; `--plugins --json` carries each plugin's `requires`, and the
    # JSON report's checks are the macOS app's contract (`tests/golden/app-contract.txt`).
    requirements = requirement_details(result.plugins)
    # The plugins' problems are listed already; open_in's are its own, less any the config
    # check reports at their cause; the setup checks add one line each.
    open_in_check = checks[1]
    problems.extend(
        problem for problem in open_in.problems if ("problem", problem) in open_in_check.details
    )
    problems.extend(check.problem for check in checks[2:] if check.problem is not None)

    out = output if output is not None else OutputManager(CommandContext())
    if out.is_structured:
        report: dict[str, object] = {
            "ok": not problems,
            "plugin_count": len(result.plugins),
            "problems": problems,
            "open_in": open_in.section,
        }
        report.update((section.name, dict(section.report)) for section in providers)
        report["checks"] = [check.to_json() for check in checks]
        out.structured_data(report)
        if problems:
            raise typer.Exit(code=1)
        return

    # The plugin verdict and open_in's line say what their checks would, so the text
    # prints the other checks after the provider sections.
    setup = checks[2:]
    if problems:
        err_pal = out.stderr_palette
        typer.echo(
            err_pal.error(f"metab doctor: {len(problems)} problem(s):"),
            err=True,
            color=err_pal.enabled,
        )
        for problem in problems:
            typer.echo(f"  • {problem}", err=True, color=err_pal.enabled)
        _echo_requirements(requirements, err=True)
        _echo_sections(providers, setup, err=True, palette=err_pal)
        raise typer.Exit(code=1)

    # A run with a problem writes nothing to stdout, so the preference's line is part of
    # the answer of a clean one.
    out_pal = out.stdout_palette
    out.text(open_in.line)
    disabled_suffix = f" ({len(result.disabled)} disabled)" if result.disabled else ""
    out.text(out_pal.success(f"metab doctor: {len(result.plugins)} plugin(s) OK{disabled_suffix}"))
    _echo_requirements(requirements, err=False)
    _echo_sections(providers, setup, err=False, palette=out_pal)


def requirement_details(plugins: list[LoadedPlugin]) -> tuple[tuple[str, str], ...]:
    """The loaded plugins' dependency graph, one ``(plugin, "requires a, b")`` per
    plugin that declares ``requires``, in discovery order.

    Discovery has refused every plugin whose requirements cannot be met
    (``plugin_loader.discovery.resolve_requirements``), so each provider named here is
    loaded.
    """
    return tuple(
        (plugin.name, "requires " + ", ".join(plugin.manifest.plugin.requires))
        for plugin in plugins
        if plugin.manifest.plugin.requires
    )


def _echo_requirements(requirements: tuple[tuple[str, str], ...], *, err: bool) -> None:
    if requirements:
        typer.echo("plugin requirements:", err=err)
    for name, value in requirements:
        typer.echo(f"  {name}: {value}", err=err)


def _style_check_line(line: str, state: str, palette: Palette) -> str:
    if not palette.enabled:
        return line
    prefix, sep, rest = line.partition(f": {state}: ")
    if not sep:
        return line
    styled_state = (
        palette.success(state)
        if state == "ok"
        else palette.dim(state)
        if state == "info"
        else palette.warn(state)
        if state == "warning"
        else palette.error(state)
    )
    return f"{palette.bold(prefix)}: {styled_state}: {rest}"


def _echo_sections(
    providers: tuple[ProviderStatus, ...],
    checks: tuple[Check, ...],
    *,
    err: bool,
    palette: Palette | None = None,
) -> None:
    pal = palette if palette is not None else Palette(enabled=False)
    for section in providers:
        for line in section.lines:
            typer.echo(line, err=err)
    for check in checks:
        lines = check.lines()
        if lines:
            typer.echo(_style_check_line(lines[0], check.state, pal), err=err, color=pal.enabled)
        for line in lines[1:]:
            typer.echo(line, err=err, color=pal.enabled)


def _plugins_with_index_check(plugins: list[LoadedPlugin]) -> list[str]:
    """Return error messages for plugins whose index.js is missing on disk."""
    out: list[str] = []
    for p in plugins:
        if not (p.static_root / "index.js").is_file():
            out.append(f"plugin '{p.name}': index.js missing in {p.static_root}")
    return out
