---
cwd: ../..
sandbox: false
---
# Golden Test: A GitHub Source’s Request Is Never Answered

What the repository header, Activity, Releases, and Contributors do when the server
never answers one of their requests.
Each request of the four sources has a deadline (`githubRequest` in
`static/plugin-sdk-views.js`, over `withRequestDeadline` in `static/request-error.js`),
and the session arms it on its recorded clock, for the length the source asks, against
the recorded server `cli-ui-github-refresh-hold-lift.tryscript.md` uses.
`deadlines_ms` is every length a request was given: one.

A request the server takes and never answers, or answers with a body that never arrives,
stands until its deadline and is given up then: a second before, the surface still
waits, and at the deadline it says a failure.
That holds for a first read, the source’s own ask, a read while a job runs, a reader’s
Retry, and the releases’ next page.
Nothing follows by itself, as nothing follows a connection that was refused; a reader’s
press is sent and answered.

```console
$ node tests/dom/github-source-deadline-session.js
{
  "deadlines_ms": [
    30000
  ],
  "stories": [
    {
      "story": "a first read ends at its deadline",
      "name": "repo-metadata",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/repo-metadata: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "repo-metadata",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/repo-metadata-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "repo-metadata",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata -> its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/repo-metadata: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "repo-metadata",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started, and its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/repo-metadata-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a read while a job runs ends at its deadline",
      "name": "repo-metadata",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/repo-metadata -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/repo-metadata: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> joined",
          "16:00:30 GET /api/plugin/github/repo-metadata -> running",
          "16:00:30 GET /api/plugin/github/repo-metadata -> running",
          "16:00:30 GET /api/plugin/github/repo-metadata -> running",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a reader's Retry ends at its deadline",
      "name": "repo-metadata",
      "lost": "never answered",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata",
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-activity",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/activity: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-activity",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/activity-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-activity",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity -> its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/activity: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-activity",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started, and its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/activity-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a read while a job runs ends at its deadline",
      "name": "github-activity",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/activity -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/activity: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> joined",
          "16:00:30 GET /api/plugin/github/activity -> running",
          "16:00:30 GET /api/plugin/github/activity -> running",
          "16:00:30 GET /api/plugin/github/activity -> running",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a reader's Retry ends at its deadline",
      "name": "github-activity",
      "lost": "never answered",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity",
          "15:00:00 POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/activity-refresh {\"retry\":true}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-releases",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/releases: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-releases",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/releases-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-releases",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases -> its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/releases: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-releases",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started, and its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/releases-refresh {}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a read while a job runs ends at its deadline",
      "name": "github-releases",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/releases: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> joined",
          "16:00:30 GET /api/plugin/github/releases -> running",
          "16:00:30 GET /api/plugin/github/releases -> running",
          "16:00:30 GET /api/plugin/github/releases -> running",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a reader's Retry ends at its deadline",
      "name": "github-releases",
      "lost": "never answered",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/releases-refresh {\"retry\":true}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> started",
          "16:00:30 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-contributors",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/contributors: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-contributors",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started",
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a first read ends at its deadline",
      "name": "github-contributors",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors -> its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/contributors: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "an automatic ask ends at its deadline",
      "name": "github-contributors",
      "lost": "body never arrives",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started, and its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "returned": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started",
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a read while a job runs ends at its deadline",
      "name": "github-contributors",
      "lost": "never answered",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/contributors: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> joined",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors",
          "16:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors -> running",
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a reader's Retry ends at its deadline",
      "name": "github-contributors",
      "lost": "never answered",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors",
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:00:00 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]}: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError"
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octocat\"]} -> started",
          "16:00:30 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "the releases' next page ends at its deadline",
      "name": "github-releases",
      "lost": "never answered",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases?after=release-2 -> never answered"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/releases?after=release-2: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError",
        "rows": [
          "release-2"
        ]
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 GET /api/plugin/github/releases?after=release-2"
        ],
        "work": "idle",
        "rows": [
          "release-2",
          "release-1"
        ]
      }
    },
    {
      "story": "the releases' next page ends at its deadline",
      "name": "github-releases",
      "lost": "body never arrives",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases",
          "15:00:00 POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      },
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases?after=release-2 -> its body never arrives"
        ],
        "work": "in_flight"
      },
      "before": {
        "asked": [],
        "work": "in_flight",
        "pressEnded": "not yet"
      },
      "at": {
        "asked": [
          "15:00:30 given up GET /api/plugin/github/releases?after=release-2: TimeoutError"
        ],
        "work": "failed",
        "error": "TimeoutError",
        "pressEnded": "failed: TimeoutError",
        "rows": [
          "release-2"
        ]
      },
      "later": {
        "asked": [],
        "work": "failed",
        "error": "TimeoutError"
      },
      "retried": {
        "asked": [
          "16:00:30 GET /api/plugin/github/releases?after=release-2"
        ],
        "work": "idle",
        "rows": [
          "release-2",
          "release-1"
        ]
      }
    }
  ]
}
? 0
```

