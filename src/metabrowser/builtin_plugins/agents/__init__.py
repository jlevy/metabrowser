"""The ``agents`` plugin: coding-agent logs, and operational visibility into agent homes.

The plugin owns the JSONL log adapters and the Log, Charts, and Raw JSON views of an
agent log (:mod:`.adapters`, :mod:`.sidekick`, the manifest's JavaScript and CSS), and
the provider layer for Claude Code, Codex, Antigravity, and Gemini CLI homes: the shared
model (:mod:`.model`), the event kinds and mapping tables (:mod:`.kinds`), the
:mod:`.providers` registry, and one provider per agent (:mod:`.claude`, :mod:`.codex`,
:mod:`.antigravity`, :mod:`.gemini`).
The manifest's ``[plugin] register`` names :mod:`.adapters`, so plugin discovery imports
it, which registers the adapters. The plugin uses ``metabrowser.plugin_api`` and the
host's internal parser factory to project charts from registered adapters.
See ``docs/project/specs/active/plan-2026-11-19-agent-operations-views.md``.
"""
