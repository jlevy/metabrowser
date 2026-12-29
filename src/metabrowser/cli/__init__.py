"""Metabrowser command-line interface for the canonical `metab` script.

`metab` is a subcommand CLI organized around verbs and resource groups:

* `metab open TARGET`: hand off a folder, file, or GitHub URL to the macOS app or browser.
* `metab serve TARGET`: launch the local web UI in the foreground.
* `metab remote HOST PATH`: SSH-tunnel into a remote `metab serve` server.
* `metab fetch URL`: acquire a Git source into the cache without serving.
* `metab show SELECTION` / `metab api ROUTE` / `metab walk TARGET` / `metab diff SPEC`:
  in-process inspection without a listening server.
* `metab config` / `metab cache` / `metab recent` / `metab plugins` / `metab logs`:
  resource management groups.
* `metab doctor` / `metab check TARGET` / `metab docs [TOPIC]` / `metab help`:
  diagnostics, smoke checks, manuals, and command help.

The `metabrowser` compatibility alias uses the same entry point.
See `metabrowser.cli.app` for subcommand registration and dispatch.
"""
