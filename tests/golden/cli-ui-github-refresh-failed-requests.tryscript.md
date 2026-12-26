---
cwd: ../..
sandbox: false
---
# Golden Test: A GitHub Refresh Request Gets No Answer

What a projection two surfaces hold sends when a request fails: the server has stopped,
so the connection is refused, or it answers 500. This is the third part of the session
`cli-ui-github-refresh-hold-lift.tryscript.md` pins, with the same recorded server and
clock, in a transcript of its own so that each stays short enough to review; the fifth
part follows it. An ask is judged by its own request (`createStandingAsk` in
`static/plugin-sdk-views.js`), so nothing is sent because a request failed.

An automatic ask whose request fails is not sent again, however long the surfaces hold
the projection. Once they have let it go, the next surface to take it sends the ask once
more, and a reader’s Retry sends one of the reader’s own.
A job whose reads fail is read again after a wait that doubles to a bound
(`PROJECTION_POLL_BACKOFF_CAP_MS`) and nothing is asked, so its end is seen once the
server answers. A first read that fails is one request, and so is each Retry.
While every request fails at a lift, the projection is read at the widening interval and
asked nothing, and the first read the server answers is followed by the one ask the lift
was due. A Retry pressed inside the notification of each failure adds that ask and no
other.

```console
$ node tests/dom/github-refresh-hold-lift-session.js failed-requests
{
  "stories": [
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "repo-metadata",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "repo-metadata",
      "login": null,
      "how": "no answer",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata -> running",
        "15:00:00 GET /api/plugin/github/repo-metadata -> no answer"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "repo-metadata",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> no answer"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "repo-metadata",
      "login": null,
      "how": "no answer",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/repo-metadata",
        "15:13:02 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/repo-metadata"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "repo-metadata",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "repo-metadata",
      "login": null,
      "how": "500",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata -> running",
        "15:00:00 GET /api/plugin/github/repo-metadata -> 500"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "repo-metadata",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> 500"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "repo-metadata",
      "login": null,
      "how": "500",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/repo-metadata",
        "15:13:02 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/repo-metadata"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a Retry pressed as a failure is shown is the only ask that follows it",
      "name": "repo-metadata",
      "login": null,
      "how": "no answer",
      "pressed": 3,
      "asks": [
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> no answer",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> no answer"
      ],
      "reads": 1,
      "work": "failed",
      "armed": []
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-activity",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/activity-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-activity",
      "login": null,
      "how": "no answer",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity -> running",
        "15:00:00 GET /api/plugin/github/activity -> no answer"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-activity",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/activity -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> no answer"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-activity",
      "login": null,
      "how": "no answer",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/activity",
        "15:13:02 POST /api/plugin/github/activity-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/activity"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-activity",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/activity-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-activity",
      "login": null,
      "how": "500",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity -> running",
        "15:00:00 GET /api/plugin/github/activity -> 500"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-activity",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/activity -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> 500"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-activity",
      "login": null,
      "how": "500",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/activity",
        "15:13:02 POST /api/plugin/github/activity-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/activity"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a Retry pressed as a failure is shown is the only ask that follows it",
      "name": "github-activity",
      "login": null,
      "how": "no answer",
      "pressed": 3,
      "asks": [
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> no answer",
        "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> no answer"
      ],
      "reads": 1,
      "work": "failed",
      "armed": []
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-releases",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/releases-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-releases",
      "login": null,
      "how": "no answer",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases -> running",
        "15:00:00 GET /api/plugin/github/releases -> no answer"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-releases",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/releases -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> no answer"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-releases",
      "login": null,
      "how": "no answer",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/releases",
        "15:13:02 POST /api/plugin/github/releases-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/releases"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-releases",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/releases-refresh {} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-releases",
      "login": null,
      "how": "500",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases -> running",
        "15:00:00 GET /api/plugin/github/releases -> 500"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-releases",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/releases -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> 500"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-releases",
      "login": null,
      "how": "500",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/releases",
        "15:13:02 POST /api/plugin/github/releases-refresh {} -> started",
        "15:13:02 GET /api/plugin/github/releases"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a Retry pressed as a failure is shown is the only ask that follows it",
      "name": "github-releases",
      "login": null,
      "how": "no answer",
      "pressed": 3,
      "asks": [
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> no answer",
        "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> no answer"
      ],
      "reads": 1,
      "work": "failed",
      "armed": []
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-contributors",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-contributors",
      "login": null,
      "how": "no answer",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors -> running",
        "15:00:00 GET /api/plugin/github/contributors -> no answer"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-contributors",
      "login": null,
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 GET /api/plugin/github/contributors -> no answer"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-contributors",
      "login": null,
      "how": "no answer",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/contributors",
        "15:13:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:13:02 GET /api/plugin/github/contributors"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-contributors",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-contributors",
      "login": null,
      "how": "500",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors -> running",
        "15:00:00 GET /api/plugin/github/contributors -> 500"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-contributors",
      "login": null,
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 GET /api/plugin/github/contributors -> 500"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-contributors",
      "login": null,
      "how": "500",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/contributors",
        "15:13:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:13:02 GET /api/plugin/github/contributors"
      ],
      "shown": [
        "in_flight",
        "held",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a Retry pressed as a failure is shown is the only ask that follows it",
      "name": "github-contributors",
      "login": null,
      "how": "no answer",
      "pressed": 3,
      "asks": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> no answer"
      ],
      "reads": 1,
      "work": "failed",
      "armed": []
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-contributors",
      "login": "octocat",
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-contributors",
      "login": "octocat",
      "how": "no answer",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors -> running",
        "15:00:00 GET /api/plugin/github/contributors -> no answer"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-contributors",
      "login": "octocat",
      "how": "no answer",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> no answer"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> no answer"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-contributors",
      "login": "octocat",
      "how": "no answer",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/contributors",
        "15:13:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:13:02 GET /api/plugin/github/contributors"
      ],
      "shown": [
        "in_flight",
        "idle",
        "held",
        "failed"
      ]
    },
    {
      "story": "an ask whose request fails is sent again when a reader comes back",
      "name": "github-contributors",
      "login": "octocat",
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "returned": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started"
      ],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> started"
      ],
      "shown": [
        "in_flight",
        "failed",
        "idle"
      ]
    },
    {
      "story": "a job whose reads fail is read at a widening interval to its end",
      "name": "github-contributors",
      "login": "octocat",
      "how": "500",
      "afterTheFirstRead": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors -> running",
        "15:00:00 GET /api/plugin/github/contributors -> 500"
      ],
      "work": "failed",
      "failing": {
        "reads": 7,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          30,
          30
        ]
      },
      "answersAgain": "idle",
      "asksSince": 0,
      "armed": []
    },
    {
      "story": "a first read that fails is not read again by itself",
      "name": "github-contributors",
      "login": "octocat",
      "how": "500",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> 500"
      ],
      "work": "failed",
      "hourLater": [],
      "armed": [],
      "retried": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> 500"
      ],
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "a server that fails at a lift is read at a widening interval and asked nothing",
      "name": "github-contributors",
      "login": "octocat",
      "how": "500",
      "failing": {
        "reads": 14,
        "asks": 0,
        "gaps": [
          2,
          4,
          8,
          16,
          32,
          60,
          60,
          60,
          60,
          60,
          60,
          60,
          60
        ]
      },
      "work": "failed",
      "answersAgain": [
        "15:13:02 GET /api/plugin/github/contributors",
        "15:13:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:13:02 GET /api/plugin/github/contributors"
      ],
      "shown": [
        "in_flight",
        "idle",
        "held",
        "failed"
      ]
    },
    {
      "story": "a Retry pressed as a failure is shown is the only ask that follows it",
      "name": "github-contributors",
      "login": "octocat",
      "how": "no answer",
      "pressed": 3,
      "asks": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> no answer",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> no answer"
      ],
      "reads": 1,
      "work": "failed",
      "armed": []
    }
  ]
}
? 0
```

