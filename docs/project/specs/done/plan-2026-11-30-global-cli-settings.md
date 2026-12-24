# Plan for Global CLI Settings and Inventory Capacity

**Date:** 2026-11-30

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done — Shipped in #1056 (`mb-ctmg` closed) and unified with `open_in` and
`present_browser` under `metab config` in #1169 and #1170.

## Goal

Give operators one way to discover and change Metabrowser settings from the CLI. The
first setting is `inventory_max_files`, the coverage budget for a newly indexed root.
The built-in default serves installations that have never set a budget, and Metabrowser
leaves those installations’ configuration untouched.

The budget bounds retained index data and discovery work.
Real cost depends on path lengths, the tree shape, cached projections, and the other
servers running on the machine.
A workstation with more memory can use a higher budget.
Startup time and whole-tree delivery can still limit usability, which the
[load-time plan](../active/plan-2026-08-21-load-time-performance.md) measures.

## CLI and Storage

```shell
metab --settings
metab --settings --json
metab --settings --set inventory_max_files 750000
metab --settings --reset inventory_max_files
```

The listing shows each public setting, its built-in default, its effective value, where
that value came from, and which operation it affects.
Both listing formats come from the same definitions.
Use the existing private operator configuration and its path lookup.
A folder’s contents and its web requests have no authority to expand the host’s
inventory budget.

Store only values an operator selected that differ from the built-in defaults.
Reading settings and resetting an absent value create no configuration entry.
Setting a value to its default removes its override.
After a reset the next release’s default applies if it changes.
Update one setting at a time using the existing lock and atomic write, preserving other
configuration fields.
If a hand-edited value is invalid, report which setting needs attention.
The CLI reset can remove that one value without discarding the rest of the record.

## Code and Runtime

A small declarative table defines each setting’s name, type and validation, built-in
default, help, and scope.
The CLI and runtime consumers share those definitions.
Add a declaration and consumer when a new operator choice is needed.
The first change uses the existing configuration file without migrating unrelated
preferences.

Resolve the configured budget once for a new inventory or revision source and carry the
effective value into file discovery and the coverage it reports.
An existing server sees a new budget after restart.
An absent, unsafe, or unavailable operator configuration leaves inventory consumers on
the code default without writing or repairing storage.
Explicit settings inspection reports storage failures and their remedies; malformed YAML
and invalid present overrides remain errors.
Retain established explicit per-walk bounds.
Projection page sizes and rendering safeguards have their own costs and continue to be
governed by the owning subsystems.

## Acceptance

Land the registry, CLI, first setting, and documentation together.

- Show the default in text and JSON with an absent config file.
  Prove that reading, resetting, or explicitly choosing the default leaves it absent.
- Set, read, and reset an override while preserving unrelated user settings.
  Exercise invalid names, out-of-range or nonnumeric values, and recovery from an
  invalid hand edit.
- Show that local discovery and its reporting use the selected budget, that existing
  navigation and Git revision behavior stay correct, and that a walk’s explicit override
  still takes precedence for that walk.
- Update the README and CLI guide to explain how to raise the default, how the cap
  affects coverage, and how to measure time and memory.
  Keep the [scale benchmark](../../../benchmark-scale.md) as the reference for measured
  performance on large trees.
- Pin the CLI behavior in a golden transcript and run the project’s handoff gate.

## References

- [Command line](../../../reference-cli.md)
- [Scale benchmark](../../../benchmark-scale.md)
- [Inventory provider](../../architecture/arch-inventory-provider.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
