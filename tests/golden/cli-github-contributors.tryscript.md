---
sandbox: true
path:
  - ../fixtures/github-pull/no-gh
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
patterns:
  TIMESTAMP: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z'
before: >-
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES &&
  mkdir -p plainroot checkout &&
  printf 'plain folder\n' > plainroot/notes.txt &&
  git -C checkout init -q --initial-branch=main . &&
  printf '# Demo\n' > checkout/README.md &&
  git -C checkout add README.md &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2026-09-16T18:00:00Z' GIT_COMMITTER_DATE='2026-09-16T18:00:00Z' git -C checkout commit -q -m 'initial commit' &&
  printf 'notes\n' > checkout/notes.txt &&
  git -C checkout add notes.txt &&
  GIT_AUTHOR_NAME='Bob' GIT_AUTHOR_EMAIL='bob@example.com' GIT_COMMITTER_NAME='Bob' GIT_COMMITTER_EMAIL='bob@example.com' GIT_AUTHOR_DATE='2026-09-16T19:00:00Z' GIT_COMMITTER_DATE='2026-09-16T19:00:00Z' git -C checkout commit -q -m 'second commit' &&
  git -C checkout remote add origin https://github.com/octo/demo.git &&
  printf '{}\n' > empty.json &&
  OID1=$(git -C checkout rev-list --reverse HEAD | sed -n '1p') &&
  OID2=$(git -C checkout rev-list --reverse HEAD | sed -n '2p') &&
  printf '{"sample_oids":["%s","%s"],"logins":["maintainer","deleted-ghost","dependabot[bot]","octo-org"]}\n' "$OID1" "$OID2" > refresh.json &&
  printf '{"sample_oids":["%s","%s"],"logins":["octocat","maintainer","deleted-ghost","dependabot[bot]","octo-org"]}\n' "$OID1" "$OID2" > refresh-fresh.json &&
  printf '{"sample_oids":["cccccccccccccccccccccccccccccccccccccccc"]}\n' > refresh-unpushed.json &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --contributors-fake-gh
---
# Golden tests: GitHub contributor identity unification and profiles

`GET /api/plugin/github/contributors` answers cached commit attributions, GitHub user
profiles, and SQLite pull-request stats from disk alone with no network or `gh` calls.
`POST /api/plugin/github/contributors-refresh` starts a single-flight batched GraphQL
job (`ContributorCommitProfiles` + `ContributorUserProfiles`) and commits rows into
`catalog.sqlite3` (`commit_attributions` and `contributor_profiles`).

`tests/fixtures/github-pull/no-gh` sits first on `PATH`, so every bare `metab` command
below fails immediately if it attempts to invoke `gh`. Only the explicit refresh calls
prepend `$PWD/fake-gh-bin` (installed by
`github_pull_fixture.py --contributors-fake-gh`) to replay synthetic `octo/demo`
responses.

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST

```console
$ metab api /api/plugin/github/contributors -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/contributors
status: 200
{
  "state": "not_github",
  "reason": "not_github",
  "freshness": "absent",
  "source": null,
  "reader": null,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "attributions_by_oid": {},
  "attributions_by_git_id": {},
  "profiles": {},
  "pulls_by_login": {},
  "pulls_limited": false,
  "recent_pulls": [],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```

```console
$ metab api /api/plugin/github/contributors-refresh -C plainroot --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/contributors-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/contributors-refresh returned HTTP 409
? 1
```

## Test: offline GET before any refresh answers `absent` without calling `gh`

```console
$ metab api /api/plugin/github/contributors -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/contributors
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "attributions_by_oid": {},
  "attributions_by_git_id": {},
  "profiles": {},
  "pulls_by_login": {},
  "pulls_limited": false,
  "recent_pulls": [],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```

