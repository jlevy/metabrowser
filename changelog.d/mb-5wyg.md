- Fixed pull request merge readiness and `GET /api/plugin/github/pull-statuses`
  reporting `Checks failing` when a superseded cancelled GitHub Actions workflow run
  (including unexpanded `${{ matrix.* }}` placeholder jobs) sits beside a newer passing
  run on the same commit: both `PullStatuses` and `PullStatus` now read GitHub’s
  authoritative bare `statusCheckRollup { state }` alias, reconcile rollup counts
  against it, and drop check runs belonging to superseded cancelled workflow runs in
  `latest_of_each` while preserving genuinely cancelled latest runs and other failing or
  cancelled workflows.
