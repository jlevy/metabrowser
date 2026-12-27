---
type: is
id: is-01m8q4j300m6cdf5h4qf3dskqj
title: "gui-demo: clean scenario format and one-command regenerate"
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
labels: []
dependencies:
  - type: blocks
    target: is-01m8q4j7q9v3vtnsrwjyc71xsp
  - type: blocks
    target: is-01m8q4j9qgexfz4p89pz55607v
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-11-30T21:07:48.861Z
updated_at: 2026-12-27T15:42:12.137Z
closed_at: 2026-11-30T22:13:20.108Z
close_reason: SoftSchema scenario records, generated schemas with drift check, make.mjs SCENARIO and --check, scenarios/README.md (9a48814ac).
resolution: null
duplicate_of: null
---
Scenarios become SoftSchema frontmatter-md records (contract metabrowser.gui-demo:Scenario/v1, envelope scenario, status enforced): the structured steps and a video: block (backend, camera, frame on/off, output) in the frontmatter, and reader-facing prose (purpose, notes and instructions for editors, how to regenerate) in the Markdown body, which no code parses. One schema source: the zod model generates scenarios/scenario.schema.yaml, with a drift check. Both engines accept every scenario (Node loader with zod; softschema validate --require structural). make.mjs takes the scenario positionally and regenerates exactly that video, with flag overrides; make.mjs --check validates without filming. scenarios/README.md documents the record format, every field, verb, target, wait, caption, zoom, chapter, and how to edit and regenerate. Plain commands and files, usable by any agent or person.
