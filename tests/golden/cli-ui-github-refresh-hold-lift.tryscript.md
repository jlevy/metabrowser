---
cwd: ../..
sandbox: false
---
# Golden Test: A GitHub Refresh Hold Lifts

What each GitHub projection asks while the server holds its automatic ask, and when it
asks again (`revalidateAt` in `static/plugin-sdk-views.js`). The session runs the
production object store and GitHub sources against one recorded server on one recorded
clock, and prints every request the server is asked, with how each POST was answered,
what `mb.refreshWork` says, and the revalidation the store has armed.

A warm-up refused by its own speculative share is answered with the page’s own hold,
none, so the page that opens next asks.
A held projection asks nothing until its hold’s time, then reads and makes the automatic
ask it held; an answer that still names a time already due is not read again until a
surface takes the projection again, and the hourly ceiling, which names no time, is read
again only then.
The one timer lives while a surface holds the projection and for the run
that armed it, and a lift on a hidden page waits until the page is shown.
A contributor’s own lookup is sent whatever the hold, for the server to judge.

```console
$ node tests/dom/github-refresh-hold-lift-session.js
{
  "lift": "2026-12-20T15:10:00Z",
  "stories": [
    {
      "story": "a warm-up refused by its own share leaves the page's ask free",
      "name": "github-activity",
      "warmed": {
        "asked": [
          "GET /api/plugin/github/activity",
          "POST /api/plugin/github/activity-refresh {\"speculative\":true} -> not_due"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "opened": {
        "asked": [
          "POST /api/plugin/github/activity-refresh {} -> started",
          "GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a warm-up refused by its own share leaves the page's ask free",
      "name": "github-releases",
      "warmed": {
        "asked": [
          "GET /api/plugin/github/releases",
          "POST /api/plugin/github/releases-refresh {\"speculative\":true} -> not_due"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "opened": {
        "asked": [
          "POST /api/plugin/github/releases-refresh {} -> started",
          "GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold lifts at its time",
      "name": "repo-metadata",
      "held": {
        "asked": [
          "GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "GET /api/plugin/github/repo-metadata",
          "POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold lifts at its time",
      "name": "github-activity",
      "held": {
        "asked": [
          "GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "GET /api/plugin/github/activity",
          "POST /api/plugin/github/activity-refresh {} -> started",
          "GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold lifts at its time",
      "name": "github-releases",
      "held": {
        "asked": [
          "GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "GET /api/plugin/github/releases",
          "POST /api/plugin/github/releases-refresh {} -> started",
          "GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold lifts at its time",
      "name": "github-contributors",
      "held": {
        "asked": [
          "GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "GET /api/plugin/github/contributors",
          "POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "an answer naming a hold already due is not read again at once",
      "name": "github-activity",
      "atLift": {
        "asked": [
          "GET /api/plugin/github/activity",
          "POST /api/plugin/github/activity-refresh {} -> not_due"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": []
      },
      "minuteLater": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": []
      },
      "retaken": {
        "asked": [
          "GET /api/plugin/github/activity",
          "POST /api/plugin/github/activity-refresh {} -> started",
          "GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold naming no time is read again when a surface takes it",
      "name": "repo-metadata",
      "held": {
        "asked": [
          "GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused for this hour.",
        "armed": []
      },
      "hoursLater": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused for this hour.",
        "armed": []
      },
      "secondTaken": {
        "asked": [
          "GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused for this hour.",
        "armed": []
      },
      "takenAfterLift": {
        "asked": [
          "GET /api/plugin/github/repo-metadata",
          "POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a revalidation belongs to a held surface and its run",
      "name": "github-releases",
      "held": {
        "asked": [
          "GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "released": {
        "asked": [],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": []
      },
      "taken": {
        "asked": [
          "GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "duringRestart": [],
      "afterRestart": {
        "asked": [
          "POST /api/plugin/github/releases-refresh {\"retry\":true} -> not_due"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      },
      "invalidated": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold that lifts on a hidden page is read when the page is shown",
      "name": "github-contributors",
      "hidden": {
        "asked": [],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [],
        "waiting": 1
      },
      "shown": {
        "asked": [
          "GET /api/plugin/github/contributors",
          "POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "releasedWhileHidden": {
        "waiting": 0,
        "asked": []
      }
    },
    {
      "story": "a contributor's own lookup is the server's to hold",
      "name": "github-contributors",
      "reason": "budget_floor",
      "taken": {
        "asked": [
          "GET /api/plugin/github/contributors",
          "POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"]} -> started",
          "GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      }
    },
    {
      "story": "a contributor's own lookup is the server's to hold",
      "name": "github-contributors",
      "reason": "rate_limit",
      "taken": {
        "asked": [
          "GET /api/plugin/github/contributors",
          "POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"]} -> not_due",
          "GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      }
    }
  ]
}
? 0
```