## What a Deadline Leaves Alone

An answer that comes a second inside its deadline is taken, and the deadlines passing
afterwards change nothing.
A surface that goes ends its request at once, as it did before requests had a deadline.
A server that answers nothing from before a hold lifts is read at the store’s widening
interval, each read waited out to its deadline, and asked nothing; once it answers, the
next read is followed by the one ask the lifted hold was owed.
With two surfaces on one projection and a Retry pressed as each failure is shown, the
first read and the presses are all the page sends.

```console
$ node tests/dom/github-source-deadline-session.js bounds
{
  "deadlines_ms": [
    30000
  ],
  "stories": [
    {
      "story": "an answer inside its deadline is taken",
      "name": "repo-metadata",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata -> takes 29 s"
        ],
        "work": "in_flight"
      },
      "answered": {
        "asked": [
          "15:00:29 answered GET /api/plugin/github/repo-metadata",
          "15:00:29 POST /api/plugin/github/repo-metadata-refresh {} -> takes 29 s",
          "15:00:58 answered POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:00:58 GET /api/plugin/github/repo-metadata -> takes 29 s",
          "15:01:27 answered GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      },
      "later": {
        "asked": [],
        "work": "idle"
      }
    },
    {
      "story": "a surface that goes ends its request at once",
      "name": "repo-metadata",
      "sent": [
        "15:00:00 GET /api/plugin/github/repo-metadata -> never answered"
      ],
      "left": [
        "15:00:00 given up GET /api/plugin/github/repo-metadata: AbortError"
      ],
      "later": []
    },
    {
      "story": "a server that answers nothing at a lift is read at a widening interval",
      "name": "repo-metadata",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/repo-metadata"
        ],
        "work": "held"
      },
      "silent": {
        "reads": 10,
        "asks": 0,
        "gaps": [
          32,
          34,
          38,
          46,
          62,
          90,
          90,
          90,
          90
        ],
        "givenUp": 9,
        "work": "failed"
      },
      "answersAgain": {
        "asked": [
          "15:20:02 given up GET /api/plugin/github/repo-metadata: TimeoutError",
          "15:21:02 GET /api/plugin/github/repo-metadata",
          "15:21:02 POST /api/plugin/github/repo-metadata-refresh {} -> started",
          "15:21:02 GET /api/plugin/github/repo-metadata"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a Retry pressed as a deadline's failure is shown is the only request that follows",
      "name": "repo-metadata",
      "pressed": 3,
      "sent": [
        "15:00:00 GET /api/plugin/github/repo-metadata -> never answered",
        "15:00:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> never answered",
        "15:01:00 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> never answered",
        "15:01:30 POST /api/plugin/github/repo-metadata-refresh {\"retry\":true} -> never answered"
      ],
      "givenUp": 4,
      "work": "failed",
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "an answer inside its deadline is taken",
      "name": "github-activity",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity -> takes 29 s"
        ],
        "work": "in_flight"
      },
      "answered": {
        "asked": [
          "15:00:29 answered GET /api/plugin/github/activity",
          "15:00:29 POST /api/plugin/github/activity-refresh {} -> takes 29 s",
          "15:00:58 answered POST /api/plugin/github/activity-refresh {} -> started",
          "15:00:58 GET /api/plugin/github/activity -> takes 29 s",
          "15:01:27 answered GET /api/plugin/github/activity"
        ],
        "work": "idle"
      },
      "later": {
        "asked": [],
        "work": "idle"
      }
    },
    {
      "story": "a surface that goes ends its request at once",
      "name": "github-activity",
      "sent": [
        "15:00:00 GET /api/plugin/github/activity -> never answered"
      ],
      "left": [
        "15:00:00 given up GET /api/plugin/github/activity: AbortError"
      ],
      "later": []
    },
    {
      "story": "a server that answers nothing at a lift is read at a widening interval",
      "name": "github-activity",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/activity"
        ],
        "work": "held"
      },
      "silent": {
        "reads": 10,
        "asks": 0,
        "gaps": [
          32,
          34,
          38,
          46,
          62,
          90,
          90,
          90,
          90
        ],
        "givenUp": 9,
        "work": "failed"
      },
      "answersAgain": {
        "asked": [
          "15:20:02 given up GET /api/plugin/github/activity: TimeoutError",
          "15:21:02 GET /api/plugin/github/activity",
          "15:21:02 POST /api/plugin/github/activity-refresh {} -> started",
          "15:21:02 GET /api/plugin/github/activity"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a Retry pressed as a deadline's failure is shown is the only request that follows",
      "name": "github-activity",
      "pressed": 3,
      "sent": [
        "15:00:00 GET /api/plugin/github/activity -> never answered",
        "15:00:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> never answered",
        "15:01:00 POST /api/plugin/github/activity-refresh {\"retry\":true} -> never answered",
        "15:01:30 POST /api/plugin/github/activity-refresh {\"retry\":true} -> never answered"
      ],
      "givenUp": 4,
      "work": "failed",
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "an answer inside its deadline is taken",
      "name": "github-releases",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases -> takes 29 s"
        ],
        "work": "in_flight"
      },
      "answered": {
        "asked": [
          "15:00:29 answered GET /api/plugin/github/releases",
          "15:00:29 POST /api/plugin/github/releases-refresh {} -> takes 29 s",
          "15:00:58 answered POST /api/plugin/github/releases-refresh {} -> started",
          "15:00:58 GET /api/plugin/github/releases -> takes 29 s",
          "15:01:27 answered GET /api/plugin/github/releases"
        ],
        "work": "idle"
      },
      "later": {
        "asked": [],
        "work": "idle"
      }
    },
    {
      "story": "a surface that goes ends its request at once",
      "name": "github-releases",
      "sent": [
        "15:00:00 GET /api/plugin/github/releases -> never answered"
      ],
      "left": [
        "15:00:00 given up GET /api/plugin/github/releases: AbortError"
      ],
      "later": []
    },
    {
      "story": "a server that answers nothing at a lift is read at a widening interval",
      "name": "github-releases",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/releases"
        ],
        "work": "held"
      },
      "silent": {
        "reads": 10,
        "asks": 0,
        "gaps": [
          32,
          34,
          38,
          46,
          62,
          90,
          90,
          90,
          90
        ],
        "givenUp": 9,
        "work": "failed"
      },
      "answersAgain": {
        "asked": [
          "15:20:02 given up GET /api/plugin/github/releases: TimeoutError",
          "15:21:02 GET /api/plugin/github/releases",
          "15:21:02 POST /api/plugin/github/releases-refresh {} -> started",
          "15:21:02 GET /api/plugin/github/releases"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a Retry pressed as a deadline's failure is shown is the only request that follows",
      "name": "github-releases",
      "pressed": 3,
      "sent": [
        "15:00:00 GET /api/plugin/github/releases -> never answered",
        "15:00:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> never answered",
        "15:01:00 POST /api/plugin/github/releases-refresh {\"retry\":true} -> never answered",
        "15:01:30 POST /api/plugin/github/releases-refresh {\"retry\":true} -> never answered"
      ],
      "givenUp": 4,
      "work": "failed",
      "shown": [
        "failed",
        "in_flight"
      ]
    },
    {
      "story": "an answer inside its deadline is taken",
      "name": "github-contributors",
      "sent": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors -> takes 29 s"
        ],
        "work": "in_flight"
      },
      "answered": {
        "asked": [
          "15:00:29 answered GET /api/plugin/github/contributors",
          "15:00:29 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> takes 29 s",
          "15:00:58 answered POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:00:58 GET /api/plugin/github/contributors -> takes 29 s",
          "15:01:27 answered GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      },
      "later": {
        "asked": [],
        "work": "idle"
      }
    },
    {
      "story": "a surface that goes ends its request at once",
      "name": "github-contributors",
      "sent": [
        "15:00:00 GET /api/plugin/github/contributors -> never answered"
      ],
      "left": [
        "15:00:00 given up GET /api/plugin/github/contributors: AbortError"
      ],
      "later": []
    },
    {
      "story": "a server that answers nothing at a lift is read at a widening interval",
      "name": "github-contributors",
      "opened": {
        "asked": [
          "15:00:00 GET /api/plugin/github/contributors"
        ],
        "work": "held"
      },
      "silent": {
        "reads": 10,
        "asks": 0,
        "gaps": [
          32,
          34,
          38,
          46,
          62,
          90,
          90,
          90,
          90
        ],
        "givenUp": 9,
        "work": "failed"
      },
      "answersAgain": {
        "asked": [
          "15:20:02 given up GET /api/plugin/github/contributors: TimeoutError",
          "15:21:02 GET /api/plugin/github/contributors",
          "15:21:02 POST /api/plugin/github/contributors-refresh {\"logins\":[\"octocat\"],\"speculative\":true} -> started",
          "15:21:02 GET /api/plugin/github/contributors"
        ],
        "work": "idle"
      }
    },
    {
      "story": "a Retry pressed as a deadline's failure is shown is the only request that follows",
      "name": "github-contributors",
      "pressed": 3,
      "sent": [
        "15:00:00 GET /api/plugin/github/contributors -> never answered",
        "15:00:30 GET /api/plugin/github/contributors -> never answered",
        "15:01:00 GET /api/plugin/github/contributors -> never answered",
        "15:01:30 GET /api/plugin/github/contributors -> never answered"
      ],
      "givenUp": 4,
      "work": "failed",
      "shown": [
        "failed",
        "in_flight"
      ]
    }
  ]
}
? 0
```
