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
The releases the repository’s metadata holds are its first ones only: topping that list
up is a warm-up’s ask whoever wants it, and is sent once.
A held projection asks nothing until its hold’s time, then reads and makes the automatic
ask it held. So does one whose ask is answered with a hold that began while the ask was
on its way. An answer that still names a time already due, as from a server whose clock
is behind, or a read that fails, is read again after a wait (`REVALIDATION_RETRY_MS`)
that doubles to a bound (`REVALIDATION_RETRY_MAX_MS`), and a server that keeps naming a
time a moment ahead is read no faster.
An ask the server refused is not made again while its answers name the same hold.
The hourly ceiling, which names no time, is read again only when a surface takes the
projection.
The one timer lives while a surface holds the projection and for the run that
armed it, and a lift on a hidden page waits until the page is shown.
A contributor’s own page sends its first lookup whatever the hold, for the server to
judge. A lift asks speculatively only when every surface holding the projection took it
so, and a hold weeks ahead waits as long as the platform’s timer can count
(`MAX_TIMER_DELAY_MS`), then reads once and waits again.
When the page shows another repository, each projection is asked for afresh, whatever
was asked for the first.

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
      "story": "a partial list is topped up as a warm-up, once",
      "name": "github-releases",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> not_due"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "returned": {
        "asked": [],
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
      "story": "a hold that begins while the ask is on its way is asked at when it lifts",
      "name": "repo-metadata",
      "held": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata -> takes 1 s",
          "15:00:01 answered GET /api/plugin/github/repo-metadata",
          "15:00:01 POST /api/plugin/github/repo-metadata-refresh {} -> takes 1 s",
          "15:00:02 answered POST /api/plugin/github/repo-metadata-refresh {} -> not_due"
        ],
        "work": "held",
        "said": "GitHub rate limit reached. Next attempt after 3:10 PM.",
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
    },
    {
      "story": "another repository's projections are asked for afresh",
      "name": "repo-metadata",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata"
      ],
      "other": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata"
      ]
    },
    {
      "story": "another repository's projections are asked for afresh",
      "name": "github-activity",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity"
      ],
      "other": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity"
      ]
    },
    {
      "story": "another repository's projections are asked for afresh",
      "name": "github-releases",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases"
      ],
      "other": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases"
      ]
    },
    {
      "story": "another repository's projections are asked for afresh",
      "name": "github-contributors",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ],
      "other": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ]
    },
    {
      "story": "another repository's projections are asked for afresh",
      "name": "github-contributors",
      "login": "octocat",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ],
      "other": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ]
    }
  ]
}
? 0
```

## A Job That Starts and Then Fails

What each projection asks after a job the server started has failed.
An automatic ask is made once for each hold its answers name (`createStandingAsk` in
`static/plugin-sdk-views.js`), and an ask whose job runs is judged by the first answer
that says the job ended.
The recorded server stamps a failure as the real one does: a read then names a backoff
until the failure’s freshness window has passed, an automatic ask during it is refused,
and a reader’s Retry passes it.

A job that fails leaves a backoff.
Nothing is asked while it stands, and when it lifts the projection reads and makes the
ask it made before, once, for as long as jobs fail; a job that ends well is the last.
This holds for each source’s own ask and for a contributor’s own page.
A job GitHub refuses for a few seconds (`Retry-After`) leaves a rate limit and, behind
it, the backoff: the projection reads when the limit lifts and asks when the backoff
does. So does a contributor’s own page, though the server would let its lookup through a
backoff. A reader’s Retry is sent whatever hold stands, and when its job fails too the
projection asks by itself at the lift of the backoff that failure left, not at the
earlier one’s. A Retry that gets no answer leaves the backoff standing, and the
projection asks when that lifts.
A warm-up whose job failed asks again as a warm-up.
A server whose clock is behind goes on naming the backoff at its time: the projection
reads again after a wait and asks only once the server names none.
A page whose clock runs well ahead finds each hold’s time passed already as it hears of
the hold.
No job starts inside a backoff even so: the server refuses each ask made there,
and a contributor’s own page, whose lookup it would let through, sends none while it
names any hold. A hold is its reason and its time.
When another page’s Retry fails too before the backoff lifts, the server names the
backoff again at a later time, and the page whose clock runs ahead asks once for it,
which the server holds, and again when the server names none.
A backoff that lifts while no surface holds the projection arms no timer, and the
surface that takes it next reads and asks as itself.

```console
$ node tests/dom/github-refresh-hold-lift-session.js failed-jobs
{
  "backoffSeconds": 180,
  "stories": [
    {
      "story": "a job that fails is asked for again each time its backoff lifts",
      "name": "repo-metadata",
      "login": null,
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/repo-metadata -> running",
          "15:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "failedAgain": {
        "asked": [
          "15:03:00 GET /api/plugin/github/repo-metadata",
          "15:03:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/repo-metadata -> running",
          "15:03:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      },
      "healed": {
        "asked": [
          "15:06:00 GET /api/plugin/github/repo-metadata",
          "15:06:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:06:00 GET /api/plugin/github/repo-metadata -> running",
          "15:06:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "hourLater": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job that fails is asked for again each time its backoff lifts",
      "name": "github-activity",
      "login": null,
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/activity -> running",
          "15:00:00 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "failedAgain": {
        "asked": [
          "15:03:00 GET /api/plugin/github/activity",
          "15:03:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/activity -> running",
          "15:03:00 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      },
      "healed": {
        "asked": [
          "15:06:00 GET /api/plugin/github/activity",
          "15:06:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:06:00 GET /api/plugin/github/activity -> running",
          "15:06:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "hourLater": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job that fails is asked for again each time its backoff lifts",
      "name": "github-releases",
      "login": null,
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases -> running",
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "failedAgain": {
        "asked": [
          "15:03:00 GET /api/plugin/github/releases",
          "15:03:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/releases -> running",
          "15:03:00 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      },
      "healed": {
        "asked": [
          "15:06:00 GET /api/plugin/github/releases",
          "15:06:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:06:00 GET /api/plugin/github/releases -> running",
          "15:06:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "hourLater": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job that fails is asked for again each time its backoff lifts",
      "name": "github-contributors",
      "login": null,
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors -> running",
          "15:00:00 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "failedAgain": {
        "asked": [
          "15:03:00 GET /api/plugin/github/contributors",
          "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:03:00 GET /api/plugin/github/contributors -> running",
          "15:03:00 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      },
      "healed": {
        "asked": [
          "15:06:00 GET /api/plugin/github/contributors",
          "15:06:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:06:00 GET /api/plugin/github/contributors -> running",
          "15:06:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "hourLater": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job that fails is asked for again each time its backoff lifts",
      "name": "github-contributors",
      "login": "octocat",
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors -> running",
          "15:00:00 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "before": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "failedAgain": {
        "asked": [
          "15:03:00 GET /api/plugin/github/contributors",
          "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:03:00 GET /api/plugin/github/contributors -> running",
          "15:03:00 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      },
      "healed": {
        "asked": [
          "15:06:00 GET /api/plugin/github/contributors",
          "15:06:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:06:00 GET /api/plugin/github/contributors -> running",
          "15:06:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      },
      "hourLater": {
        "asked": [],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      "name": "repo-metadata",
      "login": null,
      "refused": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:03 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/repo-metadata",
          "15:03:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      "name": "github-activity",
      "login": null,
      "refused": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:03 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/activity",
          "15:03:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      "name": "github-releases",
      "login": null,
      "refused": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:03 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/releases",
          "15:03:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      "name": "github-contributors",
      "login": null,
      "refused": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:03 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/contributors",
          "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:03:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      "name": "github-contributors",
      "login": "octocat",
      "refused": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:03 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/contributors",
          "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:03:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that fails is asked for again when its backoff lifts",
      "name": "repo-metadata",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "15:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "atFirstBackoff": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:30 GET /api/plugin/github/repo-metadata",
          "15:03:30 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:03:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that fails is asked for again when its backoff lifts",
      "name": "github-activity",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "15:00:30 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "atFirstBackoff": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:30 GET /api/plugin/github/activity",
          "15:03:30 POST /api/plugin/github/activity-refresh {} -> started",
          "15:03:30 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that fails is asked for again when its backoff lifts",
      "name": "github-releases",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "15:00:30 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "atFirstBackoff": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:30 GET /api/plugin/github/releases",
          "15:03:30 POST /api/plugin/github/releases-refresh {} -> started",
          "15:03:30 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that fails is asked for again when its backoff lifts",
      "name": "github-contributors",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started",
          "15:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "atFirstBackoff": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:30Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:30 GET /api/plugin/github/contributors",
          "15:03:30 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:03:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that gets no answer leaves the backoff's lift to be asked at",
      "name": "repo-metadata",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> no answer"
        ],
        "work": "failed",
        "said": null,
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/repo-metadata",
          "15:03:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that gets no answer leaves the backoff's lift to be asked at",
      "name": "github-activity",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> no answer"
        ],
        "work": "failed",
        "said": null,
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/activity",
          "15:03:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that gets no answer leaves the backoff's lift to be asked at",
      "name": "github-releases",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> no answer"
        ],
        "work": "failed",
        "said": null,
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/releases",
          "15:03:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:03:00 GET /api/plugin/github/releases"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a reader's Retry that gets no answer leaves the backoff's lift to be asked at",
      "name": "github-contributors",
      "retried": {
        "asked": [
          "15:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> no answer"
        ],
        "work": "failed",
        "said": null,
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/contributors",
          "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:03:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a warm-up whose job failed is asked for again as a warm-up",
      "name": "github-activity",
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/activity",
          "15:03:00 POST /api/plugin/github/activity-refresh {\"speculative\":true} -> started",
          "15:03:00 GET /api/plugin/github/activity"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      }
    },
    {
      "story": "a warm-up whose job failed is asked for again as a warm-up",
      "name": "github-releases",
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": [
          "2026-12-20T15:03:00Z"
        ]
      },
      "lifted": {
        "asked": [
          "15:03:00 GET /api/plugin/github/releases",
          "15:03:00 POST /api/plugin/github/releases-refresh {\"speculative\":true} -> started",
          "15:03:00 GET /api/plugin/github/releases"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:06 PM.",
        "armed": [
          "2026-12-20T15:06:00Z"
        ]
      }
    },
    {
      "story": "a failed job's backoff on a server whose clock is behind is asked at once it lifts",
      "name": "repo-metadata",
      "failed": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:02 PM.",
        "armed": [
          "2026-12-20T15:02:55Z"
        ]
      },
      "atItsTime": {
        "asked": [
          "15:02:55 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:02 PM.",
        "armed": [
          "2026-12-20T15:02:57Z"
        ]
      },
      "minuteLater": {
        "asked": [
          "15:02:57 GET /api/plugin/github/repo-metadata",
          "15:03:01 GET /api/plugin/github/repo-metadata",
          "15:03:01 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:03:01 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    },
    {
      "story": "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
      "name": "repo-metadata",
      "login": null,
      "startedAt": [
        "15:00:00",
        "15:03:02",
        "15:06:04",
        "15:09:06",
        "15:12:08",
        "15:15:10",
        "15:18:12"
      ],
      "refusedAt": [
        "15:00:14",
        "15:03:16",
        "15:06:18",
        "15:09:20",
        "15:12:22",
        "15:15:24",
        "15:18:26"
      ],
      "reads": 62
    },
    {
      "story": "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
      "name": "github-activity",
      "login": null,
      "startedAt": [
        "15:00:00",
        "15:03:02",
        "15:06:04",
        "15:09:06",
        "15:12:08",
        "15:15:10",
        "15:18:12"
      ],
      "refusedAt": [
        "15:00:14",
        "15:03:16",
        "15:06:18",
        "15:09:20",
        "15:12:22",
        "15:15:24",
        "15:18:26"
      ],
      "reads": 62
    },
    {
      "story": "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
      "name": "github-releases",
      "login": null,
      "startedAt": [
        "15:00:00",
        "15:03:02",
        "15:06:04",
        "15:09:06",
        "15:12:08",
        "15:15:10",
        "15:18:12"
      ],
      "refusedAt": [
        "15:00:14",
        "15:03:16",
        "15:06:18",
        "15:09:20",
        "15:12:22",
        "15:15:24",
        "15:18:26"
      ],
      "reads": 62
    },
    {
      "story": "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
      "name": "github-contributors",
      "login": null,
      "startedAt": [
        "15:00:00",
        "15:03:02",
        "15:06:04",
        "15:09:06",
        "15:12:08",
        "15:15:10",
        "15:18:12"
      ],
      "refusedAt": [
        "15:00:14",
        "15:03:16",
        "15:06:18",
        "15:09:20",
        "15:12:22",
        "15:15:24",
        "15:18:26"
      ],
      "reads": 62
    },
    {
      "story": "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
      "name": "github-contributors",
      "login": "octocat",
      "startedAt": [
        "15:00:00",
        "15:03:02",
        "15:06:04",
        "15:09:06",
        "15:12:08",
        "15:15:10",
        "15:18:12"
      ],
      "refusedAt": [],
      "reads": 62
    },
    {
      "story": "a backoff named again at a later time is another hold",
      "name": "repo-metadata",
      "failed": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata"
      ],
      "untilTheRetry": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "sinceTheRetry": [
        "15:01:02 GET /api/plugin/github/repo-metadata",
        "15:01:02 POST /api/plugin/github/repo-metadata-refresh {} -> not_due",
        "15:02:02 GET /api/plugin/github/repo-metadata",
        "15:03:02 GET /api/plugin/github/repo-metadata",
        "15:04:02 GET /api/plugin/github/repo-metadata",
        "15:04:02 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:04:02 GET /api/plugin/github/repo-metadata"
      ]
    },
    {
      "story": "a backoff named again at a later time is another hold",
      "name": "github-activity",
      "failed": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity"
      ],
      "untilTheRetry": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "sinceTheRetry": [
        "15:01:02 GET /api/plugin/github/activity",
        "15:01:02 POST /api/plugin/github/activity-refresh {} -> not_due",
        "15:02:02 GET /api/plugin/github/activity",
        "15:03:02 GET /api/plugin/github/activity",
        "15:04:02 GET /api/plugin/github/activity",
        "15:04:02 POST /api/plugin/github/activity-refresh {} -> started",
        "15:04:02 GET /api/plugin/github/activity"
      ]
    },
    {
      "story": "a backoff named again at a later time is another hold",
      "name": "github-releases",
      "failed": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases"
      ],
      "untilTheRetry": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "sinceTheRetry": [
        "15:01:02 GET /api/plugin/github/releases",
        "15:01:02 POST /api/plugin/github/releases-refresh {} -> not_due",
        "15:02:02 GET /api/plugin/github/releases",
        "15:03:02 GET /api/plugin/github/releases",
        "15:04:02 GET /api/plugin/github/releases",
        "15:04:02 POST /api/plugin/github/releases-refresh {} -> started",
        "15:04:02 GET /api/plugin/github/releases"
      ]
    },
    {
      "story": "a backoff named again at a later time is another hold",
      "name": "github-contributors",
      "failed": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ],
      "untilTheRetry": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "sinceTheRetry": [
        "15:01:02 GET /api/plugin/github/contributors",
        "15:01:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> not_due",
        "15:02:02 GET /api/plugin/github/contributors",
        "15:03:02 GET /api/plugin/github/contributors",
        "15:04:02 GET /api/plugin/github/contributors",
        "15:04:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:04:02 GET /api/plugin/github/contributors"
      ]
    },
    {
      "story": "a backoff that lifted with no surface holding it is asked at when one takes it",
      "name": "github-activity",
      "unheld": {
        "asked": [],
        "work": "held",
        "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
        "armed": []
      },
      "opened": {
        "asked": [
          "15:04:00 GET /api/plugin/github/activity",
          "15:04:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:04:00 GET /api/plugin/github/activity"
        ],
        "work": "idle",
        "said": null,
        "armed": []
      }
    }
  ]
}
? 0
```
