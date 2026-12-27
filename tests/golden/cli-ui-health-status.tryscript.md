---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Cloud Status and Activity Popover

The Cloud Status button (`#nav-network-btn`) and its body-portaled popover
(`#network-status-panel`) live in `static/health-status.js`, loaded in `shell-tools`
with zero eager startup bytes.

Two health planes are aggregated independently: Plane A tracks the browser’s reach to
the local Metabrowser server (EventSource state and local fetch health), and Plane B
tracks upstream connectivity (`GET /api/health`, `navigator.onLine`, and registered
health providers). On a plain local folder with no remote providers, losing browser
internet access keeps the status online as long as Plane A is healthy.

The calm 12-bar completed-history header thumbnail (left of the sculpted 3-puff cumulus
status-colored Cloud icon, with no live bar or divider) and full-width 24-bar popover
meter (configured via `ACTIVITY_BUCKET_S`: 23 gliding history bars plus 1 unboxed
regular live bar separated by a clean gap) drive a phase-locked leftward conveyor
(`createActivityConveyor`) with stacked Local, Remote API, and Error bars, a 3-swatch
legend paired with a fixed-width active/idle pill below the bars, rolling totals
(`ACTIVITY_WINDOW_S`) and live transfer speeds (`ACTIVITY_RATE_WINDOW_S`) with
color-coded received (`↓`) and sent (`↑`) bandwidth, an offline palette shift, constant
height across tab switches, and 0% idle CPU. Hover tooltips are pointer-only and never
update while open. Clicking the button lazily loads the `event-log` plugin’s live
minibrowser (`GET /api/event-log/view/{timeline|errors|kinds|slowest}`), wires menu
dismissal through `metabrowser.menus.dismissible`, supports the `GitHub API` tab and
full-viewport log overlay, and integrates offline Refresh probes in
`static/refresh-plan.js`.

`tests/test_health_status_session.py` holds the transcript to its invariants.

