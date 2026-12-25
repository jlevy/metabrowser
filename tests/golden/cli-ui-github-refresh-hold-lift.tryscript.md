---
cwd: ../..
sandbox: false
---
# Golden Test: A GitHub Refresh Hold Lifts

What each GitHub projection asks while the server holds its automatic ask, and when it
asks again (`revalidateAt` in `static/plugin-sdk-views.js`). The session runs the
production object store and GitHub sources against one recorded server on one recorded
clock, and prints every request the server is asked, at its time and with how each POST
was answered, what `mb.refreshWork` says, and the revalidation the store has armed.

A warm-up refused by its own speculative share is answered with the page’s own hold,
none, so the page that opens next asks.
A held projection asks nothing until its hold’s time, then reads and makes the automatic
ask it held. An answer that still names a time already due, as from a server whose clock
is behind, or a read that fails, is read again after a wait (`REVALIDATION_RETRY_MS`)
that doubles to a bound (`REVALIDATION_RETRY_MAX_MS`), and a server that keeps naming a
time a moment ahead is read no faster.
The hourly ceiling, which names no time, is read again only when a surface takes the
projection.
The one timer lives while a surface holds the projection and for the run that
armed it, and a lift on a hidden page waits until the page is shown.
A contributor’s own lookup is sent whatever the hold, for the server to judge.
A lift asks speculatively only when every surface holding the projection took it so, and
a hold weeks ahead waits as long as the platform’s timer can count
(`MAX_TIMER_DELAY_MS`), then reads once and waits again.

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
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {\"speculative\":true} -> not_due"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "opened": {
        "asked": [
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/activity"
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
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> not_due"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "opened": {
        "asked": [
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases"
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
          "15:00:00 GET /api/plugin/github/repo-metadata"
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
          "15:10:00 GET /api/plugin/github/repo-metadata",
          "15:10:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:10:00 GET /api/plugin/github/repo-metadata"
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
          "15:00:00 GET /api/plugin/github/activity"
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
          "15:10:00 GET /api/plugin/github/activity",
          "15:10:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:10:00 GET /api/plugin/github/activity"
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
          "15:00:00 GET /api/plugin/github/releases"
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
          "15:10:00 GET /api/plugin/github/releases",
          "15:10:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:10:00 GET /api/plugin/github/releases"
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
          "15:00:00 GET /api/plugin/github/contributors"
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
          "15:10:00 GET /api/plugin/github/contributors",
          "15:10:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a server whose clock is behind is read again until it lets the ask through",
      "name": "github-activity",
      "atLift": {
        "asked": [
          "15:10:00 GET /api/plugin/github/activity",
          "15:10:00 POST /api/plugin/github/activity-refresh {} -> not_due"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:02Z"
        ]
      },
      "minuteLater": {
        "asked": [
          "15:10:02 GET /api/plugin/github/activity",
          "15:10:02 POST /api/plugin/github/activity-refresh {} -> not_due",
          "15:10:06 GET /api/plugin/github/activity",
          "15:10:06 POST /api/plugin/github/activity-refresh {} -> started",
          "15:10:06 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a read at the lift that fails is tried again",
      "name": "repo-metadata",
      "atLift": {
        "asked": [
          "15:10:00 GET /api/plugin/github/repo-metadata -> 503"
        ],
        "work": "failed",
        "said": null,
        "armed": [
          "2026-12-20T15:10:02Z"
        ]
      },
      "minuteLater": {
        "asked": [
          "15:10:02 GET /api/plugin/github/repo-metadata",
          "15:10:02 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:10:02 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a server naming a time a moment ahead is read at a widening interval",
      "name": "github-activity",
      "readsAt": [
        "15:00:00",
        "15:00:02",
        "15:00:06",
        "15:00:14",
        "15:00:30",
        "15:01:02",
        "15:02:02",
        "15:03:02",
        "15:04:02",
        "15:05:02",
        "15:06:02",
        "15:07:02",
        "15:08:02",
        "15:09:02"
      ],
      "posts": 0,
      "seen": [
        "held"
      ],
      "armed": 1
    },
    {
      "story": "a hold naming no time is read again when a surface takes it",
      "name": "repo-metadata",
      "held": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata"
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
          "17:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Background GitHub updates are paused for this hour.",
        "armed": []
      },
      "takenAfterLift": {
        "asked": [
          "17:00:00 GET /api/plugin/github/repo-metadata",
          "17:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "17:00:00 GET /api/plugin/github/repo-metadata"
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
          "15:00:00 GET /api/plugin/github/releases"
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
          "15:09:00 GET /api/plugin/github/releases"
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
          "15:09:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> not_due"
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
          "15:10:00 GET /api/plugin/github/contributors",
          "15:10:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/contributors"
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
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors"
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
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> not_due",
          "15:00:00 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
        "armed": [
          "2026-12-20T15:10:00Z"
        ]
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-activity",
      "holders": [
        "speculative"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/activity",
          "15:10:00 POST /api/plugin/github/activity-refresh {\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-activity",
      "holders": [
        "speculative",
        "eager"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/activity",
          "15:10:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:10:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-activity",
      "holders": [
        "speculative",
        "eager, released"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/activity",
          "15:10:00 POST /api/plugin/github/activity-refresh {\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-releases",
      "holders": [
        "speculative"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/releases",
          "15:10:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-releases",
      "holders": [
        "speculative",
        "eager"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/releases",
          "15:10:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:10:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a lift asks as eagerly as its holders",
      "name": "github-releases",
      "holders": [
        "speculative",
        "eager, released"
      ],
      "lifted": {
        "asked": [
          "15:10:00 GET /api/plugin/github/releases",
          "15:10:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> started",
          "15:10:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a hold weeks ahead waits within the platform's timer",
      "name": "repo-metadata",
      "held": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 2/18/27, 3:00 PM.",
        "armed": [
          "2027-01-14T11:31:23.647Z"
        ]
      },
      "dayLater": {
        "asked": [],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 2/18/27, 3:00 PM.",
        "armed": [
          "2027-01-14T11:31:23.647Z"
        ]
      },
      "atBound": {
        "asked": [
          "11:31:23 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 2/18/27, 3:00 PM.",
        "armed": [
          "2027-02-08T08:02:47.294Z"
        ]
      }
    }
  ]
}
? 0
```
