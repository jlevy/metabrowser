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
internet access keeps the status online as long as Plane A is healthy, while local
external-tool failures (`depends_on_remote: false`) degrade with local copy rather than
remote-update wording.

The calm 8-bar completed-history header thumbnail (left of the sculpted 3-puff cumulus
status-colored Cloud icon, with no live bar or divider) and full-width 24-bar popover
meter (configured via `ACTIVITY_BUCKET_S`: 23 gliding history bars plus 1 unboxed
regular live bar separated by a clean gap, all at one exact integer `--meter-bar-width`)
drive a phase-locked leftward conveyor (`createActivityConveyor`) with stacked Git Sync,
API, Tools, Errors, and Local bars rendering additive fixed-height request bricks
(`ACTIVITY_METER_CONFIG.barSliceMode = "fixed"`, keeping every saturated burst
subdivided across all present categories with `data-overflow="true"` rather than
collapsing into solid slabs), a fixed-width square Cloud status badge
(`.network-status-badge` in `.file-header-badge-slot` with concise labels `Online`,
`Degraded`, `Offline`, `No server`, `Reconnecting`), a 5-swatch legend (`API`,
`Git Sync`, `Tools`, `Local`, and passive `Errors`, with `Tools` staying active offline)
paired with a fixed-width square active/idle status badge, rolling totals
(`ACTIVITY_WINDOW_S`, including per-tool breakdowns) and live transfer speeds
(`ACTIVITY_RATE_WINDOW_S`) with color-coded received (`↓`) and sent (`↑`) bandwidth, an
offline palette shift, constant height across tab switches, and 0% idle CPU. Hover
tooltips are pointer-only and never update while open.
Clicking the button lazily loads the `event-log` plugin’s live minibrowser
(`GET /api/event-log/view/{timeline|errors|kinds|slowest}`) in compact popover mode
(four color-coded multi-select traffic chips for `API`, `Git Sync`, `Tools`, and
`Local`, semantic category and tool-tag badges without noisy `"ok"` labels, and a fixed
4-column summary strip), wires menu dismissal through `metabrowser.menus.dismissible`,
supports the `GitHub API` tab and full-viewport log overlay (with full engineering
filters and human-readable `Status` chips), and integrates offline Refresh probes in
`static/refresh-plan.js`.

`tests/test_health_status_session.py` holds the transcript to its invariants.

