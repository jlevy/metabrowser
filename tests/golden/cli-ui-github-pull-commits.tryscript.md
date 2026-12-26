---
sandbox: false
cwd: ../..
---
# Golden test: PR Commits tab and single-commit view

Exercises the production `builtin_plugins/github/pull-commits-view.js` module directly
in Node: day-grouped commit rows, inline body and trailer disclosure, head check status
pill, prefix commit hash resolution, single-commit `Prev`/`Next` navigation, diff plugin
mount against `GET /api/plugin/github/pull-commit-comparison`, clean diff disposal on
navigation, and automatic `POST /api/plugin/github/pull-commits-refresh` on absent
state.

## Test: Browser UI: PR Commits Tab and Single-Commit View

```console
$ node tests/dom/github-pull-commits-session.js
{
  "dayHeadings": [
    "Commits on Dec 23, 2026",
    "Commits on Dec 24, 2026"
  ],
  "rowCount": 3,
  "checksPills": [
    "9/10"
  ],
  "requests": [
    "GET /api/plugin/github/pull-commits?number=7"
  ],
  "routeNav": [
    "commit:3333333",
    "list"
  ],
  "diffEvents": [
    "assets:diff",
    "mount:/api/plugin/github/pull-commit-comparison?number=7&revision=2222222333333344444445555555666666677777",
    "dispose:2222222",
    "assets:diff",
    "mount:/api/plugin/github/pull-commit-comparison?number=7&revision=3333333444444455555556666666777777788888",
    "dispose:3333333"
  ],
  "detail2": {
    "index": 1,
    "prev": "1111111",
    "next": "3333333"
  },
  "detail3": {
    "index": 2,
    "prev": "2222222",
    "next": null
  },
  "absentRequests": [
    "GET /api/plugin/github/pull-commits?number=99",
    "POST /api/plugin/github/pull-commits-refresh"
  ]
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
