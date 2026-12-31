---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Preview Surface Retention Store

The shell wraps each active and staged preview inside a `.preview-surface-host` under
`#preview-pane` and retains recently viewed file and folder surfaces through
`static/surface-store.js` (`window.MetabrowserSurfaceStore`).
`tests/dom/file-surface-retention-session.js` runs the production store, compositor,
main tabs, and verbatim `app.js` file-navigation functions to pin clean and 304 resumes,
scroll preservation, live invalidation, non-retainable disposal, and Home pin clearing.
`tests/dom/surface-store-session.js` pins the store’s standalone invariants: composite
weight measurement, claim-bound commits and resumes, single re-entrant disposal,
two-tier connected and detached budgets with tab pins, dependent-path dirty marking,
cold-boot adoption, and bfcache `pagehide`/`pageshow` hooks.

The GitHub session alternates issues and pull requests with large comments through the
same store. It records estimated response sizes, how many pages stay resident, and
whether a discussion that grows beyond the per-page limit is released on leave.

```console
$ node tests/dom/github-surface-retention-session.js --discussion-budgets
{
  "chargedKiB": [
    515,
    523,
    515,
    523,
    515
  ],
  "counts": [
    1,
    2,
    2,
    2,
    2
  ],
  "oversizedDisposed": true
}
? 0
```

```console
$ node tests/dom/file-surface-retention-session.js
{
  "ok": true,
  "requests": 8,
  "renderCounts": {
    "md:rendered:docs/guide.md": 2,
    "text:source:src/app.py": 1,
    "pdf:preview:spec.pdf": 1,
    "html:preview:demo.html": 1,
    "folder:overview:": 2,
    "folder:treemap:": 2,
    "folder:asyncLazy:": 1
  },
  "mathRefreshCalls": 1,
  "liveLog": {
    "streams": 1,
    "rows": [
      "after idle"
    ],
    "closedOnLeave": true
  },
  "partialDocuments": {
    "firstDuringRetry": "Partial",
    "secondError": "Could not load more content. Select Load more to try again.",
    "activeError": "Could not load more content. Select Load more to try again."
  },
  "addressedDocuments": {
    "cold": "rendered",
    "source": "source",
    "retained": "rendered",
    "validated": "rendered"
  },
  "pendingDocumentDestinations": [
    {
      "hold": "response",
      "initial": "L1",
      "deliveries": [
        [
          "install",
          "rendered"
        ]
      ]
    },
    {
      "hold": "assets",
      "initial": "L1",
      "deliveries": [
        [
          "install",
          "rendered"
        ]
      ]
    },
    {
      "hold": "response",
      "initial": "install",
      "deliveries": [
        [
          "L1",
          "source"
        ]
      ]
    },
    {
      "hold": "assets",
      "initial": "install",
      "deliveries": [
        [
          "L1",
          "source"
        ]
      ]
    }
  ]
}
? 0
```

```console
$ node tests/dom/surface-store-session.js
{
  "helpersAndWeight": {
    "ok": true,
    "weight": {
      "domNodes": 2,
      "rawPayloadBytes": 4096,
      "backingBytes": 100000
    }
  },
  "claimBoundTransitions": {
    "ok": true,
    "events": [
      "syncPane",
      "activated:file::a.py",
      "suspend:a:commit",
      "syncPane",
      "activated:pull:42",
      "suspend:pr:resume",
      "resume:a:true:false",
      "syncPane",
      "activated:file::a.py",
      "suspend:a:resume",
      "resume:pr",
      "syncPane",
      "activated:pull:42"
    ]
  },
  "singleDisposalAndReentrancy": {
    "ok": true,
    "disposeErrors": 2
  },
  "twoTierBudgets": {
    "ok": true,
    "evictedKeys": [
      "file::f1",
      "file::f2",
      "file::f3",
      "pulls:list",
      "file::huge",
      "issues:list"
    ],
    "stats": {
      "activeKey": null,
      "stagedKey": null,
      "totalSurfaces": 1,
      "connectedSurfaces": 1,
      "detachedSurfaces": 0,
      "connectedDomNodes": 1,
      "totalDomNodes": 1,
      "totalRawPayloadBytes": 0,
      "totalBackingBytes": 0,
      "pinnedKeys": {},
      "budgets": {
        "maxConnectedSurfaces": 2,
        "maxConnectedDomNodes": 50,
        "maxRetainedSurfaces": 4,
        "maxRetainedDomNodes": 200,
        "maxRetainedRawBytes": 1000,
        "maxRetainedBackingBytes": 10000,
        "maxSingleSurfaceDomNodes": 100,
        "maxSingleSurfaceRawBytes": 600
      }
    }
  },
  "markDirtyDependentPaths": {
    "ok": true
  },
  "coldBootAndBfcache": {
    "ok": true,
    "coldEvents": [
      "cold:suspend:commit",
      "cold:dispose"
    ],
    "mainEvents": [
      "main:suspend:bfcache",
      "main:resume:bfcache:false:true"
    ]
  },
  "resumeSameEntryAndThrowRecovery": {
    "ok": true
  },
  "mountUnmanagedAndEvictFile": {
    "ok": true
  },
  "resumeScrollOrdering": {
    "ok": true,
    "order": [
      "suspend:b:scroll=720",
      "beforeResume:bSaved=720",
      "resume:a:scroll=480",
      "suspend:a:scroll=99",
      "resume:b:scroll=99"
    ]
  },
  "allowlistStageAndMeta": {
    "ok": true
  },
  "bfcacheAncestorAndWeightCache": {
    "ok": true
  },
  "compositeWeightTrim": {
    "ok": true,
    "pullATrimCalls": 2,
    "pullBTrimCalls": 1,
    "buggyTrimCalls": 8
  },
  "trimThrowReentrancyAndUnannouncedGrowth": {
    "ok": true
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
