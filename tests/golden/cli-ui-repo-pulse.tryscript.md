---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Root View-Header Repository Standing and Repository Pulse Overview Panel

The root `.view-header` standing line (`RP-3 = A`, `static/view-header.js` and
`static/plugin-sdk-views.js`) and the `Repository Pulse` Overview panel (`RP-1 = B`,
`builtin_plugins/folder/repo-pulse-panel.js`, ordered ahead of `File Overview` via
`overview-registry.js`) share one `"git-pulse"` (`revision`-scoped) and one
`"repo-metadata"` (`repository`-scoped) projection in `mb.objects`. This browserless
session pins compact count formatting, standing badge/license/release/CI description and
provisional honesty, deterministic panel `order` sorting, pure local-Git vs GitHub pulse
descriptions, single-POST background refresh, idempotent same-revision updates,
image-preserving repaints, pin-switch scope isolation, and plain-folder zero-request
exclusion on the exact production modules.

```console
$ node tests/dom/repo-pulse-session.js
{
  "steps": [
    {
      "step": "root header describeRepoStanding and compact counts",
      "githubRootCheck": {
        "root": true,
        "subfolder": false,
        "none": false
      },
      "compactSamples": [
        [
          0,
          "0"
        ],
        [
          42,
          "42"
        ],
        [
          999,
          "999"
        ],
        [
          1000,
          "1k"
        ],
        [
          12400,
          "12.4k"
        ],
        [
          1250000,
          "1.3M"
        ]
      ],
      "ready": {
        "mode": "ready",
        "badges": [
          "Public:muted",
          "Archived:warning",
          "Template:muted"
        ],
        "forkParent": {
          "name": "upstream/demo",
          "url": "https://github.com/upstream/demo"
        },
        "counters": [
          {
            "key": "stars",
            "display": "12.4k",
            "label": "stars",
            "tooltip": "12,400 stars"
          },
          {
            "key": "forks",
            "display": "342",
            "label": "forks",
            "tooltip": null
          },
          {
            "key": "watchers",
            "display": "1.1k",
            "label": "watchers",
            "tooltip": "1,050 watchers"
          }
        ],
        "license": {
          "label": "MIT",
          "spdxId": "MIT",
          "href": "/view/LICENSE",
          "tooltip": "MIT License"
        },
        "latestReleaseTag": "v1.2.0",
        "ci": {
          "state": "success",
          "label": "Passing",
          "tone": "success",
          "icon": "circleCheck"
        }
      },
      "unsafeAndFailure": {
        "forkUrl": null,
        "releaseHref": null,
        "licenseLabel": "Custom License",
        "licenseSpdx": null,
        "ci": {
          "state": "failure",
          "label": "Failing",
          "tone": "error",
          "icon": "circleX"
        },
        "singularStar": "star"
      },
      "pendingCiTone": "warning",
      "provisionalModes": {
        "pendingCold": "pending",
        "pendingCounters": 0,
        "quietSignedOut": "quiet",
        "quietCounters": 0,
        "hiddenLocal": "hidden"
      },
      "renderedContainsSvgAndSummaryNumber": true
    },
    {
      "step": "panel order and pure describeRepoPulse (local Git vs GitHub)",
      "ordered": [
        "repo.pulse",
        "folder.file-overview",
        "folder.readme"
      ],
      "rejectedOrder": true,
      "timeframeSample": {
        "label": "Nov 2024 – Dec 2024",
        "duration": "43 days"
      },
      "communityFiles": [
        [
          "License",
          "/view/LICENSE"
        ],
        [
          "Contributing",
          "/view/CONTRIBUTING.md"
        ],
        [
          "Security",
          "/view/SECURITY.md"
        ],
        [
          "Code of Conduct",
          "/view/CODE_OF_CONDUCT.md"
        ]
      ],
      "local": {
        "state": "ready",
        "commitsDefault": 10,
        "commitsAll": 14,
        "showAllCommits": true,
        "shallowSince": "2024-06-01",
        "counts": [
          "branches:3",
          "tags:2"
        ],
        "cadenceHeights": [
          67,
          0,
          100
        ],
        "cadenceFirstTip": "Nov 11 – Nov 18, 2024: 4 commits (2 authors)",
        "contributorCount": 5,
        "contributorsTotal": 7,
        "recentKinds": [
          "commit:add pulse panel",
          "branch:Branch feature"
        ],
        "metadataNotice": false
      },
      "github": {
        "description": "Fast offline-first repository browser.",
        "homepage": {
          "url": "https://example.com/demo",
          "label": "example.com/demo"
        },
        "topics": [
          "git",
          "python"
        ],
        "hasRail": true,
        "counts": [
          "branches:3:none",
          "tags:2:none",
          "releases:3:https://github.com/octo/demo/releases",
          "pulls:2:/pulls",
          "issues:5:https://github.com/octo/demo/issues"
        ],
        "recentKinds": [
          "pull:/pull/41",
          "commit:/commit/abcdef1234567890abcdef1234567890abcdef12",
          "release:https://github.com/octo/demo/releases/tag/v1.2.0",
          "branch:/commit/1111111234567890abcdef1234567890abcdef12"
        ]
      },
      "failureNotice": {
        "showNotice": true,
        "severity": "error",
        "actionLabel": "Retry"
      },
      "signedOutNotice": false
    },
    {
      "step": "live shared projections, polling, idempotent repaint, image preservation, pin switch, plain folder",
      "sharedNoDuplicatePost": true,
      "initialGetBeforeAutoPost": true,
      "gitPulsePolledToReady": true,
      "idempotentSameRevisionDelta": 0,
      "standingContains124kBefore": true,
      "standingContains125kAfter": true,
      "avatarImgPreserved": true,
      "repoStillCachedAfterPin": 12500,
      "contributorEvictedAfterPin": true,
      "pulseRefetchedAfterPin": true,
      "metaNotRefetchedAfterPin": true,
      "subfolderResolved": null,
      "plainFolderResolved": null,
      "plainFolderExtraRequests": 0
    }
  ]
}
? 0
```