## Test: POST pulls-refresh and contributors-refresh populate attributions, profiles, and PR stats

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/pulls-refresh -C checkout --cache-dir home --config-dir config --data empty.json >/dev/null
? 0
```

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/contributors-refresh -C checkout --cache-dir home --config-dir config --data refresh.json
api: /api/plugin/github/contributors-refresh
status: 202
{
  "refresh": "started",
  "contributors": {
    "state": "stale",
    "reason": null,
    "freshness": "stale",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "revision": "7b6fe991d33b3172e256715bf9279c9c3d623871b5a9a9ee582310db4a91573c",
    "refreshing": true,
    "hold": null,
    "last_refresh": null,
    "attributions_by_oid": {},
    "attributions_by_git_id": {},
    "profiles": {},
    "pulls_by_login": {
      "octocat": {
        "open": 1,
        "merged": 1,
        "closed": 0,
        "total": 2,
        "reviews": null
      }
    },
    "pulls_limited": false,
    "recent_pulls": [],
    "issues_by_login": {},
    "issues_limited": false,
    "recent_issues": []
  },
  "status_route": "/api/plugin/github/contributors"
}
after: /api/plugin/github/contributors
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "revision": "6e4849a6c1987268fb4ef917f529a9611f4a10174c28cd31b9782865494f5fb7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "attributions_by_oid": {
    "56ebaaca2e3628fae22d6d1f654757243341b3e7": "octocat",
    "84f21876b8ec5638ec2c486c9716b4362b5315a5": null
  },
  "attributions_by_git_id": {
    "git:ff8d9819fc0e": "octocat"
  },
  "profiles": {
    "maintainer": {
      "login": "maintainer",
      "name": "Repo Maintainer",
      "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "avatar_url_large": "https://avatars.githubusercontent.com/u/9919?s=80",
      "is_bot": false,
      "bio": "Maintains octo/demo.",
      "company": "@octo",
      "location": "Seattle",
      "website_url": "https://example.com/maintainer",
      "html_url": "https://github.com/maintainer",
      "followers": 25,
      "public_repos": 11,
      "created_at": "2017-06-15T12:00:00Z",
      "fetched_at": "[TIMESTAMP]",
      "stale": false
    },
    "octocat": {
      "login": "octocat",
      "name": "The Octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
      "avatar_url_large": "https://avatars.githubusercontent.com/u/583231?s=80",
      "is_bot": false,
      "bio": "Demo repository maintainer.",
      "company": "@octo",
      "location": "San Francisco",
      "website_url": "https://example.com/octocat",
      "html_url": "https://github.com/octocat",
      "followers": 42,
      "public_repos": 18,
      "created_at": "2015-01-01T00:00:00Z",
      "fetched_at": "[TIMESTAMP]",
      "stale": false
    }
  },
  "pulls_by_login": {
    "octocat": {
      "open": 1,
      "merged": 1,
      "closed": 0,
      "total": 2,
      "reviews": null
    }
  },
  "pulls_limited": false,
  "recent_pulls": [],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```

## Test: offline GET reads cached attributions, profiles, and pull-request counts from disk

```console
$ metab api /api/plugin/github/contributors -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/contributors
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "revision": "6e4849a6c1987268fb4ef917f529a9611f4a10174c28cd31b9782865494f5fb7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "attributions_by_oid": {
    "56ebaaca2e3628fae22d6d1f654757243341b3e7": "octocat",
    "84f21876b8ec5638ec2c486c9716b4362b5315a5": null
  },
  "attributions_by_git_id": {
    "git:ff8d9819fc0e": "octocat"
  },
  "profiles": {
    "maintainer": {
      "login": "maintainer",
      "name": "Repo Maintainer",
      "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "avatar_url_large": "https://avatars.githubusercontent.com/u/9919?s=80",
      "is_bot": false,
      "bio": "Maintains octo/demo.",
      "company": "@octo",
      "location": "Seattle",
      "website_url": "https://example.com/maintainer",
      "html_url": "https://github.com/maintainer",
      "followers": 25,
      "public_repos": 11,
      "created_at": "2017-06-15T12:00:00Z",
      "fetched_at": "[TIMESTAMP]",
      "stale": false
    },
    "octocat": {
      "login": "octocat",
      "name": "The Octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
      "avatar_url_large": "https://avatars.githubusercontent.com/u/583231?s=80",
      "is_bot": false,
      "bio": "Demo repository maintainer.",
      "company": "@octo",
      "location": "San Francisco",
      "website_url": "https://example.com/octocat",
      "html_url": "https://github.com/octocat",
      "followers": 42,
      "public_repos": 18,
      "created_at": "2015-01-01T00:00:00Z",
      "fetched_at": "[TIMESTAMP]",
      "stale": false
    }
  },
  "pulls_by_login": {
    "octocat": {
      "open": 1,
      "merged": 1,
      "closed": 0,
      "total": 2,
      "reviews": null
    }
  },
  "pulls_limited": false,
  "recent_pulls": [],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```

## Test: offline GET with `login` and `recent_limit` returns targeted profile and recent pull requests

```console
$ metab api '/api/plugin/github/contributors?login=octocat&recent_limit=5' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/contributors?login=octocat&recent_limit=5
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "revision": "8d7be99dc929992d0db6e0c267bb29615e36a8d531af27ef9818859ceee52f40",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "attributions_by_oid": {
    "56ebaaca2e3628fae22d6d1f654757243341b3e7": "octocat"
  },
  "attributions_by_git_id": {
    "git:ff8d9819fc0e": "octocat"
  },
  "profiles": {
    "octocat": {
      "login": "octocat",
      "name": "The Octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
      "avatar_url_large": "https://avatars.githubusercontent.com/u/583231?s=80",
      "is_bot": false,
      "bio": "Demo repository maintainer.",
      "company": "@octo",
      "location": "San Francisco",
      "website_url": "https://example.com/octocat",
      "html_url": "https://github.com/octocat",
      "followers": 42,
      "public_repos": 18,
      "created_at": "2015-01-01T00:00:00Z",
      "fetched_at": "[TIMESTAMP]",
      "stale": false
    }
  },
  "pulls_by_login": {
    "octocat": {
      "open": 1,
      "merged": 1,
      "closed": 0,
      "total": 2,
      "reviews": null
    }
  },
  "pulls_limited": false,
  "recent_pulls": [
    {
      "number": 42,
      "title": "Add contributor profiles",
      "state": "open",
      "href": "/pull/42",
      "created_at": "2026-09-15T10:00:00Z",
      "updated_at": "2026-09-16T18:00:00Z",
      "merged_at": null,
      "readiness": null
    },
    {
      "number": 41,
      "title": "Polish docs guide",
      "state": "merged",
      "href": "/pull/41",
      "created_at": "2026-09-10T09:00:00Z",
      "updated_at": "2026-09-12T14:00:00Z",
      "merged_at": "2026-09-12T14:00:00Z",
      "readiness": null
    }
  ],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```

