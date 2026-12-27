---
cwd: ../..
sandbox: false
---
# Golden Test: The Browser Loses Its Connection and Has It Back

What each GitHub projection asks when the browser goes offline and comes back
(`onConnectivityChange` of the sources in `static/plugin-sdk-views.js`). This is the
fourth part of the session `cli-ui-github-refresh-hold-lift.tryscript.md` pins, with the
same recorded server and clock, in a transcript of its own so that each stays short
enough to review. The server can be on the reader’s own machine, and then answers
throughout, or on another one, and then its requests fail while the connection is gone.

An ask on its way as the connection goes is given up without poisoning the projection to
`failed`, nothing is sent while it is gone, and the ask is sent once when it is back.
The lookup a contributor’s own page lost (aborted or answered with a transport error) is
still its first, which a non-rate-limit hold does not stop.
So is one that got no answer, once for each time the connection comes back, showing work
in flight while the retry is on the wire and clearing any prior failure if a 409 carries
no envelope.
A reader’s press on its way ends `aborted`, with no failure said and nothing
sent in its place, and never resets an answered contributor page back to a first lookup.
A connection that comes back clears a `network_error` backoff hold
(`clearNetworkErrorBackoffHold`) and passes no other hold: a non-network failed job’s
backoff is waited out, on a contributor’s own page as elsewhere, and asked at when it
lifts. Where the lift and the connection come in the same instant, one ask is answered:
an in-flight read finishes before asking, and a read a lift is owed can take the place
of an ask the connection sent first.
A job the connection was lost under, or one a contributor’s own page started before the
reader left and returned, is followed to its end, and nothing is asked.

