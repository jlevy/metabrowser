- Repository link opening (`POST /api/source/link`) now distinguishes offline refresh
  failures (`selection_fetch_failed`) from genuinely missing refs or commits, and
  surfaces unexpected link-open failures instead of silently dropping them.
