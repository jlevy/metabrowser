---
cwd: ../..
sandbox: false
---
# Golden Test: Reset Saved Data Across Every Surface

“Reset saved data” is the page’s one reset of saved GitHub data
(`metabrowser.savedGitHubData`, from `createSavedDataReset` in
`static/plugin-sdk-views.js`). The session runs the production object store and its
GitHub projections, the folder views’ notice painter and models, and the Pulls list,
pull request page, and stack page controllers against one recorded server, and prints
every request the server is asked.

Each story starts from saved data a newer Metabrowser wrote.
A press on any surface sends one clear, however many surfaces press at once.
Once it clears, every surface asks again: each projection a surface holds with an
explicit retry, past the refresh it had on its way (`aborted POST …`); a projection no
surface holds is dropped, so it is read afresh with its automatic refresh; the Pulls
lists with their Retry; the pull request page with its own retry; the stack page with a
new read. A surface that starts while the clear is on its way is asked again with the
rest. A clear the server refuses, or one that never reaches it, asks nothing more: each
surface pressed says the reset’s fixed sentence, never the server’s words, with its
button back, and a surface not pressed keeps its own notice.
A clear that is never answered ends the same way at its deadline, and the next press
sends another.
The reset waits for the projections it restarted, so when the server never
answers one of them, it answers at that request’s deadline: the data was cleared, the
surface says a failure with its button back, and the next press is sent and answered.

