---
type: is
id: is-01m8amwjx1z7rpzb8emdknjxk1
title: "softschema plugin: folder table source, collection index cache, overview and record view"
kind: feature
status: in_progress
priority: 2
version: 29
spec_path: docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md
refs:
  - kind: branch
    url: https://github.com/jlevy/metabrowser/tree/codex/softschema-folder-tables
    at: 2026-11-26T17:55:35.181Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/915
    at: 2026-11-27T09:59:04.004Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
child_order_hints:
  - is-01m8cn7n1bbgy9zg7smznv96ec
  - is-01m8cn7nq8m5dye6fazv28kz21
  - is-01m8cn7pfer7dn5f1em8t8xhv8
  - is-01m8cn7q1vmcb79egjcc9bqp7f
  - is-01m8cn7qmjcfyf6gzgk54se1fe
  - is-01m8cn7rkh3hmx5phmv0f35nf1
  - is-01m8cna41ywe1mr8tdpade6jb1
  - is-01m8cnf3htjx8gp16bqgxjxjdw
  - is-01m8cnf48z3vjgkfbxsv2kpstt
  - is-01m8cnf4sgyjn4q4psvp77emx2
  - is-01m8cst8y0jqwef2tg9smftat0
  - is-01m8ctvd3r5ssyqej829fb9e4p
  - is-01m8ctxpd2vdvtg95603q1w194
  - is-01m8f49kq04py2wyaa4wk6vnkn
  - is-01m8f4hzxee1qc6gntjqvsd63f
  - is-01m8f5e6kyyapa5v5whqgz8j8y
  - is-01m8hgz7pwbvvzkr2re1h7bwgn
  - is-01m8hkkxbrn4mfd595bnz5fvs0
  - is-01m8mzxrt4x1dha1wzc8gh2cqd
hold: null
hold_until: null
created_at: 2026-11-26T00:43:02.432Z
updated_at: 2026-11-30T01:08:19.869Z
started_at: 2026-11-26T17:54:36.329Z
---
Phase 3: fixture collection with every bad-record kind; core folder table source (offer, directory TableHandle, table query key, indexing page reason); builtin_plugins/softschema over the upstream API with a SQLite index in the plugin cache and a single-flight builder; references from learned ID prefixes; collection route; overview and SoftSchema record view; goldens, parity rows, map, changelog.

## Notes

The bounded in-memory preview is verified through the real Universe table routes. First-phase coverage, detail, and released-dependency rollout have separate beads. The later schema catalog, disk projection, row-level refresh, and 100K-to-millions continuous scrolling are planned under separate child beads.

PR #915 is the reviewed collection layer in formal Metabrowser stack #916. Its built wheel served 4,971 Universe records across 18 tables with the checksummed SoftSchema #79 CI wheel. One-file refresh used one content read and updated the table row and open record. Published SoftSchema 0.10.0 and a fresh locked verification run remain the rollout gate under mb-r7zc.

Nov 29 CLI smoke on a local Universe checkout (published SoftSchema 0.10.0): cold index reached a complete 577-record People table after 52 s with the standard parser and 23 s with the locked YAML accelerator. Progress reached 5,472 paths after discovery and stayed there during parse and binding. The normal table route returned the first 100 of 577 rows. Warm reopen was ready on the next two-second poll. The parse-progress API remains tracked by mb-9qud and the separate cached Git acceptance by mb-c0j0.
