---
type: is
id: is-01m8z03jwjafsvnfsqakgeyrac
title: Make first-run CLI and GitHub setup discoverable and precise
kind: task
status: closed
priority: 2
version: 6
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z035mt0h2c1tv5q9zaswgt
hold: null
hold_until: null
review: null
created_at: 2026-12-03T22:23:54.769Z
updated_at: 2026-12-03T22:54:25.971Z
started_at: 2026-12-03T22:24:07.083Z
closed_at: 2026-12-03T22:54:25.970Z
close_reason: "Merged as PR #1059 after independent review and passing Linux/native hosted gates; exact head, merge, guide verification, and local validation limits recorded in notes."
resolution: null
duplicate_of: null
---
Trace Git/GitHub credential and metadata requirements, Doctor and native setup navigation. Correct README, installation and reference manuals, agent workflow and skill, and CLI help without changing runtime behavior. Add focused release fragment; use CI for disk-heavy verification because external scratch is unavailable.

## Notes

Completed PR https://github.com/jlevy/metabrowser/pull/1059 at reviewed head 12dc4a3b4039bc1df6cc768f5404d445cbe2b902, merged by the parent as 28090b08d9a6b988037e3814d331798a95670e8e on 2026-12-03. README, installed manuals, agent skill, CLI help/golden, native Setup wording, and both product fragments now state the CLI-first dependency and authentication boundary. Public clones need no gh sign-in; private GitHub cache URLs use gh credentials; accepted GitHub SSH/scp spellings normalize to HTTPS; fresh PR metadata needs authentication plus repository permissions. Distinguishes auth status from access verification and classic token scopes from fine-grained/App permissions. Current app CLI minimum remains 0.16.0. All review findings resolved; independent review recorded at https://github.com/jlevy/metabrowser/pull/1059#pullrequestreview-6179885663. Pinned Flowmark 0.3.2 through make format-markdown, formatter --check, and git diff --check passed. Hosted CI https://github.com/jlevy/metabrowser/actions/runs/47219747772 and native https://github.com/jlevy/metabrowser/actions/runs/47219747701 both succeeded at exact reviewed head, including user-guide values, installation requirements, skill commands, docs discipline, CLI goldens, admitted Git, native live tests, app build, image checks, and release rehearsal. Local full verification stayed deferred because required external scratch is absent. Guide YAML, pins, and ranges checked locally; parent verified the published guide through the production parser at exact head. Live route readback was not run under the scratch constraint. Parent authorized closure after merge; no implementation work remains.
