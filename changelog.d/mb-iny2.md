- **Pull Request `Commits` tab and single-commit view:** Added the `Commits` (`M`) tab
  at `/pull/<n>/commits` with day-grouped commit rows, inline message and trailer
  disclosure, head check status, and 7-character copyable commit hashes, plus
  `/pull/<n>/commits/<sha>` single-commit diff views with `Prev` / `Next` navigation
  served from local mirror or checkout overlay stores (`GET pull-commits`,
  `POST pull-commits-refresh`, `GET pull-commit-comparison`).
- **Unified commit vocabulary and user avatar icons:** PR Conversation commit rows now
  link in-app to `/pull/<n>/commits/<sha>` with commit author avatars, and user avatar
  icons (`actorIdentity` with cached GitHub contributor avatars and `circle-user-round`
  fallback) now appear consistently across Commits sidebar rows, commit hover cards,
  commit detail first paint, PR Conversation commits, PR Commits, stack menus, and Pulse
  activity rows, alongside unified inline-code title rendering (`titleNodes`), leading
  7-character commit hashes, and bold `#N` entity numbers.
