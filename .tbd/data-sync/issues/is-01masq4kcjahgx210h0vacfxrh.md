---
type: is
id: is-01masq4kcjahgx210h0vacfxrh
title: Fail the test that leaves its stand-in in a module it first imported
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T17:42:22.354Z
updated_at: 2026-12-27T15:41:44.352Z
---
A test that replaces a function with monkeypatch.setattr while the code under test makes the process's first import of a module that does `from x import f` leaves the stand-in in that module for the rest of the pytest worker. Later tests then fail or pass by which files share a worker (mb-gy3u: two tests, three CI runs).

Three tests did it and are fixed in pull request 1251 by importing the module first: test_layer5_budget_slots_warming (pull_stacks_route), test_link_preview_providers_session (repo_metadata), test_checkout_overlay (updates.sources). Found by running each of the 302 parallel-tier files that use monkeypatch alone, with a plugin that lists, after each test, modules of metabrowser first imported during it whose attributes are (by identity) a value the test patched in. The serial and Chrome tiers were not looked at.

Structural fix: the same check as a fixture or hook in tests/conftest.py that fails the test that leaks, naming the module and the attribute. Per test it costs one set of sys.modules and one difference. A test in a shared worker shows the leak only if it makes the first import, so CI's order still decides when it is seen; it then names the culprit and not a victim.
