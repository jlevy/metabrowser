---
cwd: ../..
sandbox: false
---
# Golden Test: `/pulls` Wide-Row Page and Pull-Request Object Bindings

The `/pulls` page (`builtin_plugins/github/pulls-page.js`) registers the `pull-request`
object type, the shared `pulls` collection, and the `("pull-request", "wide-row")` view
on `mb.objects`, then mounts inside the SDK view-header frame
(`mb.mountViewHeaderFrame`) over `mb.objects.mountList`. This browserless session pins
strict normalizer validation, pure `describePullWideRow` projections (branches, labels,
facets, ghost author, compact mode), in-place atomic facet updates preserving avatar
`<img>` identity, filter tab switching, and disposal.

```console
$ node tests/dom/github-pulls-page-session.js
{
  "steps": [
    {
      "step": "strict pull-request normalizer",
      "acceptedNumber": 42,
      "rejected": [
        {
          "label": "non-integer number",
          "error": "TypeError"
        },
        {
          "label": "invalid state",
          "error": "TypeError"
        },
        {
          "label": "missing base.ref",
          "error": "TypeError"
        },
        {
          "label": "non-array labels",
          "error": "TypeError"
        }
      ]
    },
    {
      "step": "pure describePullWideRow projections",
      "sameRepo": {
        "number": 42,
        "state": "open",
        "headLabel": "feat/item-42",
        "baseLabel": "main",
        "labelColor": "d73a4a",
        "labelTip": "Something broken",
        "changes": {
          "files": 3,
          "additions": 24,
          "deletions": 5,
          "exact": true
        },
        "readiness": {
          "verdict": "ready",
          "tone": "ok",
          "label": "Ready to merge"
        },
        "contributorId": "gh:ada"
      },
      "forkDraft": {
        "number": 41,
        "state": "draft",
        "authorName": "ghost",
        "headLabel": "forker/demo:patch-1",
        "baseLabel": "main",
        "density": "compact"
      }
    },
    {
      "step": "/pulls wide-row page mount, live facets preserving avatar <img>, filter tabs, and disposal",
      "headerTitle": "Pull Requests",
      "counterpartPage": "/pulls",
      "initialRowNumbers": [
        "#42",
        "#41"
      ],
      "avatarPreserved": true,
      "imgCreationsDeltaAfterFacets": 0,
      "changesText": "+31−7",
      "readinessVerdict": "ready",
      "closedRowNumbers": [
        "#9"
      ],
      "emptyAfterDispose": true
    }
  ]
}
```
