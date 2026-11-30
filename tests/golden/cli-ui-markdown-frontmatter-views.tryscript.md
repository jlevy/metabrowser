---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: Markdown frontmatter views

## Test: switch frontmatter and independently opened code fences between views

```console
$ node tests/dom/markdown-frontmatter-views-session.js
[
  {
    "article": "trusted",
    "tabs": [
      "Values",
      "Tree",
      "Source"
    ],
    "onDocumentOpen": "Values",
    "disclosure": "Expand roles: [host, editor] (2 items)",
    "opened": [
      [],
      [
        "roles"
      ],
      [
        "roles"
      ],
      [
        "roles"
      ]
    ],
    "leaf": {
      "key": "title",
      "value": "Workshop"
    },
    "row": "roles: [host,\r\n editor]",
    "copied": "[host,\r\n editor]",
    "prose": "Readable prose"
  },
  {
    "article": "sanitized",
    "tabs": [
      "Values",
      "Tree",
      "Source"
    ],
    "onDocumentOpen": "Values",
    "disclosure": "Expand roles: [host, editor] (2 items)",
    "opened": [
      [],
      [
        "roles"
      ],
      [
        "roles"
      ],
      [
        "roles"
      ]
    ],
    "leaf": {
      "key": "title",
      "value": "Workshop"
    },
    "row": "roles: [host,\r\n editor]",
    "copied": "[host,\r\n editor]",
    "prose": "Readable prose"
  }
]
{
  "reads": [
    [
      4,
      "Table"
    ],
    [
      11,
      "Table"
    ],
    [
      11,
      "Tree"
    ],
    [
      11,
      "Source"
    ]
  ],
  "source": "\r\n{\"key\": null}\r\n"
}
{
  "standalone": "@pin:notes/data.yaml",
  "excerpt": "Source",
  "unavailableExcerpt": "@pin:article.md",
  "staleTabReplyDiscarded": true,
  "scrollportTabStop": {
    "defaultPanel": true,
    "unavailablePanel": true,
    "focusesScrollport": true
  },
  "pendingScrollportFocus": {
    "Tree": {
      "ready": "scrollport",
      "movedAway": "outside",
      "failed": "panel"
    },
    "Source": {
      "ready": "scrollport",
      "movedAway": "outside",
      "failed": "panel"
    }
  }
}
? 0
```