```console
$ node tests/dom/health-status-session.js
{
  "steps": [
    {
      "step": "describeHealth aggregates Plane A and Plane B with plain-folder invariant",
      "cases": [
        {
          "name": "plain folder online",
          "level": "online",
          "label": "Online",
          "defaultTab": "timeline",
          "manualOffline": false,
          "summary": "Connected to this local folder.",
          "detailLines": []
        },
        {
          "name": "plain local folder invariant (navigator offline stays online)",
          "level": "online",
          "label": "Online",
          "defaultTab": "timeline",
          "manualOffline": false,
          "summary": "Connected to this local folder.",
          "detailLines": []
        },
        {
          "name": "folder with remote provider offline",
          "level": "offline",
          "label": "Offline",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "Remote updates are unavailable. Local files stay available.",
          "detailLines": [
            "GitHub is offline."
          ]
        },
        {
          "name": "mirror online",
          "level": "online",
          "label": "Online",
          "defaultTab": "timeline",
          "manualOffline": false,
          "summary": "Connected and up to date.",
          "detailLines": []
        },
        {
          "name": "mirror offline via navigator",
          "level": "offline",
          "label": "Offline",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "Remote updates are unavailable. Local files stay available.",
          "detailLines": []
        },
        {
          "name": "mirror working offline manually",
          "level": "offline",
          "label": "Working offline",
          "defaultTab": "errors",
          "manualOffline": true,
          "summary": "Working offline. Local files stay available.",
          "detailLines": []
        },
        {
          "name": "mirror degraded subsystem",
          "level": "degraded",
          "label": "Degraded",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "Some remote updates are slow or unavailable.",
          "detailLines": [
            "Mirror updates are slow."
          ]
        },
        {
          "name": "SSE reconnecting degrades plane A",
          "level": "degraded",
          "label": "Reconnecting",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "Reconnecting to the local Metabrowser server.",
          "detailLines": []
        },
        {
          "name": "Plane A unreachable overrides online and manual offline",
          "level": "disconnected",
          "label": "Server disconnected",
          "defaultTab": "errors",
          "manualOffline": true,
          "summary": "The local Metabrowser server is not responding.",
          "detailLines": []
        }
      ]
    },
    {
      "step": "scaleActivityBars pads to barCount and computes stacked shares and byte breakdown",
      "headerCount": 12,
      "wideCount": 24,
      "trailingFive": [
        {
          "kind": "idle",
          "height": 0,
          "bytesIn": 0,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "upstream": 0,
            "error": 0
          }
        },
        {
          "kind": "local",
          "height": 0.455,
          "bytesIn": 2048,
          "bytesOut": 0,
          "shares": {
            "local": 1,
            "upstream": 0,
            "error": 0
          }
        },
        {
          "kind": "upstream",
          "height": 0.611,
          "bytesIn": 65536,
          "bytesOut": 4096,
          "shares": {
            "local": 0.3333,
            "upstream": 0.6667,
            "error": 0
          }
        },
        {
          "kind": "error",
          "height": 0.455,
          "bytesIn": 0,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "upstream": 0.3333,
            "error": 0.6667
          }
        },
        {
          "kind": "upstream",
          "height": 1,
          "bytesIn": 4000000,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "upstream": 1,
            "error": 0
          }
        }
      ],
      "onlineSummary": {
        "totalLocal": 4,
        "totalApi": 53,
        "totalErr": 2,
        "totalBytesIn": 4067584,
        "totalBytesOut": 4096,
        "totalBytes": 4071680,
        "rateBytesInPerSec": 400000,
        "rateBytesOutPerSec": 0,
        "bucketSeconds": 5,
        "rateWindowSeconds": 10,
        "windowSeconds": 120,
        "windowLabel": "2m",
        "idle": false,
        "offline": false,
        "text": "2m: 4 local · 53 API · 2 errors",
        "rateInLabel": "↓ 391 KB/s",
        "rateOutLabel": "↑ 0 B/s",
        "totalsLabel": "2m ↓ 3.9 MB ↑ 4.0 KB",
        "bytesInLabel": "↓ 3.9 MB",
        "bytesOutLabel": "↑ 4.0 KB",
        "bandwidthTip": "Live speed (10s): ↓ 391 KB/s received · ↑ 0 B/s sent — 2m total: 3.9 MB received · 4.0 KB sent"
      },
      "offlineSummary": {
        "totalLocal": 4,
        "totalApi": 0,
        "totalErr": 0,
        "totalBytesIn": 0,
        "totalBytesOut": 12288,
        "totalBytes": 12288,
        "rateBytesInPerSec": 0,
        "rateBytesOutPerSec": 1228.8,
        "bucketSeconds": 5,
        "rateWindowSeconds": 10,
        "windowSeconds": 120,
        "windowLabel": "2m",
        "idle": false,
        "offline": true,
        "text": "Local only · 2m: 4 local",
        "rateInLabel": "↓ 0 B/s",
        "rateOutLabel": "↑ 1.2 KB/s",
        "totalsLabel": "2m ↓ 0 B ↑ 12 KB",
        "bytesInLabel": "↓ 0 B",
        "bytesOutLabel": "↑ 12 KB",
        "bandwidthTip": "Live speed (10s): ↓ 0 B/s received · ↑ 1.2 KB/s sent — 2m total: 0 B received · 12 KB sent"
      },
      "liveTip": "Now (live 5s): 1 local · 2 API · ↓ 64 KB · ↑ 4.0 KB",
      "historyTip": "6s ago: 3 local · ↓ 2.0 KB"
    },
    {
      "step": "createActivityConveyor phase-locks to server slots, hands off live bar seamlessly, respects reduced motion, and pauses rAF when idle or hidden",
      "initial": {
        "slot": 100,
        "phase": 0.25,
        "liveKind": "upstream",
        "lastHistoryKind": "local",
        "running": true
      },
      "midBucket": {
        "slot": 100,
        "phase": 0.75
      },
      "afterWrap": {
        "slot": 101,
        "phase": 0,
        "liveKind": "idle",
        "lastHistoryKind": "upstream",
        "secondLastHistoryKind": "local"
      },
      "reducedMotion": {
        "phase": 0,
        "running": false
      },
      "runningWhileHidden": false,
      "afterIdle": {
        "active": false,
        "phase": 0,
        "running": false
      },
      "boundedSlotCount": 32
    },
    {
      "step": "renderHealthTooltipHtml emits escaped .tip-name and .tip-detail copy",
      "tooltips": [
        {
          "level": "online",
          "html": "<div class=\"tip-name\">Network and logs — Online</div><div class=\"tip-detail\">Connected and up to date.</div>"
        },
        {
          "level": "offline",
          "html": "<div class=\"tip-name\">Network and logs — Working offline</div><div class=\"tip-detail\">Working offline. Local files stay available.</div>"
        },
        {
          "level": "degraded",
          "html": "<div class=\"tip-name\">Network and logs — Degraded</div><div class=\"tip-detail\">Some remote updates are slow or unavailable.</div><div class=\"tip-detail\">Pull requests &lt;paused&gt; &amp; slow.</div>"
        },
        {
          "level": "disconnected",
          "html": "<div class=\"tip-name\">Network and logs — Server disconnected</div><div class=\"tip-detail\">The local Metabrowser server is not responding.</div>"
        }
      ]
    },
    {
      "step": "createHealthMonitor polls with ETag 304, parses activity clock headers, switches 10s/500ms/250ms cadence, pauses when hidden, and tracks Plane A/B actions",
      "afterInitial": {
        "level": "degraded",
        "drainedProviders": true,
        "idleDelayMs": 10000,
        "activitySlot": 100
      },
      "afterProviderRelease": "online",
      "after304": {
        "level": "online",
        "delayMs": 10000,
        "activitySlot": 110,
        "slotOffsetMs": 340
      },
      "afterGlide": {
        "delayMs": 500
      },
      "afterOpen": {
        "delayMs": 250,
        "inFlightUpstream": 1
      },
      "timersWhileHidden": 0,
      "afterManualOffline": {
        "level": "offline",
        "manualOffline": true
      },
      "planeA": {
        "afterFetchError": "disconnected",
        "afterFetchOk": "online",
        "afterSseReconnecting": "degraded",
        "afterSseUnreachable": "disconnected",
        "afterSseOk": "online"
      },
      "requests": [
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": "\"h-1\"",
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": "\"h-1\"",
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": "\"h-2\"",
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": "\"h-3\"",
          "body": null
        },
        {
          "method": "POST",
          "url": "/api/source/connectivity",
          "ifNoneMatch": null,
          "body": {
            "manual_offline": true,
            "reason": "user_manual_offline"
          }
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        },
        {
          "method": "POST",
          "url": "/api/source/connectivity",
          "ifNoneMatch": null,
          "body": {
            "manual_offline": false,
            "reason": "user_manual_online"
          }
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        },
        {
          "method": "POST",
          "url": "/api/source/connectivity",
          "ifNoneMatch": null,
          "body": {
            "hint": "online",
            "reason": "user_check"
          }
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null,
          "body": null
        }
      ]
    },
    {
      "step": "mountNetworkStatusControl wires button, pointer-only tooltip, dismissible popover, lazy event-log minibrowser, GitHub API tab, and full-logs overlay",
      "beforeOpen": {
        "dataTipRemoved": true,
        "healthAttr": "degraded",
        "manualOfflineAttr": "false",
        "ariaLabel": "Network and logs (degraded)",
        "pluginLoadsBeforeOpen": 0,
        "hasStateDot": false,
        "meterBeforeIcon": true,
        "headerHistoryCount": 12,
        "headerLiveCount": 0,
        "headerDividerCount": 0,
        "headerTrailingBarKinds": [
          "idle",
          "local"
        ]
      },
      "tooltipEvents": [
        {
          "type": "show",
          "anchorId": "nav-network-btn",
          "hasTipName": true
        },
        {
          "type": "hide",
          "anchorId": "nav-network-btn"
        },
        {
          "type": "hide",
          "anchorId": "nav-network-btn"
        },
        {
          "type": "hide",
          "anchorId": "nav-network-btn"
        }
      ],
      "menuEvents": [
        {
          "type": "register",
          "name": "network-status-panel"
        },
        {
          "type": "opened",
          "name": "network-status-panel"
        },
        {
          "type": "closed",
          "name": "network-status-panel"
        },
        {
          "type": "opened",
          "name": "network-status-panel"
        },
        {
          "type": "closed",
          "name": "network-status-panel"
        },
        {
          "type": "dispose",
          "name": "network-status-panel"
        }
      ],
      "pluginLoadsAfterOpen": 1,
      "panelClassName": "menu network-status-panel",
      "panelPositioned": {
        "top": "34px",
        "left": "8px",
        "width": "540px",
        "height": "718px",
        "maxHeight": "718px"
      },
      "tabLabels": [
        {
          "id": "timeline",
          "label": "Timeline",
          "selected": "false"
        },
        {
          "id": "errors",
          "label": "Errors",
          "selected": "true"
        },
        {
          "id": "kinds",
          "label": "By kind",
          "selected": "false"
        },
        {
          "id": "latency",
          "label": "Latency",
          "selected": "false"
        },
        {
          "id": "github",
          "label": "GitHub API",
          "selected": "false"
        }
      ],
      "headerGrouping": {
        "headerTopChildren": [
          "network-status-status-group"
        ],
        "statusGroupChildren": [
          "file-header-badge network-status-badge",
          "network-status-offline-host"
        ]
      },
      "legendOnline": {
        "offlineAttr": "false",
        "legendKeys": [
          "local",
          "upstream",
          "error"
        ],
        "apiLabel": "Remote API",
        "inflightInLegend": true,
        "inflightInMeterRow": false,
        "inflightText": "3 active",
        "inflightTip": "1 remote · 2 local active",
        "summary": "2m: 2 local · 1 API · 2 errors",
        "bwOrder": [
          "network-status-bw-totals",
          "network-status-bw-down",
          "network-status-bw-up"
        ],
        "bwDown": "↓ 461 B/s",
        "bwUp": "↑ 102 B/s",
        "bwTotals": "2m ↓ 4.5 KB ↑ 1.0 KB",
        "bwTip": "Live speed (10s): ↓ 461 B/s received · ↑ 102 B/s sent — 2m total: 4.5 KB received · 1.0 KB sent",
        "footer": {
          "writerHidden": true,
          "logPath": "~/.local/state/metabrowser/events",
          "hasFailuresJsonLink": false,
          "hasCliPill": false,
          "hasOpenFullBtn": true
        },
        "wideDividerCount": 0,
        "wideLiveTip": "Now (live 5s): 1 local · 1 API · 2 errors · ↓ 4.0 KB · ↑ 1.0 KB",
        "wideLiveSegments": {
          "local": "true",
          "upstream": "true",
          "error": "true"
        },
        "badgeHasClonedCloud": true
      },
      "legendOffline": {
        "headerMeterOffline": "true",
        "buttonManualOffline": "true",
        "badgeManualOffline": "true",
        "legendOfflineAttr": "true",
        "apiPaused": "true",
        "apiLabel": "Remote API (paused)",
        "summary": "Local only · 2m: 3 local",
        "bwDown": "↓ 0 B/s",
        "bwUp": "↑ 410 B/s",
        "bwTotals": "2m ↓ 0 B ↑ 4.0 KB"
      },
      "githubHasTotals": true,
      "minibrowserEvents": [
        {
          "action": "mount",
          "view": "errors",
          "filter": "network",
          "limit": 40
        },
        {
          "action": "setView",
          "view": "timeline"
        },
        {
          "action": "refresh",
          "view": "timeline",
          "filter": "network"
        },
        {
          "action": "refresh",
          "view": "timeline",
          "filter": "network"
        },
        {
          "action": "refresh",
          "view": "timeline",
          "filter": "network"
        },
        {
          "action": "mount",
          "view": "timeline",
          "filter": "network",
          "limit": 200
        },
        {
          "action": "dispose"
        },
        {
          "action": "dispose"
        }
      ],
      "liveStreaming": {
        "refreshedOnActivityChange": true,
        "pausedWhileScrolled": true,
        "flushedOnScrollTop": true,
        "refreshedOnReopen": true
      },
      "fullOverlay": {
        "opened": true,
        "closedOnEscape": true
      }
    },
    {
      "step": "refresh-plan probes connectivity while offline and event-log live minibrowser queries live routes",
      "refreshEvents": [
        "notifyRefresh:true",
        "network.checkNow",
        "rereadFiles",
        "notifyRefresh:false"
      ],
      "liveRequests": [
        {
          "route": "errors",
          "params": {
            "filter": "network",
            "limit": "40"
          }
        },
        {
          "route": "slowest",
          "params": {
            "filter": "network",
            "limit": "40"
          }
        },
        {
          "route": "slowest",
          "params": {
            "kind": "probe",
            "filter": "network",
            "limit": "40"
          }
        },
        {
          "route": "slowest",
          "params": {
            "kind": "probe",
            "filter": "all",
            "limit": "40"
          }
        },
        {
          "route": "timeline",
          "params": {
            "kind": "probe",
            "order": "newest",
            "filter": "all",
            "limit": "40"
          }
        },
        {
          "route": "timeline",
          "params": {
            "kind": "probe",
            "order": "newest",
            "limit": "40",
            "filter": "all"
          }
        }
      ],
      "liveViewChanges": [
        "latency",
        "timeline"
      ],
      "liveFilterChanges": [
        "all"
      ],
      "silentRefreshCheck": {
        "rowKeysAfter": [
          "1:11",
          "1:10",
          "1:9"
        ],
        "unchangedRowDomReused": true,
        "runningToneBefore": "unfinished",
        "runningToneAfter": "ok"
      },
      "paginationCheck": {
        "rootCountBeforeRefresh": 60,
        "totalRowsAfterSilentRefresh": 105,
        "silentRefreshLimits": [
          {
            "parent": null,
            "limit": "60"
          },
          {
            "parent": "1:1",
            "limit": "45"
          }
        ]
      }
    },
    {
      "step": "SSE health.update merges delta without clobbering snapshot and idle 304 avoids redundant emissions",
      "idle304": {
        "emits": 0,
        "slotAfterSameSlot304": {
          "headSlot": 200,
          "slotOffsetMs": 350
        },
        "slotAfterRolloverIdle304": {
          "headSlot": 201,
          "slotOffsetMs": 50
        }
      },
      "sseDeltaImmediate": {
        "mode": "checkout",
        "level": "offline",
        "cause": "connect_timeout",
        "recoveryEpoch": 1,
        "buckets": [
          [
            0,
            0,
            3,
            256,
            1024
          ]
        ],
        "eventLogDirectory": "~/.local/state/metabrowser/events",
        "subsystemIds": [
          "watcher"
        ]
      },
      "sseRequests": [
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null
        },
        {
          "method": "GET",
          "url": "/api/health",
          "ifNoneMatch": null
        }
      ]
    },
    {
      "step": "openFullLogsOverlay tracks tab selection during lazy load and supports tablist keyboard navigation",
      "fullEvents": [
        {
          "action": "mount",
          "view": "kinds"
        },
        {
          "action": "setView",
          "view": "latency"
        },
        {
          "action": "setView",
          "view": "timeline"
        },
        {
          "action": "setView",
          "view": "latency"
        },
        {
          "action": "setView",
          "view": "kinds"
        }
      ],
      "selectedAfterKeys": [
        "By kind"
      ]
    }
  ]
}
? 0
```
