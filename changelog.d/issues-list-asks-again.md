- When a refresh of the Issues list fails, `/issues` and the Issues tab try again by
  themselves, once a minute until the list is current.
  A rate limit is waited out, and a failure that trying again would not mend, such as
  being signed out of GitHub CLI, waits for the reader’s Refresh.
