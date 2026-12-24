- Added systematic `--format text|json|yaml` output handling (with `--json` and `--yaml`
  shorthands) across every structured `metab` command, backed by a shared serializer in
  `cli/core/output.py` that lazy-imports PyYAML only when YAML is requested, rejects
  conflicting format flags with exit `2`, and disables ANSI color for structured output.
  See [Command Line](docs/reference-cli.md#the-shape-of-a-command).

- Redesigned `metab plugins list` to display a right-aligned `HOOKS` count instead of a
  wide comma-separated route list so the table fits cleanly within 88 columns with no
  trailing whitespace, added `-v`/`--verbose` for wrapped hook route names, and applied
  semantic ANSI colorization (TTY / `--color always` only) via a shared, sanitized table
  renderer across CLI text outputs.
