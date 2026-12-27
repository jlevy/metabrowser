// When a view of the GitHub plugin asks again by itself for what it shows: one rule for the
// pages whose answers name no hold. A view judges it from the last answer it read and from
// its own last ask, never from another request's end, so an ask that failed is made again
// in time and none is made because something settled. Pure, with no DOM, so the sessions
// pin it.

/**
 * What the rule reads of an answer.
 *
 * @typedef {{
 *   fresh_for_s: number,
 *   last_refresh: {outcome: string, reset_at?: string | null, at?: string | null} | null,
 * }} RefreshedEnvelope
 */

// The failures only the reader can mend: no GitHub CLI, one too old, or one signed out.
const READER_MENDS = new Set(["gh_missing", "gh_too_old", "not_logged_in"]);

/** @param {string | null | undefined} stamp */
function parsed(stamp) {
  return typeof stamp === "string" ? Date.parse(stamp) : Number.NaN;
}

/**
 * When GitHub's rate limit stops holding automatic refreshes, in ms, or NaN when none holds
 * them: not before `reset_at`, and not within a freshness window of the attempt the limit
 * refused, which the server's guard and a view's own once-a-window ask both wait out.
 * `last_refresh.at` is when that attempt ended, never before the server counted it from, so
 * the time this names is never earlier than the next check.
 *
 * @param {RefreshedEnvelope | null} envelope
 */
export function rateLimitLifts(envelope) {
  const last = envelope?.last_refresh ?? null;
  if (envelope === null || last === null || last.outcome !== "rate_limited") {
    return Number.NaN;
  }
  const lifts = [parsed(last.reset_at), parsed(last.at) + envelope.fresh_for_s * 1000].filter(
    Number.isFinite,
  );
  return lifts.length === 0 ? Number.NaN : Math.max(...lifts);
}

/**
 * Until when a view may ask nothing by itself, in ms: until a rate limit lifts, or, for a
 * failure only the reader can mend, for good (Infinity) once the view has asked about it.
 * -Infinity when nothing holds it.
 *
 * @param {RefreshedEnvelope} envelope
 * @param {number | null} askedAt When the view last asked by itself, or null if it has not.
 */
export function asksHeldUntil(envelope, askedAt) {
  if (askedAt !== null && READER_MENDS.has(envelope.last_refresh?.outcome ?? "")) {
    return Number.POSITIVE_INFINITY;
  }
  const lifts = rateLimitLifts(envelope);
  return Number.isNaN(lifts) ? Number.NEGATIVE_INFINITY : lifts;
}

/**
 * When a view may ask by itself for something that is not current, in ms: at once for its
 * first ask, and then a freshness window from the later of its last ask and the end of the
 * last attempt that failed, within which the server starts no other. Never while
 * `asksHeldUntil` holds it.
 *
 * @param {RefreshedEnvelope} envelope
 * @param {number | null} askedAt When the view last asked for it by itself, or null.
 */
export function nextAskAt(envelope, askedAt) {
  const held = asksHeldUntil(envelope, askedAt);
  if (askedAt === null) {
    return held;
  }
  const last = envelope.last_refresh;
  const failedAt = last !== null && last.outcome !== "succeeded" ? parsed(last.at) : Number.NaN;
  const since = Number.isNaN(failedAt) ? askedAt : Math.max(askedAt, failedAt);
  return Math.max(held, since + envelope.fresh_for_s * 1000);
}
