- When a refresh of the repository header, Activity, Releases, or a contributor’s GitHub
  profile starts and the page then sees it fail, the page asks again by itself each time
  the wait that failure left ends, until GitHub answers.
  It used to keep the failure until Retry was pressed or the page was reloaded.
  Either is still needed after a failure the page did not see before that wait ended,
  because the reader was on another page meanwhile or the refresh ran on after the page
  stopped following it.
