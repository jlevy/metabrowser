---
type: is
id: is-01mbaphbc4natfwzayb5fz9ghn
title: "Layer 2: optional zero-metabrowser-dependency Python helper packages/metabrowser-backend/ and polyglot conformance tests"
kind: task
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies: []
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
created_at: 2027-01-02T07:58:56.896Z
updated_at: 2027-01-02T07:58:56.896Z
---
Create packages/metabrowser-backend/ (standalone pyproject.toml, BackendApp ASGI + stdlib loopback HTTP server, mandatory bearer auth, /_mb/health, /_mb/manifest, /_mb/static/*, hooks/log_adapter/table_source decorators, root-contained path helpers, --ready-file + --exit-on-eof CLI runner) and verify both Python and Node mock servers pass the conformance suite.
