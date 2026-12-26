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

The 12-bar header meter and 24-bar popover meter scale recent activity buckets
logarithmically and collapse idle buckets to hairlines.
Hover tooltips are pointer-only and never update while open.
Clicking the button lazily loads the `event-log` plugin’s live minibrowser
(`GET /api/event-log/view/{errors|timeline|kinds|slowest}`), wires menu dismissal
through `metabrowser.menus.dismissible`, supports the `GitHub API` tab and full-viewport
log overlay, and integrates offline Refresh probes in `static/refresh-plan.js`.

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
      "step": "scaleActivityBars pads to barCount and scales idle, local, upstream, and error buckets",
      "headerCount": 12,
      "wideCount": 24,
      "trailingFive": [
        {
          "kind": "idle",
          "height": 0
        },
        {
          "kind": "local",
          "height": 0.455
        },
        {
          "kind": "upstream",
          "height": 0.611
        },
        {
          "kind": "error",
          "height": 0.455
        },
        {
          "kind": "upstream",
          "height": 1
        }
      ]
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
      "step": "createHealthMonitor polls with ETag 304, switches 10s/1s cadence, pauses when hidden, and tracks Plane A/B actions",
      "afterInitial": {
        "level": "degraded",
        "drainedProviders": true,
        "idleDelayMs": 10000
      },
      "afterProviderRelease": "online",
      "after304": {
        "level": "online",
        "delayMs": 10000
      },
      "afterOpen": {
        "delayMs": 1000,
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
        "ariaLabel": "Network and logs (degraded)",
        "pluginLoadsBeforeOpen": 0,
        "trailingBarKinds": [
          "local",
          "error"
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
        "maxHeight": "722px"
      },
      "tabLabels": [
        {
          "id": "errors",
          "label": "Errors",
          "selected": "true"
        },
        {
          "id": "timeline",
          "label": "Timeline",
          "selected": "false"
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
            "filter": "all",
            "limit": "40"
          }
        },
        {
          "route": "timeline",
          "params": {
            "filter": "all",
            "limit": "40"
          }
        }
      ],
      "liveViewChanges": [
        "latency",
        "timeline"
      ],
      "liveFilterChanges": [
        "all"
      ]
    }
  ]
}
? 0
```
