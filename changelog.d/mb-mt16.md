- When the server never answers a request for the repository header, Activity, Releases,
  or Contributors, the page now stops waiting after half a minute and takes the refresh
  as failed: a view with nothing else to show says so, with Retry, and **Cloud Status**
  says it for the others.
  It used to show the refresh as running until the page was reloaded, and a **Reset
  saved data** that met such a request kept every Reset button disabled.
