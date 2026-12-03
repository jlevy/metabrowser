---
type: is
id: is-01m8z03jwjafsvnfsqakgeyrac
title: Make first-run CLI and GitHub setup discoverable and precise
kind: task
status: in_progress
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z035mt0h2c1tv5q9zaswgt
hold: null
hold_until: null
created_at: 2026-12-03T22:23:54.769Z
updated_at: 2026-12-03T22:30:56.320Z
started_at: 2026-12-03T22:24:07.083Z
---
Trace Git/GitHub credential and metadata requirements, Doctor and native setup navigation. Correct README, installation and reference manuals, agent workflow and skill, and CLI help without changing runtime behavior. Add focused release fragment; use CI for disk-heavy verification because external scratch is unavailable.

## Notes

Implemented on codex/cli-first-github-onboarding at 939b4dcaf1a2ad324e0d269a00d0a4bc5f83eb85; PR https://github.com/jlevy/metabrowser/pull/1059. Traced GithubProvider.git_config/check_first_clone and CLI selection blocking states: public clones work without gh; private HTTPS uses gh credentials; missing/outdated gh or missing sign-in blocks uncached PR opens. README, installed manuals, agent skill, CLI help/golden, and native Setup wording updated. App minimum remains 0.16.0. Pinned Flowmark 0.3.2 and diff checks pass. Python/Swift/full gates delegated to hosted CI because required external scratch is absent. Guided review YAML/pins/ranges checked; runtime readback requires an available cache. Awaiting CI and parent review; do not merge here.