## The Server Refuses the Ask

The fifth part of the session: the server answers the automatic ask, but with a refusal.
A refusal is an answer, so the ask is judged as answered.
A 409 carries no envelope, as the server answers once it serves no GitHub repository, so
the ask stays asked for the hold it was sent under.
Here the page’s clock runs a minute ahead of the server’s, so the page asks when the
hold lifts by its own clock; the reads that follow while the server goes on naming that
hold ask nothing, and the first that names none asks.
A client error (400), as a server of another version answers a body it does not take, is
not sent again when the surfaces take the projection again, as an ask that got a 500 or
no answer at all is, and a reader’s Retry still asks.

```console
$ node tests/dom/github-refresh-hold-lift-session.js refusals
{
  "stories": [
    {
      "story": "an answer with no envelope stays asked for the hold it was sent under",
      "name": "repo-metadata",
      "atLift": [
        "15:10:00 GET /api/plugin/github/repo-metadata",
        "15:10:00 POST /api/plugin/github/repo-metadata-refresh {} -> 409"
      ],
      "whileHeld": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "serverLifted": [
        "15:11:02 GET /api/plugin/github/repo-metadata",
        "15:11:02 POST /api/plugin/github/repo-metadata-refresh {} -> 409"
      ]
    },
    {
      "story": "an answer with no envelope stays asked for the hold it was sent under",
      "name": "github-activity",
      "atLift": [
        "15:10:00 GET /api/plugin/github/activity",
        "15:10:00 POST /api/plugin/github/activity-refresh {} -> 409"
      ],
      "whileHeld": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "serverLifted": [
        "15:11:02 GET /api/plugin/github/activity",
        "15:11:02 POST /api/plugin/github/activity-refresh {} -> 409"
      ]
    },
    {
      "story": "an answer with no envelope stays asked for the hold it was sent under",
      "name": "github-releases",
      "atLift": [
        "15:10:00 GET /api/plugin/github/releases",
        "15:10:00 POST /api/plugin/github/releases-refresh {} -> 409"
      ],
      "whileHeld": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "serverLifted": [
        "15:11:02 GET /api/plugin/github/releases",
        "15:11:02 POST /api/plugin/github/releases-refresh {} -> 409"
      ]
    },
    {
      "story": "an answer with no envelope stays asked for the hold it was sent under",
      "name": "github-contributors",
      "atLift": [
        "15:10:00 GET /api/plugin/github/contributors",
        "15:10:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> 409"
      ],
      "whileHeld": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          4,
          8,
          16
        ]
      },
      "serverLifted": [
        "15:11:02 GET /api/plugin/github/contributors",
        "15:11:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> 409"
      ]
    },
    {
      "story": "an ask the server refuses is not sent again when a reader comes back",
      "name": "repo-metadata",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> 400"
      ],
      "work": "failed",
      "returned": [],
      "retried": [
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started"
      ]
    },
    {
      "story": "an ask the server refuses is not sent again when a reader comes back",
      "name": "github-activity",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> 400"
      ],
      "work": "failed",
      "returned": [],
      "retried": [
        "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started"
      ]
    },
    {
      "story": "an ask the server refuses is not sent again when a reader comes back",
      "name": "github-releases",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> 400"
      ],
      "work": "failed",
      "returned": [],
      "retried": [
        "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started"
      ]
    },
    {
      "story": "an ask the server refuses is not sent again when a reader comes back",
      "name": "github-contributors",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> 400"
      ],
      "work": "failed",
      "returned": [],
      "retried": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started"
      ]
    },
    {
      "story": "an ask the server refuses is not sent again when a reader comes back",
      "name": "github-contributors",
      "login": "octocat",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> 400"
      ],
      "work": "failed",
      "returned": [],
      "retried": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> started"
      ]
    }
  ]
}
? 0
```