```console
$ node tests/dom/github-refresh-hold-lift-session.js reconnects
{
  "stories": [
    {
      "story": "an ask the connection took with it is sent once it is back",
      "name": "repo-metadata",
      "login": null,
      "sent": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> never answered"
      ],
      "lost": [
        "15:00:00 given up POST /api/plugin/github/repo-metadata-refresh {}: AbortError"
      ],
      "lostWork": "idle",
      "lostError": false,
      "hourLater": [],
      "back": [
        "16:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "16:00:00 GET /api/plugin/github/repo-metadata"
      ],
      "work": "idle"
    },
    {
      "story": "a press the connection took with it is told aborted",
      "name": "repo-metadata",
      "login": null,
      "lost": [
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> never answered",
        "15:00:00 given up POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}: AbortError"
      ],
      "ended": "aborted",
      "work": "idle",
      "back": []
    },
    {
      "story": "an ask that got no answer is sent once each time the connection is back",
      "name": "repo-metadata",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> no answer"
      ],
      "returns": [
        [
          "15:01:00 POST /api/plugin/github/repo-metadata-refresh {} -> no answer"
        ],
        [
          "15:02:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:02:00 GET /api/plugin/github/repo-metadata"
        ]
      ],
      "work": "idle"
    },
    {
      "story": "a backoff that stands when the connection is back is waited out",
      "name": "repo-metadata",
      "login": null,
      "failed": [
        "15:00:00 GET /api/plugin/github/repo-metadata",
        "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/repo-metadata"
      ],
      "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
      "back": [],
      "lifted": [
        "15:03:00 GET /api/plugin/github/repo-metadata",
        "15:03:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:03:00 GET /api/plugin/github/repo-metadata"
      ],
      "work": "idle"
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "repo-metadata",
      "login": null,
      "first": "the lift",
      "asked": [
        "15:03:00 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/repo-metadata",
        "15:03:01 POST /api/plugin/github/repo-metadata-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/repo-metadata"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "repo-metadata",
      "login": null,
      "first": "the connection",
      "asked": [
        "15:03:00 POST /api/plugin/github/repo-metadata-refresh {} -> takes 1 s",
        "15:03:00 given up POST /api/plugin/github/repo-metadata-refresh {}: AbortError",
        "15:03:00 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/repo-metadata",
        "15:03:01 POST /api/plugin/github/repo-metadata-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/repo-metadata"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a job the connection was lost under is followed to its end",
      "name": "repo-metadata",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/repo-metadata",
        "15:00:01 POST /api/plugin/github/repo-metadata-refresh {} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/repo-metadata-refresh {} -> started",
        "15:00:02 GET /api/plugin/github/repo-metadata -> takes 1 s",
        "15:00:03 answered GET /api/plugin/github/repo-metadata -> no answer"
      ],
      "gone": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          2,
          4,
          8
        ]
      },
      "back": {
        "reads": 3,
        "asks": 0,
        "gaps": [
          0,
          0
        ]
      },
      "work": "idle",
      "armed": []
    },
    {
      "story": "an ask the connection took with it is sent once it is back",
      "name": "github-activity",
      "login": null,
      "sent": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> never answered"
      ],
      "lost": [
        "15:00:00 given up POST /api/plugin/github/activity-refresh {}: AbortError"
      ],
      "lostWork": "idle",
      "lostError": false,
      "hourLater": [],
      "back": [
        "16:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "16:00:00 GET /api/plugin/github/activity"
      ],
      "work": "idle"
    },
    {
      "story": "a press the connection took with it is told aborted",
      "name": "github-activity",
      "login": null,
      "lost": [
        "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> never answered",
        "15:00:00 given up POST /api/plugin/github/activity-refresh {\"retry\":true}: AbortError"
      ],
      "ended": "aborted",
      "work": "idle",
      "back": []
    },
    {
      "story": "an ask that got no answer is sent once each time the connection is back",
      "name": "github-activity",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> no answer"
      ],
      "returns": [
        [
          "15:01:00 POST /api/plugin/github/activity-refresh {} -> no answer"
        ],
        [
          "15:02:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:02:00 GET /api/plugin/github/activity"
        ]
      ],
      "work": "idle"
    },
    {
      "story": "a backoff that stands when the connection is back is waited out",
      "name": "github-activity",
      "login": null,
      "failed": [
        "15:00:00 GET /api/plugin/github/activity",
        "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/activity"
      ],
      "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
      "back": [],
      "lifted": [
        "15:03:00 GET /api/plugin/github/activity",
        "15:03:00 POST /api/plugin/github/activity-refresh {} -> started",
        "15:03:00 GET /api/plugin/github/activity"
      ],
      "work": "idle"
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-activity",
      "login": null,
      "first": "the lift",
      "asked": [
        "15:03:00 GET /api/plugin/github/activity -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/activity",
        "15:03:01 POST /api/plugin/github/activity-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/activity-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/activity -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/activity"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-activity",
      "login": null,
      "first": "the connection",
      "asked": [
        "15:03:00 POST /api/plugin/github/activity-refresh {} -> takes 1 s",
        "15:03:00 given up POST /api/plugin/github/activity-refresh {}: AbortError",
        "15:03:00 GET /api/plugin/github/activity -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/activity",
        "15:03:01 POST /api/plugin/github/activity-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/activity-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/activity -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/activity"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a job the connection was lost under is followed to its end",
      "name": "github-activity",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/activity -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/activity",
        "15:00:01 POST /api/plugin/github/activity-refresh {} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/activity-refresh {} -> started",
        "15:00:02 GET /api/plugin/github/activity -> takes 1 s",
        "15:00:03 answered GET /api/plugin/github/activity -> no answer"
      ],
      "gone": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          2,
          4,
          8
        ]
      },
      "back": {
        "reads": 3,
        "asks": 0,
        "gaps": [
          0,
          0
        ]
      },
      "work": "idle",
      "armed": []
    },
    {
      "story": "an ask the connection took with it is sent once it is back",
      "name": "github-releases",
      "login": null,
      "sent": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> never answered"
      ],
      "lost": [
        "15:00:00 given up POST /api/plugin/github/releases-refresh {}: AbortError"
      ],
      "lostWork": "idle",
      "lostError": false,
      "hourLater": [],
      "back": [
        "16:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "16:00:00 GET /api/plugin/github/releases"
      ],
      "work": "idle"
    },
    {
      "story": "a press the connection took with it is told aborted",
      "name": "github-releases",
      "login": null,
      "lost": [
        "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> never answered",
        "15:00:00 given up POST /api/plugin/github/releases-refresh {\"retry\":true}: AbortError"
      ],
      "ended": "aborted",
      "work": "idle",
      "back": []
    },
    {
      "story": "an ask that got no answer is sent once each time the connection is back",
      "name": "github-releases",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> no answer"
      ],
      "returns": [
        [
          "15:01:00 POST /api/plugin/github/releases-refresh {} -> no answer"
        ],
        [
          "15:02:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:02:00 GET /api/plugin/github/releases"
        ]
      ],
      "work": "idle"
    },
    {
      "story": "a backoff that stands when the connection is back is waited out",
      "name": "github-releases",
      "login": null,
      "failed": [
        "15:00:00 GET /api/plugin/github/releases",
        "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:00 GET /api/plugin/github/releases"
      ],
      "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
      "back": [],
      "lifted": [
        "15:03:00 GET /api/plugin/github/releases",
        "15:03:00 POST /api/plugin/github/releases-refresh {} -> started",
        "15:03:00 GET /api/plugin/github/releases"
      ],
      "work": "idle"
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-releases",
      "login": null,
      "first": "the lift",
      "asked": [
        "15:03:00 GET /api/plugin/github/releases -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/releases",
        "15:03:01 POST /api/plugin/github/releases-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/releases-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/releases -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/releases"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-releases",
      "login": null,
      "first": "the connection",
      "asked": [
        "15:03:00 POST /api/plugin/github/releases-refresh {} -> takes 1 s",
        "15:03:00 given up POST /api/plugin/github/releases-refresh {}: AbortError",
        "15:03:00 GET /api/plugin/github/releases -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/releases",
        "15:03:01 POST /api/plugin/github/releases-refresh {} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/releases-refresh {} -> started",
        "15:03:02 GET /api/plugin/github/releases -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/releases"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a job the connection was lost under is followed to its end",
      "name": "github-releases",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/releases -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/releases",
        "15:00:01 POST /api/plugin/github/releases-refresh {} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/releases-refresh {} -> started",
        "15:00:02 GET /api/plugin/github/releases -> takes 1 s",
        "15:00:03 answered GET /api/plugin/github/releases -> no answer"
      ],
      "gone": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          2,
          4,
          8
        ]
      },
      "back": {
        "reads": 3,
        "asks": 0,
        "gaps": [
          0,
          0
        ]
      },
      "work": "idle",
      "armed": []
    },
    {
      "story": "an ask the connection took with it is sent once it is back",
      "name": "github-contributors",
      "login": null,
      "sent": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> never answered"
      ],
      "lost": [
        "15:00:00 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true}: AbortError"
      ],
      "lostWork": "idle",
      "lostError": false,
      "hourLater": [],
      "back": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "16:00:00 GET /api/plugin/github/contributors"
      ],
      "work": "idle"
    },
    {
      "story": "a press the connection took with it is told aborted",
      "name": "github-contributors",
      "login": null,
      "lost": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> never answered",
        "15:00:00 given up POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]}: AbortError"
      ],
      "ended": "aborted",
      "work": "idle",
      "back": []
    },
    {
      "story": "an ask that got no answer is sent once each time the connection is back",
      "name": "github-contributors",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> no answer"
      ],
      "returns": [
        [
          "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> no answer"
        ],
        [
          "15:02:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:02:00 GET /api/plugin/github/contributors"
        ]
      ],
      "work": "idle"
    },
    {
      "story": "a backoff that stands when the connection is back is waited out",
      "name": "github-contributors",
      "login": null,
      "failed": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ],
      "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
      "back": [],
      "lifted": [
        "15:03:00 GET /api/plugin/github/contributors",
        "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:03:00 GET /api/plugin/github/contributors"
      ],
      "work": "idle"
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-contributors",
      "login": null,
      "first": "the lift",
      "asked": [
        "15:03:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/contributors",
        "15:03:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:03:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/contributors"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-contributors",
      "login": null,
      "first": "the connection",
      "asked": [
        "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> takes 1 s",
        "15:03:00 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true}: AbortError",
        "15:03:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/contributors",
        "15:03:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:03:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/contributors"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a job the connection was lost under is followed to its end",
      "name": "github-contributors",
      "login": null,
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/contributors",
        "15:00:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
        "15:00:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:00:03 answered GET /api/plugin/github/contributors -> no answer"
      ],
      "gone": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          2,
          4,
          8
        ]
      },
      "back": {
        "reads": 3,
        "asks": 0,
        "gaps": [
          0,
          0
        ]
      },
      "work": "idle",
      "armed": []
    },
    {
      "story": "an ask the connection took with it is sent once it is back",
      "name": "github-contributors",
      "login": "octocat",
      "sent": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> never answered"
      ],
      "lost": [
        "15:00:00 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true}: AbortError"
      ],
      "lostWork": "held",
      "lostError": false,
      "hourLater": [],
      "back": [
        "16:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "16:00:00 GET /api/plugin/github/contributors"
      ],
      "work": "held"
    },
    {
      "story": "a press the connection took with it is told aborted",
      "name": "github-contributors",
      "login": "octocat",
      "lost": [
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> never answered",
        "15:00:00 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true}: AbortError"
      ],
      "ended": "aborted",
      "work": "idle",
      "back": []
    },
    {
      "story": "an ask that got no answer is sent once each time the connection is back",
      "name": "github-contributors",
      "login": "octocat",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> no answer"
      ],
      "returns": [
        [
          "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> no answer"
        ],
        [
          "15:02:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
          "15:02:00 GET /api/plugin/github/contributors"
        ]
      ],
      "work": "idle"
    },
    {
      "story": "a backoff that stands when the connection is back is waited out",
      "name": "github-contributors",
      "login": "octocat",
      "failed": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:00 GET /api/plugin/github/contributors"
      ],
      "said": "Waiting before asking GitHub again. Next attempt after 3:03 PM.",
      "back": [],
      "lifted": [
        "15:03:00 GET /api/plugin/github/contributors",
        "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:03:00 GET /api/plugin/github/contributors"
      ],
      "work": "idle"
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-contributors",
      "login": "octocat",
      "first": "the lift",
      "asked": [
        "15:03:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/contributors",
        "15:03:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:03:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/contributors"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a lift and a reconnect that coincide end in one ask answered",
      "name": "github-contributors",
      "login": "octocat",
      "first": "the connection",
      "asked": [
        "15:03:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:01 answered GET /api/plugin/github/contributors",
        "15:03:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> takes 1 s",
        "15:03:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:03:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:03:03 answered GET /api/plugin/github/contributors"
      ],
      "work": "idle",
      "armed": []
    },
    {
      "story": "a job the connection was lost under is followed to its end",
      "name": "github-contributors",
      "login": "octocat",
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/contributors",
        "15:00:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:02 GET /api/plugin/github/contributors -> takes 1 s",
        "15:00:03 answered GET /api/plugin/github/contributors -> no answer"
      ],
      "gone": {
        "reads": 4,
        "asks": 0,
        "gaps": [
          2,
          4,
          8
        ]
      },
      "back": {
        "reads": 3,
        "asks": 0,
        "gaps": [
          0,
          0
        ]
      },
      "work": "idle",
      "armed": []
    },
    {
      "story": "a contributor's own page resumes following a running job when a reader returns",
      "name": "github-contributors",
      "login": "octocat",
      "whileRunning": "in_flight",
      "markedRefreshing": true,
      "opened": [
        "15:00:00 GET /api/plugin/github/contributors -> takes 1 s",
        "15:00:01 answered GET /api/plugin/github/contributors",
        "15:00:01 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> takes 1 s",
        "15:00:02 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:00:02 GET /api/plugin/github/contributors -> takes 1 s"
      ],
      "left": [
        "15:00:02 given up GET /api/plugin/github/contributors: AbortError"
      ],
      "returned": [
        "15:00:05 GET /api/plugin/github/contributors -> running",
        "15:00:05 GET /api/plugin/github/contributors"
      ],
      "work": "idle",
      "stale": false
    },
    {
      "story": "a contributor's own unanswered first lookup retries through a hold on reconnect and return",
      "name": "github-contributors",
      "login": "octocat",
      "openedReconnect": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> 503"
      ],
      "back": [
        "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:01:00 GET /api/plugin/github/contributors"
      ],
      "openedRemount": [
        "15:00:00 GET /api/plugin/github/contributors",
        "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> 503"
      ],
      "returned": [
        "15:01:00 GET /api/plugin/github/contributors",
        "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:01:00 GET /api/plugin/github/contributors"
      ]
    },
    {
      "story": "an aborted or unanswered Retry on a contributor's own page still waits out a standing backoff",
      "name": "github-contributors",
      "login": "octocat",
      "ended": "aborted",
      "abortedRetry": [
        "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> never answered",
        "15:01:00 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true}: AbortError"
      ],
      "afterReconnect": [],
      "liftedAfterReconnect": [
        "15:03:00 GET /api/plugin/github/contributors",
        "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:03:00 GET /api/plugin/github/contributors"
      ],
      "failedRetry": [
        "15:01:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"retry\":true,\"selected\":true} -> 503"
      ],
      "afterReturn": [
        "15:01:30 GET /api/plugin/github/contributors"
      ],
      "liftedAfterReturn": [
        "15:03:00 GET /api/plugin/github/contributors",
        "15:03:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"selected\":true} -> started",
        "15:03:00 GET /api/plugin/github/contributors"
      ]
    },
    {
      "story": "a retry on reconnect or return shows work in flight and clears a prior failure",
      "name": "repo-metadata",
      "failedWork": "failed",
      "onReconnectWork": "in_flight",
      "onReconnectFreshness": "refreshing",
      "onReturnWork": "in_flight",
      "onReturnFreshness": "refreshing",
      "after409Work": "idle",
      "after409Error": false
    }
  ]
}
? 0
```