## Test: POST refresh while targets are cached and fresh returns 200 `not_due` without calling `gh`

```console
$ metab api /api/plugin/github/contributors-refresh -C checkout --cache-dir home --config-dir config --data refresh-fresh.json
api: /api/plugin/github/contributors-refresh
status: 200
{
  "refresh": "not_due",
  "contributors": {
    "state": "current",
    "reason": null,
    "freshness": "current",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "revision": "6e4849a6c1987268fb4ef917f529a9611f4a10174c28cd31b9782865494f5fb7",
    "refreshing": false,
    "hold": null,
    "last_refresh": {
      "outcome": "succeeded",
      "message": null,
      "reset_at": null,
      "at": "[TIMESTAMP]"
    },
    "attributions_by_oid": {
      "56ebaaca2e3628fae22d6d1f654757243341b3e7": "octocat",
      "84f21876b8ec5638ec2c486c9716b4362b5315a5": null
    },
    "attributions_by_git_id": {
      "git:ff8d9819fc0e": "octocat"
    },
    "profiles": {
      "maintainer": {
        "login": "maintainer",
        "name": "Repo Maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "avatar_url_large": "https://avatars.githubusercontent.com/u/9919?s=80",
        "is_bot": false,
        "bio": "Maintains octo/demo.",
        "company": "@octo",
        "location": "Seattle",
        "website_url": "https://example.com/maintainer",
        "html_url": "https://github.com/maintainer",
        "followers": 25,
        "public_repos": 11,
        "created_at": "2017-06-15T12:00:00Z",
        "fetched_at": "[TIMESTAMP]",
        "stale": false
      },
      "octocat": {
        "login": "octocat",
        "name": "The Octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "avatar_url_large": "https://avatars.githubusercontent.com/u/583231?s=80",
        "is_bot": false,
        "bio": "Demo repository maintainer.",
        "company": "@octo",
        "location": "San Francisco",
        "website_url": "https://example.com/octocat",
        "html_url": "https://github.com/octocat",
        "followers": 42,
        "public_repos": 18,
        "created_at": "2015-01-01T00:00:00Z",
        "fetched_at": "[TIMESTAMP]",
        "stale": false
      }
    },
    "pulls_by_login": {
      "octocat": {
        "open": 1,
        "merged": 1,
        "closed": 0,
        "total": 2,
        "reviews": null
      }
    },
    "pulls_limited": false,
    "recent_pulls": [],
    "issues_by_login": {},
    "issues_limited": false,
    "recent_issues": []
  },
  "status_route": "/api/plugin/github/contributors"
}
? 0
```

## Test: a commit GitHub does not have is asked for once, then remembered

GitHub answers `null` for a commit it does not have, as it does for one not pushed yet.
The first ask starts a job that spends one query on it.
The second, inside `ABSENT_COMMIT_FRESH_FOR_S`, answers `not_due` with no `gh` on
`PATH`, and the envelope still has no key for the commit: `null` there means GitHub
knows the commit and links its author to no account.

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/contributors-refresh -C checkout --cache-dir home --config-dir config --data refresh-unpushed.json > unpushed-first.json
? 0
```

```console
$ grep '"refresh"' unpushed-first.json
  "refresh": "started",
? 0
```

```console
$ metab api /api/plugin/github/contributors-refresh -C checkout --cache-dir home --config-dir config --data refresh-unpushed.json > unpushed-again.json
? 0
```

```console
$ sed -n '/"refresh"/p;/"attributions_by_oid"/,/}/p' unpushed-again.json
  "refresh": "not_due",
    "attributions_by_oid": {
      "56ebaaca2e3628fae22d6d1f654757243341b3e7": "octocat",
      "84f21876b8ec5638ec2c486c9716b4362b5315a5": null
    },
? 0
```

## Test: cache-clear removes cached contributor rows and returns GET to `absent`

```console
$ metab api /api/plugin/github/cache-clear -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/cache-clear
status: 200
{
  "cleared": 1,
  "source": "https://github.com/octo/demo"
}
? 0
```

```console
$ metab api /api/plugin/github/contributors -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/contributors
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "attributions_by_oid": {},
  "attributions_by_git_id": {},
  "profiles": {},
  "pulls_by_login": {},
  "pulls_limited": false,
  "recent_pulls": [],
  "issues_by_login": {},
  "issues_limited": false,
  "recent_issues": []
}
? 0
```
