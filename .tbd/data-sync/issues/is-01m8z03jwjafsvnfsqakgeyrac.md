---
type: is
id: is-01m8z03jwjafsvnfsqakgeyrac
title: Make first-run CLI and GitHub setup discoverable and precise
kind: task
status: in_progress
priority: 2
version: 4
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z035mt0h2c1tv5q9zaswgt
hold: null
hold_until: null
created_at: 2026-12-03T22:23:54.769Z
updated_at: 2026-12-03T22:37:32.668Z
started_at: 2026-12-03T22:24:07.083Z
---
Trace Git/GitHub credential and metadata requirements, Doctor and native setup navigation. Correct README, installation and reference manuals, agent workflow and skill, and CLI help without changing runtime behavior. Add focused release fragment; use CI for disk-heavy verification because external scratch is unavailable.

## Notes

Implemented on codex/cli-first-github-onboarding at 3d752f8257e27be2a8ada347a0249987fcc784a7; PR https://github.com/jlevy/metabrowser/pull/1059. Traced GithubProvider.git_config/check_first_clone, gh_status scope handling, and CLI selection blocking states: public clones work without gh; private GitHub cache HTTPS uses gh credentials; missing/outdated gh or missing sign-in blocks uncached PR opens. README, installed manuals, agent skill, CLI help/golden, and native Setup wording updated. App minimum remains 0.16.0. Parent review addressed: authentication vs repository access, classic vs fine-grained token permissions, GitHub-only cache transport wording, and private GitHub URLs vs local private checkouts. Initial CI found a wrapped skill mutation anchor; accurate prose shortened to preserve it. Pinned Flowmark 0.3.2 and diff checks pass. Python/Swift/full gates delegated to hosted CI because required external scratch is absent; final CI 47219026880 and macOS 47219026823 running. Guided review YAML/pins/ranges checked; runtime readback requires an available cache. Awaiting CI and parent review; do not merge here.