```console
$ node tests/dom/github-saved-data-reset-session.js
{
  "steps": [
    {
      "step": "one press clears once for every surface, which asks again past answers from before",
      "before": {
        "overview": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "pulse": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "activity": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "contributors": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "pullsTab": {
          "text": "Saved GitHub data was written by a newer version of Metabrowser.",
          "action": "Reset saved data"
        },
        "pullsPage": {
          "text": "Saved GitHub data was written by a newer version of Metabrowser.",
          "action": "Reset saved data"
        },
        "pull": {
          "failure": "Saved GitHub data was written by a newer version of Metabrowser.",
          "message": null,
          "action": "reset_data"
        },
        "stack": {
          "state": "current",
          "error": null
        }
      },
      "during": {
        "overview": null,
        "pulse": null,
        "activity": null,
        "contributors": null,
        "pullsTab": {
          "text": "Fetching pull requests…",
          "action": null
        },
        "pullsPage": {
          "text": "Fetching pull requests…",
          "action": null
        },
        "pull": {
          "failure": null,
          "message": null,
          "action": null
        },
        "stack": {
          "state": "current",
          "error": null
        }
      },
      "requests": [
        "POST /api/plugin/github/activity-refresh {\"retry\":true}",
        "POST /api/plugin/github/cache-clear {}",
        "POST /api/plugin/github/pulls-refresh {\"state\":\"all\",\"target\":500,\"retry\":true}",
        "POST /api/plugin/github/pulls-refresh {\"state\":\"all\",\"target\":500,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":7,\"retry\":true,\"wait_core\":true}",
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "aborted POST /api/plugin/github/activity-refresh {\"retry\":true}",
        "POST /api/plugin/github/activity-refresh {\"retry\":true}",
        "POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octo\"]}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"held\":\"e1fbc8735e19907cdb74ecfd6ec86b9532a7ecbd625160daaa06f77d18779e43\"}",
        "GET /api/plugin/github/releases",
        "POST /api/plugin/github/releases-refresh {}"
      ],
      "after": {
        "overview": null,
        "pulse": null,
        "activity": null,
        "contributors": null,
        "pullsTab": {
          "text": "Fetching pull requests…",
          "action": null
        },
        "pullsPage": {
          "text": "Fetching pull requests…",
          "action": null
        },
        "pull": {
          "failure": null,
          "message": null,
          "action": null
        },
        "stack": {
          "state": "current",
          "error": null
        }
      },
      "releasesAfter": "current"
    },
    {
      "step": "surfaces started while the clear or its refresh is on its way are asked again",
      "duringClear": {
        "overview": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data (held)"
        },
        "contributors": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        }
      },
      "duringRefetch": {
        "overview": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data (held)"
        },
        "secondOverview": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data (held)"
        }
      },
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "GET /api/plugin/github/contributors",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "POST /api/plugin/github/contributors-refresh {\"retry\":true,\"logins\":[\"octo\"]}"
      ],
      "after": {
        "overview": null,
        "secondOverview": null,
        "contributors": null
      }
    },
    {
      "step": "a clear the server refuses asks nothing more and says the fixed sentence",
      "requests": [
        "POST /api/plugin/github/cache-clear {}"
      ],
      "after": {
        "pulse": {
          "message": "Could not reset saved GitHub data.",
          "button": "Reset saved data"
        },
        "contributors": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "pullsTab": {
          "text": "Could not reset saved GitHub data.",
          "action": "Reset saved data"
        },
        "pull": {
          "failure": "Saved GitHub data was written by a newer version of Metabrowser.",
          "message": "Could not reset saved GitHub data.",
          "action": "reset_data"
        }
      }
    },
    {
      "step": "a clear that never reaches the server asks nothing more",
      "requests": [
        "POST /api/plugin/github/cache-clear {}"
      ],
      "after": {
        "pulse": {
          "message": "Could not reset saved GitHub data.",
          "button": "Reset saved data"
        },
        "contributors": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        },
        "pullsTab": {
          "text": "Saved GitHub data was written by a newer version of Metabrowser.",
          "action": "Reset saved data"
        },
        "pull": {
          "failure": "Saved GitHub data was written by a newer version of Metabrowser.",
          "message": "Could not reset saved GitHub data.",
          "action": "reset_data"
        }
      }
    },
    {
      "step": "a clear never answered ends at its deadline, and the next press clears",
      "waiting": {
        "message": "Saved GitHub data was written by a newer version of Metabrowser.",
        "button": "Reset saved data (held)"
      },
      "after": {
        "message": "Could not reset saved GitHub data.",
        "button": "Reset saved data"
      },
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "aborted POST /api/plugin/github/cache-clear {}"
      ],
      "again": {
        "requests": [
          "POST /api/plugin/github/cache-clear {}",
          "POST /api/plugin/github/activity-refresh {\"retry\":true}"
        ],
        "look": null
      }
    },
    {
      "step": "surfaces that went hear no later clear",
      "cleared": true,
      "requests": [
        "POST /api/plugin/github/cache-clear {}"
      ]
    },
    {
      "step": "an automatic refresh on its way when the clear lands is aborted with its in-flight count",
      "asked": [
        "GET /api/plugin/github/repo-metadata",
        "GET /api/plugin/github/activity?window=30d",
        "POST /api/plugin/github/repo-metadata-refresh {}",
        "POST /api/plugin/github/activity-refresh {}"
      ],
      "tracked": {
        "overview": {
          "freshness": "refreshing",
          "work": "in_flight"
        },
        "activity": {
          "freshness": "refreshing",
          "work": "in_flight"
        }
      },
      "during": {
        "overview": {
          "freshness": "refreshing",
          "work": "in_flight"
        },
        "activity": {
          "freshness": "refreshing",
          "work": "in_flight"
        }
      },
      "cleared": true,
      "seen": {
        "overview": [
          {
            "freshness": "refreshing",
            "work": "in_flight"
          },
          {
            "freshness": "current",
            "work": "idle"
          }
        ],
        "activity": [
          {
            "freshness": "refreshing",
            "work": "in_flight"
          },
          {
            "freshness": "current",
            "work": "idle"
          }
        ]
      },
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "aborted POST /api/plugin/github/repo-metadata-refresh {}",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "aborted POST /api/plugin/github/activity-refresh {}",
        "POST /api/plugin/github/activity-refresh {\"retry\":true}"
      ],
      "after": {
        "overview": {
          "freshness": "current",
          "work": "idle"
        },
        "activity": {
          "freshness": "current",
          "work": "idle"
        }
      }
    },
    {
      "step": "a clear under a rate_limit hold leaves every surface with data or the hold",
      "cleared": true,
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "POST /api/plugin/github/activity-refresh {\"retry\":true}",
        "GET /api/plugin/github/contributors"
      ],
      "after": {
        "overview": {
          "notice": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          },
          "work": "held",
          "state": "absent"
        },
        "pulse": {
          "notice": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          },
          "work": "held",
          "state": "absent"
        },
        "activity": {
          "notice": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          },
          "work": "held",
          "state": "absent"
        },
        "contributors": {
          "notice": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          },
          "work": "held",
          "state": "absent"
        }
      },
      "holdText": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
      "retried": {
        "overview": {
          "requests": [
            "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}"
          ],
          "after": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          }
        },
        "pulse": {
          "requests": [
            "POST /api/plugin/github/activity-refresh {\"retry\":true}"
          ],
          "after": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          }
        },
        "activity": {
          "requests": [
            "POST /api/plugin/github/activity-refresh {\"retry\":true}"
          ],
          "after": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          }
        },
        "contributors": {
          "requests": [
            "GET /api/plugin/github/contributors"
          ],
          "after": {
            "message": "GitHub rate limit reached. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          }
        }
      }
    },
    {
      "step": "a clear under a budget_floor hold leaves every surface with data or the hold",
      "cleared": true,
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "POST /api/plugin/github/activity-refresh {\"retry\":true}",
        "GET /api/plugin/github/contributors"
      ],
      "after": {
        "overview": {
          "notice": null,
          "work": "idle",
          "state": "current"
        },
        "pulse": {
          "notice": null,
          "work": "idle",
          "state": "current"
        },
        "activity": {
          "notice": null,
          "work": "idle",
          "state": "current"
        },
        "contributors": {
          "notice": {
            "message": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          },
          "work": "held",
          "state": "absent"
        }
      },
      "holdText": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 9/17/26, 1:00 PM.",
      "retried": {
        "contributors": {
          "requests": [
            "GET /api/plugin/github/contributors"
          ],
          "after": {
            "message": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 9/17/26, 1:00 PM.",
            "button": "Retry"
          }
        }
      }
    },
    {
      "step": "a restarted projection never answered ends at its deadline, and the reset answers",
      "waiting": {
        "cleared": "not yet",
        "work": "in_flight",
        "look": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data (held)"
        }
      },
      "after": {
        "cleared": true,
        "work": "failed",
        "look": {
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "button": "Reset saved data"
        }
      },
      "requests": [
        "POST /api/plugin/github/cache-clear {}",
        "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}",
        "aborted POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}"
      ],
      "again": {
        "requests": [
          "POST /api/plugin/github/cache-clear {}",
          "POST /api/plugin/github/repo-metadata-refresh {\"retry\":true}"
        ],
        "work": "idle",
        "look": null
      }
    }
  ]
}
? 0
```
