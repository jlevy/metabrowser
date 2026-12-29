---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: The Issues Tab’s Host and Issue State Vocabulary

`static/issues-nav.js`, `static/issue-route.js`, and
`builtin_plugins/github/issue-state.js` run browserlessly against the production code
here: route parsing and formatting (`/issues`, `/issues?state=...`, `/issue/<n>`),
history action decisions, page host lifecycle, tab-address mapping, keyboard bindings in
the `issue-rows` scope, clean tab removal when `has_issues_enabled === false`, and the
canonical 3-way issue display state (`open`, `completed`, `not_planned`).

```console
$ node tests/dom/issues-nav-session.js
{
  "routeChecks": {
    "issuesHrefDefault": "/issues",
    "issuesHrefClosed": "/issues?state=closed",
    "issuesHrefAll": "/issues?state=all",
    "issueHref42": "/issue/42",
    "parseIssuesDefault": {
      "state": "open"
    },
    "parseIssuesClosed": {
      "state": "closed"
    },
    "parseIssuesInvalidState": {
      "state": "open"
    },
    "parseIssuesOther": null,
    "parseIssue42": {
      "number": 42
    },
    "parseIssueTrailingSlash": {
      "number": 42
    },
    "parseIssueZero": null,
    "parseIssueSubpath": null,
    "historyListFromNone": {
      "action": "list"
    },
    "historyListAlreadyList": null,
    "historyIssueFromList": {
      "action": "mount",
      "number": 12
    },
    "historyIssueSame": null,
    "historyHeldTarget": null
  },
  "hostLog": [
    "mount:list:c1",
    "push:/issue/101",
    "dispose:list:c1",
    "mount:issue:101:c2",
    "dispose:issue:101:c2"
  ],
  "addresses": [
    {
      "pathname": "/issues",
      "search": "",
      "active": "files",
      "parsed": {
        "page": null,
        "filter": "open"
      },
      "tab": "issues"
    },
    {
      "pathname": "/issues",
      "search": "?state=closed",
      "active": "issues",
      "parsed": {
        "page": null,
        "filter": "closed"
      },
      "tab": null
    },
    {
      "pathname": "/issue/101",
      "search": "",
      "active": "pulls",
      "parsed": {
        "page": 101,
        "filter": null
      },
      "tab": "issues"
    },
    {
      "pathname": "/view/README.md",
      "search": "",
      "active": "issues",
      "parsed": null,
      "tab": "files"
    },
    {
      "pathname": "/view/README.md",
      "search": "",
      "active": "files",
      "parsed": null,
      "tab": null
    },
    {
      "pathname": "/pulls",
      "search": "",
      "active": "issues",
      "parsed": null,
      "tab": null
    }
  ],
  "navLog": [
    "register:issues",
    "render:issue-list:filter=open",
    "setShown:true",
    "setCurrent:null:false",
    "pushHref:/issues?state=closed",
    "setFilter:open",
    "setCurrent:null:false",
    "pushHref:/issues?state=closed&q=crash&label=bug&density=compact",
    "home",
    "move:1",
    "move:-1",
    "edge:first",
    "edge:last",
    "activateRow",
    "disposeView",
    "remove:issues",
    "onDisabled"
  ],
  "issueStates": {
    "open": {
      "icon": "circleDot",
      "label": "Open"
    },
    "completed": {
      "icon": "circleCheck",
      "label": "Closed as completed"
    },
    "not_planned": {
      "icon": "circleSlash",
      "label": "Closed as not planned"
    }
  },
  "derivedStates": {
    "open": "open",
    "openReopened": "open",
    "closedCompleted": "completed",
    "closedNullReason": "completed",
    "closedNotPlanned": "not_planned",
    "closedDuplicate": "not_planned",
    "camelNotPlanned": "not_planned"
  }
}
? 0
```
