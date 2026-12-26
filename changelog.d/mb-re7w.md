- The Contributors tab no longer calls a contributor “Unlinked” before GitHub has
  answered. A row reads Unlinked only when GitHub has the contributor’s commit and links
  its author to no account, and the contributor’s profile says “unlinked” of their Git
  author identities only then.
  Until GitHub answers, the row says nothing, and one small mark at the end of the
  heading’s line shows while GitHub is being asked.

- While the Contributors tab waits on GitHub with no account to show, it says why and
  offers Retry, as Pulse and Activity do: after a failed request, and while background
  GitHub updates are paused.
