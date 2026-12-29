---
cwd: ../..
sandbox: false
---
# Golden Test: Shared Object List Host

The shared object list host (`static/object-list.js`, reached via
`mb.objects.mountList`) provides variable-height viewport windowing that keeps focused
and current rows mounted, compact unwindowed Overview slices with `limit` and
`density: "compact"`, both vertical keyboard contracts (`enter` for pane lists and
`move` for navigation-pane lists), row disclosures, section grouping, automatic in-place
updates preserving focus, open disclosures, unchanged avatar `<img>` nodes, and scrolled
anchor positions, delayed loading skeletons, single-logged header fallback when a
registered view throws, and full disposal.

```console
$ node tests/dom/object-list-session.js
{
  "steps": [
    {
      "step": "variable-height windowing protects focused and current rows",
      "totalHeight": 5070,
      "firstKept": true,
      "lastKept": true,
      "mountedCount": 9,
      "gapCount": 3
    },
    {
      "step": "compact unwindowed Overview slice honors limit and density",
      "renderedCount": 2,
      "hasCompactClass": true,
      "hasUnwindowedClass": true,
      "seenDensities": [
        "compact",
        "compact"
      ]
    },
    {
      "step": "pane keyboard contract, disclosure, sections, and in-place live update",
      "modifierChordsUntouched": true,
      "expandedAfterRight": [
        "pull-request\u00001"
      ],
      "activationsAfterJ": 0,
      "activationsAfterEnter": [
        {
          "id": "2",
          "replace": false
        }
      ],
      "focusPreserved": true,
      "disclosurePreserved": true,
      "avatarNodePreserved": true,
      "sectionHeadingNodePreservedOnPrepend": true,
      "imgCreations": 4,
      "sectionHeadings": [
        "Today",
        "Earlier"
      ]
    },
    {
      "step": "nav move activation, single-logged throwing-view fallback, and disposal",
      "moveActivations": [
        {
          "id": "11",
          "replace": true
        }
      ],
      "loggedErrorCount": 1,
      "fallbackHasTitle": true,
      "disposedContainerEmpty": true
    },
    {
      "step": "loading skeleton delay and scrolled live-prepend anchor preservation",
      "skeletonsImmediate": 0,
      "skeletonsAfterDelay": 5,
      "scrollTopAfterPrepend": 400
    },
    {
      "step": "disclosure initialization on mount/remount and fresh object/position closures",
      "initialDisclosureClean": true,
      "row1UnmountedWhileFar": true,
      "remountedExpandedWithChildren": true,
      "labelUpdated": true,
      "becameExpandableAndClicked": true,
      "storeUpdateUsedFreshPosition": true
    },
    {
      "step": "virtualized scroll avoids rebuilds/repaints and large prepend keeps viewport populated",
      "scrollDelta": {
        "describeDelta": 0,
        "updateDelta": 0,
        "sectionOfDelta": 0,
        "collectionRowsDelta": 0
      },
      "spacerReused": true,
      "sectionHeadingsMeasured": true,
      "scrollTopAfterLargePrepend": 1000,
      "anchorMountedImmediately": true
    },
    {
      "step": "interactive target guards, single focus callback, J/K, pending cleanup, setCurrent, and href safety",
      "sanitizedUnsafeHref": true,
      "interactiveTargetsIgnored": true,
      "focusChangesForJThenK": [
        "2",
        "1"
      ],
      "focusedAfterCollapse": "pull-request\u00003",
      "hiddenFocusRejected": true,
      "offscreenCurrentMounted": true,
      "childrenImmediatelyOnPending": 0,
      "nativeEnterPrevented": false,
      "parentKeysDistinct": true
    },
    {
      "step": "clamping scrollTop preserves anchor and viewport on live prepend near bottom",
      "preScrollHeight": 1000,
      "postScrollHeight": 1250,
      "scrollTopAfterBottomPrepend": 1100,
      "anchorMountedAtBottom": true,
      "bottomRowsMounted": true
    },
    {
      "step": "windowed labeled disclosures remeasure dynamically, preserve focus/scroll, and virtualize inline dividers",
      "dividerRendered": true,
      "labeledToggleOk": true,
      "heightBeforeExpand": 600,
      "heightAfterSyncExpand": 640,
      "heightAfterAsyncExpand": 740,
      "heightAfterCollapse": 1100,
      "focusKeptOnToggleAfterSync": true,
      "focusKeptOnToggleAfterAsync": true,
      "scrollBeforeAppend": 260,
      "scrollAfterAppend": 260,
      "heightAfterAppend": 1240
    }
  ]
}
? 0
```
