---
type: is
id: is-01m8q4j300m6cdf5h4qf3dskqj
title: "gui-demo: clean scenario format and one-command regenerate"
kind: task
status: open
priority: 2
version: 3
labels: []
dependencies:
  - type: blocks
    target: is-01m8q4j7q9v3vtnsrwjyc71xsp
  - type: blocks
    target: is-01m8q4j9qgexfz4p89pz55607v
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-11-30T21:07:48.861Z
updated_at: 2026-11-30T21:08:10.524Z
---
A video: block in each scenario (backend, camera, frame on/off, output name) so 'node explorations/gui-demo/make.mjs scenarios/quick.yaml' regenerates exactly that video; CLI flags override. Positional scenario argument; make.mjs --check validates the scenario and targets without filming. scenarios/README.md documents every field, verb, target reference, wait, caption, zoom, and chapter, and how to edit a script and regenerate. Plain commands and files only, usable by any agent or person.