## Pure Model, Brick Planning, Conveyor, Monitor, and Mounted Popover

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
          "label": "Offline",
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
          "label": "No server",
          "defaultTab": "errors",
          "manualOffline": true,
          "summary": "The local Metabrowser server is not responding.",
          "detailLines": []
        },
        {
          "name": "folder degraded local tool (depends_on_remote: false)",
          "level": "degraded",
          "label": "Degraded",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "fdu failed (2 consecutive failures).",
          "detailLines": []
        },
        {
          "name": "checkout degraded local tool only (depends_on_remote: false)",
          "level": "degraded",
          "label": "Degraded",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "fdu failed (2 consecutive failures).",
          "detailLines": []
        },
        {
          "name": "folder degraded local tool without summary falls back to local copy",
          "level": "degraded",
          "label": "Degraded",
          "defaultTab": "errors",
          "manualOffline": false,
          "summary": "A local tool reported errors.",
          "detailLines": []
        }
      ]
    },
    {
      "step": "scaleActivityBars pads to barCount and computes stacked shares and byte breakdown",
      "filterRegression": {
        "remoteFilteredToLocal": "idle",
        "byteOnlyFilteredToLocal": "local",
        "byteOnlyFilteredToRemote": "idle"
      },
      "toolTelemetry": {
        "legacySixTupleToolOk": 0,
        "toolOnlyKind": "tool",
        "toolOnlyCount": 3,
        "toolOnlyTip": "Now (live 10s): 3 tools · ↓ 8.0 KB",
        "toolFilteredHeader": "tool",
        "toolFilteredRemoteOnly": "idle",
        "mixedStackOrder": [
          "git_sync",
          "api",
          "tool",
          "tool",
          "error",
          "local"
        ],
        "saturatedTieBreakCap4": {
          "error": 1,
          "api": 1,
          "gitSync": 1,
          "tool": 1,
          "local": 0
        },
        "summaryWithBreakdown": "4m: 3 tools (fdu: 3) · 12 local",
        "summaryWithoutBreakdown": "4m: 3 tools",
        "offlineToolSummary": "Local only · 4m: 2 tools (fdu: 2)"
      },
      "barSliceMode": "fixed",
      "resolvedSliceModes": {
        "defaultMode": "fixed",
        "bytesMode": "bytes",
        "latencyMode": "latency",
        "invalidFallback": "fixed"
      },
      "headerCount": 8,
      "wideCount": 24,
      "trailingSix": [
        {
          "kind": "idle",
          "height": 0,
          "bytesIn": 0,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          }
        },
        {
          "kind": "local",
          "height": 0.25,
          "bytesIn": 2048,
          "bytesOut": 0,
          "shares": {
            "local": 1,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          }
        },
        {
          "kind": "git_sync",
          "height": 0.25,
          "bytesIn": 16384,
          "bytesOut": 512,
          "shares": {
            "local": 0.3333,
            "tool": 0,
            "gitSync": 0.6667,
            "api": 0,
            "error": 0
          }
        },
        {
          "kind": "api",
          "height": 0.333,
          "bytesIn": 65536,
          "bytesOut": 4096,
          "shares": {
            "local": 0.25,
            "tool": 0,
            "gitSync": 0.25,
            "api": 0.5,
            "error": 0
          }
        },
        {
          "kind": "error",
          "height": 0.25,
          "bytesIn": 0,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 0.3333,
            "error": 0.6667
          }
        },
        {
          "kind": "api",
          "height": 1,
          "bytesIn": 4000000,
          "bytesOut": 0,
          "shares": {
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 1,
            "error": 0
          }
        }
      ],
      "tickPlans": {
        "idle": {
          "header": {
            "mode": "idle",
            "sliceMode": "fixed",
            "totalOps": 0,
            "bricks": 0,
            "overflow": false,
            "heightPx": 0,
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          },
          "popover": {
            "mode": "idle",
            "sliceMode": "fixed",
            "totalOps": 0,
            "bricks": 0,
            "overflow": false,
            "heightPx": 0,
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          }
        },
        "1-req": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 1,
            "bricks": 1,
            "overflow": false,
            "heightPx": 2,
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 1,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 1,
            "bricks": 1,
            "overflow": false,
            "heightPx": 3,
            "local": 0,
            "tool": 0,
            "gitSync": 0,
            "api": 1,
            "error": 0
          }
        },
        "3-req-mixed": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 3,
            "bricks": 3,
            "overflow": false,
            "heightPx": 6,
            "local": 1,
            "tool": 0,
            "gitSync": 0,
            "api": 2,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 3,
            "bricks": 3,
            "overflow": false,
            "heightPx": 13,
            "local": 1,
            "tool": 0,
            "gitSync": 0,
            "api": 2,
            "error": 0
          }
        },
        "5-req-low-bytes": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 5,
            "bricks": 5,
            "overflow": false,
            "heightPx": 10,
            "local": 2,
            "tool": 0,
            "gitSync": 0,
            "api": 3,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 5,
            "bricks": 5,
            "overflow": false,
            "heightPx": 23,
            "local": 2,
            "tool": 0,
            "gitSync": 0,
            "api": 3,
            "error": 0
          }
        },
        "5-req-high-bytes": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 5,
            "bricks": 5,
            "overflow": false,
            "heightPx": 10,
            "local": 2,
            "tool": 0,
            "gitSync": 0,
            "api": 3,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 5,
            "bricks": 5,
            "overflow": false,
            "heightPx": 23,
            "local": 2,
            "tool": 0,
            "gitSync": 0,
            "api": 3,
            "error": 0
          }
        },
        "12-req-all-cats": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 12,
            "bricks": 5,
            "overflow": true,
            "heightPx": 10,
            "local": 1,
            "tool": 0,
            "gitSync": 1,
            "api": 2,
            "error": 1
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 12,
            "bricks": 12,
            "overflow": false,
            "heightPx": 58,
            "local": 3,
            "tool": 0,
            "gitSync": 3,
            "api": 4,
            "error": 2
          }
        },
        "25-req-burst": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 25,
            "bricks": 5,
            "overflow": true,
            "heightPx": 10,
            "local": 1,
            "tool": 0,
            "gitSync": 1,
            "api": 3,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 25,
            "bricks": 12,
            "overflow": true,
            "heightPx": 58,
            "local": 2,
            "tool": 0,
            "gitSync": 3,
            "api": 7,
            "error": 0
          }
        },
        "30-req-skewed-all-cats": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 30,
            "bricks": 5,
            "overflow": true,
            "heightPx": 10,
            "local": 2,
            "tool": 0,
            "gitSync": 1,
            "api": 1,
            "error": 1
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 30,
            "bricks": 12,
            "overflow": true,
            "heightPx": 58,
            "local": 9,
            "tool": 0,
            "gitSync": 1,
            "api": 1,
            "error": 1
          }
        },
        "bytes-only": {
          "header": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 0,
            "bricks": 1,
            "overflow": false,
            "heightPx": 2,
            "local": 1,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          },
          "popover": {
            "mode": "discrete",
            "sliceMode": "fixed",
            "totalOps": 0,
            "bricks": 1,
            "overflow": false,
            "heightPx": 3,
            "local": 1,
            "tool": 0,
            "gitSync": 0,
            "api": 0,
            "error": 0
          }
        }
      },
      "liveArrivalSequence": [
        [
          "api"
        ],
        [
          "api",
          "local",
          "local"
        ],
        [
          "api",
          "local",
          "local",
          "git_sync"
        ],
        [
          "api",
          "local",
          "local",
          "git_sync",
          "api"
        ],
        [
          "api",
          "local",
          "local",
          "git_sync",
          "api",
          "error"
        ],
        [
          "api",
          "local",
          "local",
          "git_sync",
          "api",
          "error",
          "git_sync",
          "api",
          "api",
          "api",
          "local",
          "local"
        ],
        []
      ],
      "popoverCapacitySteps": [
        {
          "peak": 4,
          "cap": 12
        },
        {
          "peak": 12,
          "cap": 12
        },
        {
          "peak": 13,
          "cap": 16
        },
        {
          "peak": 8,
          "cap": 16
        },
        {
          "peak": 17,
          "cap": 20
        },
        {
          "peak": 22,
          "cap": 24
        },
        {
          "peak": 5,
          "cap": 24
        },
        {
          "peak": 60,
          "cap": 24
        }
      ],
      "onlineSummary": {
        "totalLocal": 5,
        "totalTool": 0,
        "totalGitSync": 3,
        "totalApi": 53,
        "totalErr": 2,
        "tools": {},
        "totalBytesIn": 4083968,
        "totalBytesOut": 4608,
        "totalBytes": 4088576,
        "rateBytesInPerSec": 400000,
        "rateBytesOutPerSec": 0,
        "bucketSeconds": 10,
        "rateWindowSeconds": 10,
        "windowSeconds": 240,
        "windowLabel": "4m",
        "idle": false,
        "hiddenLocal": false,
        "offline": false,
        "text": "4m: 53 API · 3 git sync · 5 local · 2 errors",
        "rateInLabel": "↓ 391 KB/s",
        "rateOutLabel": "↑ 0 B/s",
        "totalsLabel": "4m ↑ 4.5 KB ↓ 3.9 MB",
        "bytesInLabel": "↓ 3.9 MB",
        "bytesOutLabel": "↑ 4.5 KB",
        "bandwidthTip": "Live speed (10s): ↑ 0 B/s sent · ↓ 391 KB/s received — 4m total: 4.5 KB sent · 3.9 MB received"
      },
      "offlineSummary": {
        "totalLocal": 4,
        "totalTool": 0,
        "totalGitSync": 0,
        "totalApi": 0,
        "totalErr": 0,
        "tools": {},
        "totalBytesIn": 0,
        "totalBytesOut": 12288,
        "totalBytes": 12288,
        "rateBytesInPerSec": 0,
        "rateBytesOutPerSec": 1228.8,
        "bucketSeconds": 10,
        "rateWindowSeconds": 10,
        "windowSeconds": 240,
        "windowLabel": "4m",
        "idle": false,
        "hiddenLocal": false,
        "offline": true,
        "text": "Local only · 4m: 4 local",
        "rateInLabel": "↓ 0 B/s",
        "rateOutLabel": "↑ 1.2 KB/s",
        "totalsLabel": "4m ↑ 12 KB ↓ 0 B",
        "bytesInLabel": "↓ 0 B",
        "bytesOutLabel": "↑ 12 KB",
        "bandwidthTip": "Live speed (10s): ↑ 1.2 KB/s sent · ↓ 0 B/s received — 4m total: 12 KB sent · 0 B received"
      },
      "liveTip": "Now (live 10s): 2 API · 1 git sync · 1 local · ↑ 4.0 KB · ↓ 64 KB",
      "historyTip": "6s ago: 2 git sync · 1 local · ↑ 512 B · ↓ 16 KB"
    },
    {
      "step": "createActivityConveyor phase-locks to server slots, hands off live bar seamlessly, respects reduced motion, and pauses rAF when idle or hidden",
      "initial": {
        "slot": 100,
        "phase": 0.25,
        "liveKind": "api",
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
        "lastHistoryKind": "api",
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
          "html": "<div class=\"tip-name\">Network and logs — Offline</div><div class=\"tip-detail\">Working offline. Local files stay available.</div>"
        },
        {
          "level": "degraded",
          "html": "<div class=\"tip-name\">Network and logs — Degraded</div><div class=\"tip-detail\">Some remote updates are slow or unavailable.</div><div class=\"tip-detail\">Pull requests &lt;paused&gt; &amp; slow.</div>"
        },
        {
          "level": "disconnected",
          "html": "<div class=\"tip-name\">Network and logs — No server</div><div class=\"tip-detail\">The local Metabrowser server is not responding.</div>"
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
        "inFlightApi": 1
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
      "toolFolderCadence": {
        "folderIdleDelayMs": 30000,
        "folderToolInFlightDelayMs": 250,
        "folderToolInFlightSnap": {
          "tool": 1,
          "byTool": {
            "fdu": 1
          }
        },
        "folderToolGlideDelayMs": 500,
        "requests": [
          {
            "method": "GET",
            "url": "/api/health"
          },
          {
            "method": "GET",
            "url": "/api/health"
          },
          {
            "method": "GET",
            "url": "/api/health"
          }
        ]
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
        "headerHistoryCount": 8,
        "headerLiveCount": 0,
        "headerDividerCount": 0,
        "headerConveyorActiveOnLocalOnly": false,
        "headerConveyorPhaseOnLocalOnly": 0,
        "headerTrailingBarKinds": [
          "idle",
          "idle"
        ],
        "headerTrailingBarTicks": [
          {
            "mode": "idle",
            "count": 0
          },
          {
            "mode": "idle",
            "count": 0
          }
        ]
      },
      "headerClosedToolCheck": {
        "conveyorActiveOnTool": true,
        "trailingBarKind": "tool",
        "trailingToolTicks": 2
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
          "network-status-status-group",
          "network-status-inflight"
        ],
        "statusGroupChildren": [
          "file-header-badge-slot network-status-badge-slot",
          "network-status-offline-host",
          "btn nav-refresh network-status-refresh-btn"
        ]
      },
      "legendOnline": {
        "offlineAttr": "false",
        "legendKeys": [
          "api",
          "git_sync",
          "tool",
          "local",
          "error"
        ],
        "legendLabels": [
          "API",
          "Git Sync",
          "Tools",
          "Local",
          "Errors"
        ],
        "legendTips": [
          "Remote forge and service API calls",
          "Remote Git fetch, clone, ls-remote, and push",
          "External CLI tools run by plugins",
          "Local server requests and on-machine work",
          "Failed or timed-out operations (always shown)"
        ],
        "legendToggleStates": [
          [
            "api",
            "true"
          ],
          [
            "git_sync",
            "true"
          ],
          [
            "tool",
            "true"
          ],
          [
            "local",
            "false"
          ]
        ],
        "legendAboveMeter": true,
        "inflightInHeaderTop": true,
        "inflightInLegend": false,
        "inflightInMeterRow": false,
        "inflightText": "4 active",
        "inflightTip": "1 API · 1 git sync · 2 local active",
        "summary": "4m: 1 API · 1 git sync · 2 errors",
        "bwOrder": [
          "network-status-bw-totals",
          "network-status-bw-up",
          "network-status-bw-down"
        ],
        "bwDown": "↓ 410 B/s",
        "bwUp": "↑ 102 B/s",
        "bwTotals": "4m ↑ 1.0 KB ↓ 4.5 KB",
        "bwTip": "Live speed (10s): ↑ 102 B/s sent · ↓ 410 B/s received — 4m total: 1.0 KB sent · 4.5 KB received",
        "footer": {
          "writerHidden": true,
          "logPath": "~/.local/state/metabrowser/events",
          "hasFailuresJsonLink": false,
          "hasCliPill": false,
          "hasOpenFullBtn": true
        },
        "wideDividerCount": 0,
        "wideLiveTip": "Now (live 10s): 1 API · 1 git sync · 2 errors · ↑ 1.0 KB · ↓ 4.0 KB",
        "wideLiveOrderMode": "chronological",
        "wideLiveTickMode": "discrete",
        "wideLiveOverflow": "false",
        "wideBarWidthVar": "2px",
        "wideLiveTickCounts": {
          "local": 0,
          "gitSync": 1,
          "api": 1,
          "error": 2
        },
        "wideLiveOrder": [
          "git_sync",
          "api",
          "error",
          "error"
        ],
        "badgeHasClonedCloud": true,
        "badgeLabel": "Degraded",
        "badgeSizers": [
          "Online",
          "Degraded",
          "GitHub slow",
          "Offline",
          "GitHub offline",
          "No server",
          "Reconnecting"
        ]
      },
      "legendAfterEnableLocal": {
        "localPressed": "true",
        "summary": "4m: 1 API · 1 git sync · 2 local · 2 errors",
        "wideLiveTickCounts": {
          "local": 1,
          "gitSync": 1,
          "api": 1,
          "error": 2
        },
        "wideLiveOrder": [
          "git_sync",
          "api",
          "error",
          "error",
          "local"
        ]
      },
      "legendOffline": {
        "headerMeterOffline": "true",
        "buttonManualOffline": "true",
        "badgeManualOffline": "true",
        "badgeLabel": "Offline",
        "legendOfflineAttr": "true",
        "apiPaused": "true",
        "gitSyncPaused": "true",
        "toolPaused": "false",
        "apiTip": "Remote API calls (paused while offline)",
        "gitSyncTip": "Remote Git sync (paused while offline)",
        "toolTip": "External CLI tools run by plugins (active while offline)",
        "summary": "Local only · 4m: Local hidden",
        "bwDown": "↓ 0 B/s",
        "bwUp": "↑ 410 B/s",
        "bwTotals": "4m ↑ 4.0 KB ↓ 0 B"
      },
      "githubHasTotals": true,
      "githubLatencyClasses": {
        "statValues": [
          "latency-normal",
          "latency-moderate"
        ],
        "laneMedians": [
          "latency-normal",
          "latency-normal"
        ]
      },
      "minibrowserEvents": [
        {
          "action": "mount",
          "view": "errors",
          "compact": true,
          "categories": [
            "api",
            "git_sync",
            "tool"
          ],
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
          "compact": false,
          "categories": [
            "api",
            "git_sync",
            "tool"
          ],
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
    }
  ]
}
? 0
```

## Live Minibrowser Filters, SSE Deltas, and Full Logs Overlay

```console
$ node tests/dom/health-status-session.js extras
{
  "steps": [
    {
      "step": "refresh-plan probes connectivity while offline and event-log live minibrowser queries live routes",
      "refreshEvents": [
        "notifyRefresh:true",
        "network.checkNow",
        "rereadFiles",
        "notifyRefresh:false"
      ],
      "compactPopoverCheck": {
        "hasRawFilterBar": false,
        "chipValues": [
          "api",
          "git_sync",
          "tool",
          "local"
        ],
        "chipLabels": [
          "API",
          "Git Sync",
          "Tools",
          "Local"
        ],
        "summaryIsCompactGrid": true,
        "summaryCoversNodeReused": true,
        "summaryStats": [
          {
            "label": "Records",
            "value": "4",
            "zero": null,
            "tip": null
          },
          {
            "label": "Spans",
            "value": "2",
            "zero": null,
            "tip": null
          },
          {
            "label": "Unfinished",
            "value": "1",
            "zero": "false",
            "tip": null
          },
          {
            "label": "Covers",
            "value": "500 ms",
            "zero": null,
            "tip": "From 2026-12-25 10:00:00 UTC"
          }
        ],
        "summaryStatsAfterInPlaceRefresh": [
          {
            "label": "Records",
            "value": "5",
            "zero": null,
            "tip": null
          },
          {
            "label": "Spans",
            "value": "3",
            "zero": null,
            "tip": null
          },
          {
            "label": "Unfinished",
            "value": "0",
            "zero": "true",
            "tip": null
          },
          {
            "label": "Covers",
            "value": "500 ms",
            "zero": null,
            "tip": "From 2026-12-25 10:00:00 UTC"
          }
        ],
        "summaryStatsZeroUnfinished": [
          {
            "label": "Records",
            "value": "10",
            "zero": null
          },
          {
            "label": "Spans",
            "value": "3",
            "zero": null
          },
          {
            "label": "Unfinished",
            "value": "0",
            "zero": "true"
          },
          {
            "label": "Covers",
            "value": "500 ms",
            "zero": null
          }
        ],
        "compactRowsBefore": [
          {
            "key": "1:10",
            "headline": "Sync repository mirror",
            "headlineProse": true,
            "subtitle": "",
            "badge": "api",
            "traffic": "api",
            "latencyClass": "latency-normal",
            "outcome": "running",
            "runningSpinner": true
          },
          {
            "key": "1:9",
            "headline": "gh api graphql -f owner=octo -f name=demo -F p0=12 -F p1=13",
            "headlineProse": false,
            "subtitle": "Fetch 2 pull request summaries (VisiblePullCores)",
            "badge": "api",
            "traffic": "api",
            "latencyClass": "latency-fast",
            "outcome": "",
            "runningSpinner": false
          }
        ],
        "cliDetailCheck": {
          "summary": "Fetch 2 pull request summaries (VisiblePullCores)",
          "params": "OperationVisiblePullCoresEndpointgraphqlMethodPOSTHostnamegithub.comowneroctonamedemop012p113",
          "query": "query VisiblePullCores($owner:String!,$name:String!,$p0:Int!,$p1:Int!) { rateLimit { cost } }",
          "command": "gh api graphql --hostname github.com --method POST --include -f 'query=query VisiblePullCores($owner:String!,$name:String!,$p0:Int!,$p1:Int!) { rateLimit { cost } }' -f owner=octo -f name=demo -F p0=12 -F p1=13",
          "scrollableRegions": [
            {
              "tabIndex": 0,
              "role": "region",
              "label": "GraphQL query"
            },
            {
              "tabIndex": 0,
              "role": "region",
              "label": "Command"
            },
            {
              "tabIndex": 0,
              "role": "region",
              "label": "Raw attributes"
            }
          ],
          "hasCallerJob": true,
          "hasEllipsisValue": false
        },
        "categoriesAfterFinalToggle": [
          "api",
          "git_sync",
          "tool",
          "local"
        ],
        "compactRequests": [
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "traffic": "api,git_sync,tool",
              "limit": "40"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "limit": "40",
              "traffic": "api,git_sync,tool"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "filter": "network",
              "limit": "40"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "traffic": "api",
              "limit": "40"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "filter": "network",
              "limit": "40"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "traffic": "api,git_sync,tool",
              "limit": "40"
            }
          },
          {
            "route": "timeline",
            "params": {
              "order": "newest",
              "filter": "all",
              "limit": "40"
            }
          }
        ]
      },
      "fullStatusChips": {
        "label": "Status",
        "values": [
          "ok",
          "failed",
          "timeout",
          "cancelled",
          "abandoned",
          "never_completed",
          "in_progress"
        ],
        "options": [
          "Succeeded",
          "Failed",
          "Timed out",
          "Cancelled",
          "Abandoned",
          "Never completed",
          "In progress"
        ]
      },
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
            "outcome": "in_progress",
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
            "outcome": "never_completed",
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
            "traffic": "api,git_sync,tool",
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
      "liveCategoriesChanges": [
        [
          "api",
          "git_sync",
          "tool"
        ],
        [
          "api",
          "git_sync",
          "tool",
          "local"
        ]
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
        "runningToneAfter": "ok",
        "runningSpinnerBefore": true,
        "runningSpinnerAfter": false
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
        },
        {
          "action": "mount",
          "view": "timeline"
        },
        {
          "action": "popoverSetCategories",
          "categories": [
            "api",
            "git_sync",
            "tool",
            "local"
          ]
        }
      ],
      "selectedAfterKeys": [
        "By kind"
      ],
      "popoverCategoriesInitial": [
        "api",
        "git_sync",
        "tool"
      ],
      "popoverCategoriesAfterOverlaySync": [
        "api",
        "git_sync",
        "tool",
        "local"
      ]
    },
    {
      "step": "diagnostics strip distinguishes local vs remote host failures, runs Check now, and shows subtle recent recovery",
      "hostDescriptions": {
        "localServerDown": {
          "level": "disconnected",
          "label": "No server",
          "summary": "The local Metabrowser server is not responding."
        },
        "githubOffline": {
          "level": "offline",
          "label": "GitHub offline",
          "summary": "Cannot reach api.github.com (connection timed out). Local files stay available."
        },
        "githubSlowDegraded": {
          "level": "degraded",
          "label": "GitHub slow",
          "summary": "api.github.com is degraded (TLS handshake timeout). Local files stay available."
        },
        "nonGithubOffline": {
          "level": "offline",
          "label": "Offline",
          "summary": "Cannot reach gitlab.example.com (DNS lookup failed). Local files stay available."
        }
      },
      "helperChecks": {
        "causeTls": "TLS handshake failed",
        "causeTimeout": "connection timed out",
        "probeReachable": "Probe: reachable in 18 ms",
        "probeUnreachable": "Probe: unreachable (connection timed out)",
        "countdownFuture": "Next check in 8s",
        "countdownDue": "Check due now",
        "staleRecoveryIsNull": true,
        "manualRecoveryIsNull": true,
        "userCheckRecoveryFallsBackToOutageDetail": "Recovered 2m ago after 20s degraded (api.github.com · TLS handshake timeout)",
        "staleEpisodeDetailNotLeaked": null
      },
      "healthyClean": {
        "hidden": true,
        "childCount": 0,
        "hasCheckBtn": false,
        "intervalCount": 0
      },
      "degradedState": {
        "hidden": false,
        "mode": "active",
        "badgeLabel": "GitHub slow",
        "hostLine": "api.github.com:degraded · TLS handshake timeout",
        "probeLine": "Probe: reachable in 18 ms",
        "countdownBeforeTick": "Next check in 8s",
        "intervalActive": true
      },
      "countdownAfterTick": "Next check in 5s",
      "countdownReopen": {
        "intervalCountWhileClosed": 0,
        "countdownOnReopen": "Next check in 3s",
        "intervalCountOnReopenFuture": 1,
        "countdownWhenAlreadyDue": "Check due now",
        "intervalCountWhenAlreadyDue": 0
      },
      "checkNowInFlight": {
        "sameButtonNode": true,
        "focusPreserved": true,
        "disabled": true,
        "ariaBusy": "true",
        "refreshingClass": true,
        "text": "Check now",
        "postedCount": 1,
        "postedBody": {
          "hint": "online",
          "reason": "user_check"
        }
      },
      "recoveredState": {
        "hidden": false,
        "mode": "recovered",
        "badgeLabel": "Online",
        "hasCheckBtn": false,
        "summaryText": "Recovered 2m ago after 14s degraded (api.github.com · TLS handshake timeout)",
        "transitionCount": 2,
        "intervalCountAfterRecovery": 0
      },
      "disconnectedState": {
        "badgeLabel": "No server",
        "hostRowCount": 0,
        "hasCheckBtn": true,
        "intervalCount": 0
      },
      "errorsTabCheck": {
        "headings": [
          "Connectivity and probes · 4",
          "Failures by cause · 1",
          "Still running when the log ended · 0",
          "What the pages reported · 0"
        ],
        "connItems": [
          {
            "kind": "connectivity",
            "tone": "ok",
            "text": "22:10:00.000 UTC · api.github.com -> online (recovered) · probe reachable in 18 ms"
          },
          {
            "kind": "probe",
            "tone": "ok",
            "text": "22:09:59.900 UTC · Probe api.github.com:443 · reachable in 18 ms"
          },
          {
            "kind": "connectivity",
            "tone": "failed",
            "text": "22:09:46.000 UTC · api.github.com -> offline · TLS handshake timeout · probe unreachable (connect timeout) in 2.00 s"
          },
          {
            "kind": "probe",
            "tone": "failed",
            "text": "22:09:45.900 UTC · Probe api.github.com:443 · unreachable (connect timeout) after 2.00 s · other sites reachable"
          }
        ],
        "notFailuresLine": "Not failures: 2 expected ref checks."
      }
    }
  ]
}
? 0
```
