- The Pulls tab draws a merged or closed pull request’s change line from the local
  checkout, as it does an open one’s, instead of waiting for GitHub to list its files.

- The Pulls tab asks for its first rows’ changed files while it is read ahead in the
  background, so opening it finds their change lines already drawn.

- A Pulls row no longer breathes while the background prefetch reads its pull request
  ahead of you; titles breathe only for the rows in view that are being refreshed.

- The rows a Pulls tab opens on, or that opening a pull request by number scrolls to,
  have their change lines asked for at once rather than after a half-second pause, and a
  Pulls tab read ahead in the background groups its rows by stack before it asks.
