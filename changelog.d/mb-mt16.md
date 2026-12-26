- When the server never answers a request for the repository header, Activity, Releases,
  or Contributors, the page now stops waiting after half a minute and says the refresh
  failed, with Retry. It used to show the refresh as running until the page was reloaded,
  and a **Reset saved data** that met such a request kept every Reset button disabled.
