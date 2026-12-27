// Browserless session: what each GitHub projection asks while the server holds its
// automatic ask, and when it asks again. The production object store and GitHub sources
// (`static/plugin-sdk-views.js`) run against one recorded server on one recorded clock
// (github-refresh-recorded-server.js): the store's revalidation timers, the sources'
// `now`, and the page's visibility are this session's, so a hold lifts when the session
// moves the clock to its `retry_at`. A hold is the budget's or a rate limit's, or the
// backoff a job that started and then failed left.
//
// Every story prints the requests the server is asked, each at the recorded time it was
// asked, what `mb.refreshWork` says, and the revalidations the store has armed.
// `tests/test_github_refresh_hold_lift_session.py` holds the record to its invariants.
// `cli-ui-github-refresh-hold-lift.tryscript.md` pins the first two parts,
// `cli-ui-github-refresh-failed-requests.tryscript.md` the third and the fifth, and
// `cli-ui-github-refresh-reconnects.tryscript.md` the fourth: no part outgrows one console
// block, and no transcript the length a reviewer can read.
//
//   node tests/dom/github-refresh-hold-lift-session.js                  the server holds the ask
//   node tests/dom/github-refresh-hold-lift-session.js failed-jobs      a job starts and then fails
//   node tests/dom/github-refresh-hold-lift-session.js failed-requests  a request gets no answer
//   node tests/dom/github-refresh-hold-lift-session.js reconnects       the connection goes and comes back
//   node tests/dom/github-refresh-hold-lift-session.js refusals         the server refuses the ask

const {
  BACKOFF_MS,
  LIFT,
  NAMES,
  T0,
  createWorld,
  iso,
  settle,
  tally,
  twoSurfaces,
} = require("./github-refresh-recorded-server.js");

const PART = process.argv[2] ?? "holds";

/** Every projection the GitHub sources serve, a contributor's own page among them. */
const REFS = [
  ...NAMES.map((name) => ({ name })),
  { name: "github-contributors", params: { login: "octocat" } },
];

/** What a projection asks while the server holds its automatic ask, and when it lifts. */
async function holds() {
  const stories = [];

  // 1. Overview's warm-up spends its own share; the page that opens next still asks.
  for (const name of ["github-activity", "github-releases"]) {
    const world = createWorld();
    world.server.speculativeSpent = true;
    const warmUp = world.store.projection({ name }, { speculative: true });
    await settle();
    const warmed = world.look(warmUp);
    const opened = world.store.projection({ name });
    await settle();
    stories.push({
      story: "a warm-up refused by its own share leaves the page's ask free",
      name,
      warmed,
      opened: world.look(opened),
    });
    warmUp.release();
    opened.release();
  }

  // 1b. The releases the repository's metadata holds are its first ones only. Topping the
  // list up is a warm-up's ask whoever wants it, so the page a reader returns to does not
  // send it again.
  {
    const world = createWorld();
    world.server.releasesPartial = true;
    world.server.speculativeSpent = true;
    const page = world.store.projection({ name: "github-releases" });
    await settle();
    const opened = world.look(page);
    page.release();
    const back = world.store.projection({ name: "github-releases" });
    await settle();
    stories.push({
      story: "a partial list is topped up as a warm-up, once",
      name: "github-releases",
      opened,
      returned: world.look(back),
    });
    back.release();
  }

  // 2. Each projection held at once asks again when its hold's time comes, not before.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name });
    await settle();
    const held = world.look(handle);
    await world.clock.moveTo(LIFT - 1000);
    const before = world.look(handle);
    await world.clock.moveTo(LIFT);
    stories.push({
      story: "a hold lifts at its time",
      name,
      held,
      before,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 2b. A rate limit begins while the ask is on its way, after a read that named no hold.
  // The ask's answer names it, and so it is asked at when it lifts.
  {
    const world = createWorld();
    world.server.answerAfterMs = 1000;
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    await world.clock.moveTo(T0 + 1000);
    world.server.holdUntil = LIFT;
    world.server.reason = "rate_limit";
    await world.clock.moveTo(T0 + 2000);
    world.server.answerAfterMs = 0;
    const held = world.look(handle);
    await world.clock.moveTo(LIFT);
    stories.push({
      story: "a hold that begins while the ask is on its way is asked at when it lifts",
      name: "repo-metadata",
      held,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 3. A server whose clock is behind still names the hold at its time: the projection is
  // read again after a wait, longer each time, until the server lets the ask through.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.lagMs = 5000;
    const handle = world.store.projection({ name: "github-activity" });
    await settle();
    world.look(handle);
    await world.clock.moveTo(LIFT);
    const atLift = world.look(handle);
    await world.clock.moveTo(LIFT + 60_000);
    stories.push({
      story: "a server whose clock is behind is read again until it lets the ask through",
      name: "github-activity",
      atLift,
      minuteLater: world.look(handle),
    });
    handle.release();
  }

  // 3b. A read at the lift that fails is tried again after the same wait.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    world.look(handle);
    world.server.failedReads = 1;
    await world.clock.moveTo(LIFT);
    const atLift = world.look(handle);
    await world.clock.moveTo(LIFT + 60_000);
    stories.push({
      story: "a read at the lift that fails is tried again",
      name: "repo-metadata",
      atLift,
      minuteLater: world.look(handle),
    });
    handle.release();
  }

  // 3c. A server that always names a time a moment ahead is read at a widening interval.
  {
    const world = createWorld();
    world.server.holdAheadMs = 1;
    const handle = world.store.projection({ name: "github-activity" });
    const seen = world.watch(handle);
    await settle();
    await world.clock.moveTo(T0 + 10 * 60_000);
    const asked = world.log.splice(0);
    stories.push({
      story: "a server naming a time a moment ahead is read at a widening interval",
      name: "github-activity",
      readsAt: asked.filter((line) => line.includes(" GET ")).map((line) => line.split(" ")[0]),
      posts: asked.filter((line) => line.includes(" POST ")).length,
      seen: [...new Set(seen)],
      armed: world.clock.armed().length,
    });
    handle.release();
  }

  // 4. The hourly ceiling names no time: read again only when a surface takes it.
  {
    const world = createWorld();
    world.server.holdUntil = Number.POSITIVE_INFINITY;
    const first = world.store.projection({ name: "repo-metadata" });
    await settle();
    const held = world.look(first);
    await world.clock.moveTo(T0 + 2 * 3_600_000);
    const hoursLater = world.look(first);
    const second = world.store.projection({ name: "repo-metadata" });
    await settle();
    const secondTaken = world.look(second);
    first.release();
    second.release();
    world.server.holdUntil = null;
    const third = world.store.projection({ name: "repo-metadata" });
    await settle();
    stories.push({
      story: "a hold naming no time is read again when a surface takes it",
      name: "repo-metadata",
      held,
      hoursLater,
      secondTaken,
      takenAfterLift: world.look(third),
    });
    third.release();
  }

  // 5. The timer exists while a surface holds the projection, and per run. A rate limit
  // holds the restart's retry too, so its answer arms the timer again.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.reason = "rate_limit";
    const handle = world.store.projection({ name: "github-releases" });
    await settle();
    const held = world.look(handle);
    handle.release();
    const released = world.look(handle);
    await world.clock.moveTo(LIFT - 60_000);
    const retaken = world.store.projection({ name: "github-releases" });
    await settle();
    const taken = world.look(retaken);
    const restarted = world.store.restartProjections(["github-releases"]);
    const duringRestart = world.clock.armed();
    await restarted;
    await settle();
    const afterRestart = world.look(retaken);
    world.store.invalidateScope("repository");
    const invalidated = world.look(retaken);
    retaken.release();
    stories.push({
      story: "a revalidation belongs to a held surface and its run",
      name: "github-releases",
      held,
      released,
      taken,
      duringRestart,
      afterRestart,
      invalidated,
    });
  }

  // 6. A hold that lifts while the page is hidden is read once the page is shown.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name: "github-contributors" });
    await settle();
    world.look(handle);
    world.hide();
    await world.clock.moveTo(LIFT);
    const hidden = { ...world.look(handle), waiting: world.waiting() };
    await world.show();
    const shown = world.look(handle);

    const other = createWorld();
    other.server.holdUntil = LIFT;
    const left = other.store.projection({ name: "github-contributors" });
    await settle();
    other.look(left);
    other.hide();
    await other.clock.moveTo(LIFT);
    left.release();
    const leftWaiting = other.waiting();
    await other.show();
    stories.push({
      story: "a hold that lifts on a hidden page is read when the page is shown",
      name: "github-contributors",
      hidden,
      shown,
      releasedWhileHidden: { waiting: leftWaiting, asked: other.look(left).asked },
    });
  }

  // 7. A contributor's own page asks for that contributor whatever the hold: the server
  // judges a reader's own ask, and holds it only for a rate limit.
  for (const reason of ["budget_floor", "rate_limit"]) {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.reason = reason;
    const handle = world.store.projection({
      name: "github-contributors",
      params: { login: "octocat" },
    });
    await settle();
    stories.push({
      story: "a contributor's own lookup is the server's to hold",
      name: "github-contributors",
      reason,
      taken: world.look(handle),
    });
    handle.release();
  }

  // 8. A lift asks as eagerly as the surfaces that hold the projection when it lifts:
  // speculatively only when every one took it so, as Overview's warm-up does, however
  // eager one that has left was.
  for (const name of ["github-activity", "github-releases"]) {
    for (const holders of [
      ["speculative"],
      ["speculative", "eager"],
      ["speculative", "eager, released"],
    ]) {
      const world = createWorld();
      world.server.holdUntil = LIFT;
      const handles = holders.map((holder) =>
        world.store.projection({ name }, holder === "speculative" ? { speculative: true } : {}),
      );
      await settle();
      holders.forEach((holder, index) => {
        if (holder.endsWith("released")) {
          handles[index].release();
        }
      });
      world.look(handles[0]);
      await world.clock.moveTo(LIFT);
      stories.push({
        story: "a lift asks as eagerly as its holders",
        name,
        holders,
        lifted: world.look(handles[0]),
      });
      for (const handle of handles) {
        handle.release();
      }
    }
  }

  // 9. A hold weeks ahead waits within what the platform's timer can count, and then waits
  // again: it is not read in a loop.
  {
    const world = createWorld();
    world.server.holdUntil = T0 + 60 * 24 * 3_600_000;
    world.server.reason = "rate_limit";
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    const held = world.look(handle);
    await world.clock.moveTo(T0 + 24 * 3_600_000);
    const dayLater = world.look(handle);
    const bound = Date.parse(dayLater.armed[0] ?? "");
    await world.clock.moveTo(bound);
    stories.push({
      story: "a hold weeks ahead waits within the platform's timer",
      name: "repo-metadata",
      held,
      dayLater,
      atBound: world.look(handle),
    });
    handle.release();
  }

  // 9b. The page shows another repository while a surface holds the projection: what was
  // asked for the first says nothing of the other, whose own data is asked for as the next
  // surface takes it, though neither names a hold.
  for (const ref of REFS) {
    const world = createWorld();
    const first = world.store.projection(ref);
    await settle();
    const opened = world.look(first).asked;
    world.openRepository("github.com/octo/other");
    const next = world.store.projection(ref);
    await settle();
    stories.push({
      story: "another repository's projections are asked for afresh",
      name: ref.name,
      login: ref.params?.login ?? null,
      opened,
      other: world.look(next).asked,
    });
    first.release();
    next.release();
  }

  return stories;
}

/** What a projection asks after a job that started and then failed. */
async function failedJobs() {
  const stories = [];

  // 10. A job that starts and then fails leaves a backoff. Nothing is asked while it
  // stands, one ask follows each lift, and a job that ends well is the last of them.
  for (const ref of REFS) {
    const world = createWorld();
    world.server.jobsFail = true;
    world.server.runningReads = 1;
    const handle = world.store.projection(ref);
    await settle();
    const failed = world.look(handle);
    await world.clock.moveTo(T0 + BACKOFF_MS - 1000);
    const before = world.look(handle);
    await world.clock.moveTo(T0 + BACKOFF_MS);
    const failedAgain = world.look(handle);
    world.server.jobsFail = false;
    await world.clock.moveTo(T0 + 2 * BACKOFF_MS);
    const healed = world.look(handle);
    await world.clock.moveTo(T0 + 2 * BACKOFF_MS + 3_600_000);
    stories.push({
      story: "a job that fails is asked for again each time its backoff lifts",
      name: ref.name,
      login: ref.params?.login ?? null,
      failed,
      before,
      failedAgain,
      healed,
      hourLater: world.look(handle),
    });
    handle.release();
  }

  // 10b. GitHub refuses the job for three seconds (`Retry-After`), which leaves a rate
  // limit and, behind it, the backoff. The projection reads when the limit lifts and waits
  // for the backoff. So does a contributor's own page, whose every ask says a reader
  // selected the contributor and would pass the backoff if it were sent.
  for (const ref of REFS) {
    const world = createWorld();
    world.server.jobsFail = true;
    world.server.retryAfterMs = 3000;
    const handle = world.store.projection(ref);
    await settle();
    await world.clock.moveTo(T0 + BACKOFF_MS - 1000);
    const refused = world.look(handle);
    world.server.jobsFail = false;
    await world.clock.moveTo(T0 + BACKOFF_MS);
    stories.push({
      story: "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
      name: ref.name,
      login: ref.params?.login ?? null,
      refused,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 11. A reader's Retry is sent whatever hold stands. The job it starts fails too, and
  // the backoff that job left is the one whose lift is asked at.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.jobsFail = true;
    const handle = world.store.projection({ name });
    await settle();
    world.look(handle);
    await world.clock.moveTo(T0 + 30_000);
    await handle.refresh();
    await settle();
    const retried = world.look(handle);
    await world.clock.moveTo(T0 + BACKOFF_MS);
    const atFirstBackoff = world.look(handle);
    world.server.jobsFail = false;
    await world.clock.moveTo(T0 + 30_000 + BACKOFF_MS);
    stories.push({
      story: "a reader's Retry that fails is asked for again when its backoff lifts",
      name,
      retried,
      atFirstBackoff,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 11b. A Retry that gets no answer leaves the backoff standing. It stays asked for the
  // hold it was sent under, that backoff, so the lift is asked at all the same.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.jobsFail = true;
    const handle = world.store.projection({ name });
    await settle();
    world.look(handle);
    await world.clock.moveTo(T0 + 30_000);
    world.server.jobsFail = false;
    world.server.fail = { method: "POST", status: null };
    await handle.refresh().catch(() => {});
    await settle();
    const retried = world.look(handle);
    world.server.fail = null;
    await world.clock.moveTo(T0 + BACKOFF_MS);
    stories.push({
      story: "a reader's Retry that gets no answer leaves the backoff's lift to be asked at",
      name,
      retried,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 12. A warm-up whose job failed is asked for again as a warm-up: a lift makes no ask
  // more eager than the surfaces that hold the projection.
  for (const name of ["github-activity", "github-releases"]) {
    const world = createWorld();
    world.server.jobsFail = true;
    const warmUp = world.store.projection({ name }, { speculative: true });
    await settle();
    const failed = world.look(warmUp);
    await world.clock.moveTo(T0 + BACKOFF_MS);
    stories.push({
      story: "a warm-up whose job failed is asked for again as a warm-up",
      name,
      failed,
      lifted: world.look(warmUp),
    });
    warmUp.release();
  }

  // 13. A server whose clock is behind still names a failed job's backoff at its time. The
  // reads that follow ask nothing, because the hold they name is the one already answered
  // with, until the server names none.
  {
    const world = createWorld();
    world.server.jobsFail = true;
    world.server.lagMs = 5000;
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    const failed = world.look(handle);
    world.server.jobsFail = false;
    const named = Date.parse(failed.armed[0] ?? "");
    await world.clock.moveTo(named);
    const atItsTime = world.look(handle);
    await world.clock.moveTo(named + 60_000);
    stories.push({
      story: "a failed job's backoff on a server whose clock is behind is asked at once it lifts",
      name: "repo-metadata",
      failed,
      atItsTime,
      minuteLater: world.look(handle),
    });
    handle.release();
  }

  // 13b. The page's clock runs ten minutes ahead of the server's, as it can where they are
  // two machines (`metab remote`), so the time each hold gives has passed as the page hears
  // of it. GitHub refuses every job for ten seconds, which leaves a rate limit and then a
  // backoff. The server's clock decides: no job starts before the last one's backoff lifts
  // there, a contributor's own page's among them, whose lookup would pass it. The five are
  // played at once, each in a world of its own, since each takes a second of reads.
  stories.push(
    ...(await Promise.all(
      REFS.map(async (ref) => {
        const world = createWorld();
        world.server.lagMs = 10 * 60_000;
        world.server.jobsFail = true;
        world.server.runningReads = 1;
        world.server.retryAfterMs = 10_000;
        const handle = world.store.projection(ref);
        await settle();
        await world.clock.moveTo(T0 + 20 * 60_000);
        const { asked } = world.look(handle);
        handle.release();
        const answeredAt = (how) =>
          asked.filter((line) => line.endsWith(` -> ${how}`)).map((line) => line.split(" ")[0]);
        return {
          story:
            "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
          name: ref.name,
          login: ref.params?.login ?? null,
          startedAt: answeredAt("started"),
          refusedAt: answeredAt("not_due"),
          reads: tally(asked).reads,
        };
      }),
    )),
  );

  // 13c. Another page's Retry starts a job that fails too, before the backoff the first
  // failure left has lifted: the server names the backoff again, at a later time, with no
  // lift between, as a second failure does. The page's clock runs ten minutes ahead and
  // has passed both times as it reads them. A hold is its reason and its time, so the later
  // backoff is another hold than the answer named, and it is asked at once, as any hold
  // the page's clock has passed is: the server's clock judges it, and holds the ask. The
  // page asks again only when the server names none.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.lagMs = 10 * 60_000;
    world.server.jobsFail = true;
    const handle = world.store.projection({ name });
    await settle();
    const failed = world.look(handle).asked;
    await world.clock.moveTo(T0 + 60_000);
    const untilTheRetry = tally(world.look(handle).asked);
    await world.retryElsewhere(name);
    world.server.jobsFail = false;
    await world.clock.moveTo(T0 + 6 * 60_000);
    stories.push({
      story: "a backoff named again at a later time is another hold",
      name,
      failed,
      untilTheRetry,
      sinceTheRetry: world.look(handle).asked,
    });
    handle.release();
  }

  // 14. A backoff that lifts while no surface holds the projection has no timer. The
  // surface that takes it next reads first, and asks as the page it is.
  {
    const world = createWorld();
    world.server.jobsFail = true;
    const warmUp = world.store.projection({ name: "github-activity" }, { speculative: true });
    await settle();
    world.look(warmUp);
    warmUp.release();
    world.server.jobsFail = false;
    await world.clock.moveTo(T0 + BACKOFF_MS + 60_000);
    const unheld = world.look(warmUp);
    const opened = world.store.projection({ name: "github-activity" });
    await settle();
    stories.push({
      story: "a backoff that lifted with no surface holding it is asked at when one takes it",
      name: "github-activity",
      unheld,
      opened: world.look(opened),
    });
    opened.release();
  }

  return stories;
}

/** A request that gets no answer of its route's: the server has stopped, or answers 500. */
const FAILURES = [
  { how: "no answer", status: null },
  { how: "500", status: 500 },
];

/**
 * What a projection two surfaces hold sends when a request gets no answer. Each surface
 * repaints on every change, as a surface does, and `shown` is every state either was
 * shown. One of the two can also press Retry as it is shown a failure, inside the store's
 * notification of it: the earliest a reader, or a view asking for its rows, can ask.
 */
async function failedRequests() {
  const stories = [];

  const told = (ref, how) => ({ name: ref.name, login: ref.params?.login ?? null, how });
  const asksAmong = (lines) => lines.filter((line) => line.includes(" POST "));

  for (const ref of REFS) {
    for (const { how, status } of FAILURES) {
      // 15. The automatic ask's own request fails. It is not sent again by itself, however
      // long the surfaces hold the projection. A surface that takes it again once they have
      // let it go, as for a reader who leaves the page and comes back, sends it once more.
      {
        const world = createWorld();
        world.server.fail = { method: "POST", status };
        const surfaces = twoSurfaces(world, ref);
        await settle();
        const opened = world.look(surfaces.first);
        await world.clock.moveTo(T0 + 3_600_000);
        const hourLater = world.look(surfaces.first);
        surfaces.release();
        world.server.fail = null;
        const back = twoSurfaces(world, ref);
        await settle();
        const returned = world.look(back.first);
        await back.second.refresh();
        await settle();
        stories.push({
          story: "an ask whose request fails is sent again when a reader comes back",
          ...told(ref, how),
          opened: opened.asked,
          work: opened.work,
          hourLater: hourLater.asked,
          armed: hourLater.armed,
          returned: asksAmong(returned.asked),
          retried: asksAmong(world.look(back.first).asked),
          shown: [...new Set([...surfaces.shown(), ...back.shown()])],
        });
        back.release();
      }

      // 16. The reads that follow a running job fail, or the server stops under the job.
      // The job is read again at a widening interval and nothing is asked, so its end is
      // seen once the server answers again.
      {
        const world = createWorld();
        world.server.runningReads = 3;
        world.server.fail = { method: "GET", status, onceRunning: true };
        const surfaces = twoSurfaces(world, ref);
        await settle();
        const opened = world.look(surfaces.first);
        await world.clock.moveTo(T0 + 120_000);
        const failing = world.look(surfaces.first);
        world.server.fail = null;
        await world.clock.moveTo(T0 + 180_000);
        const answers = world.look(surfaces.first);
        stories.push({
          story: "a job whose reads fail is read at a widening interval to its end",
          ...told(ref, how),
          afterTheFirstRead: opened.asked.slice(1),
          work: opened.work,
          failing: tally(failing.asked),
          answersAgain: answers.work,
          asksSince: tally(answers.asked).asks,
          armed: answers.armed,
        });
        surfaces.release();
      }

      // 17. The first read fails: there is nothing to show and no time to read it again
      // at. Each Retry is one ask, and nothing follows one that fails.
      {
        const world = createWorld();
        world.server.fail = { method: "any", status };
        const surfaces = twoSurfaces(world, ref);
        await settle();
        const opened = world.look(surfaces.first);
        await world.clock.moveTo(T0 + 3_600_000);
        const hourLater = world.look(surfaces.first);
        await surfaces.second.refresh().catch(() => {});
        await settle();
        await world.clock.moveTo(T0 + 2 * 3_600_000);
        stories.push({
          story: "a first read that fails is not read again by itself",
          ...told(ref, how),
          opened: opened.asked,
          work: opened.work,
          hourLater: hourLater.asked,
          armed: hourLater.armed,
          retried: world.look(surfaces.first).asked,
          shown: surfaces.shown(),
        });
        surfaces.release();
      }

      // 18. Every request fails while a failed job's backoff stands. The read at the lift
      // fails, and so does each retry of it: reads at a widening interval, and no ask.
      // Once the server answers again the next read is answered, and the lifted backoff
      // is asked at once.
      {
        const world = createWorld();
        world.server.jobsFail = true;
        const surfaces = twoSurfaces(world, ref);
        await settle();
        world.look(surfaces.first);
        world.server.jobsFail = false;
        world.server.fail = { method: "any", status };
        await world.clock.moveTo(T0 + BACKOFF_MS + 600_000);
        const failing = world.look(surfaces.first);
        world.server.fail = null;
        await world.clock.moveTo(T0 + BACKOFF_MS + 600_000 + 60_000);
        stories.push({
          story: "a server that fails at a lift is read at a widening interval and asked nothing",
          ...told(ref, how),
          failing: tally(failing.asked),
          work: failing.work,
          answersAgain: world.look(surfaces.first).asked,
          shown: surfaces.shown(),
        });
        surfaces.release();
      }
    }

    // 19. A surface that presses Retry as it is shown each failure, three times, while no
    // ask is answered: the page sends its own ask and those three, and no more.
    {
      const world = createWorld();
      world.server.fail = { method: "POST", status: null };
      const surfaces = twoSurfaces(world, ref, 3);
      await settle();
      await world.clock.moveTo(T0 + 3_600_000);
      const sent = world.look(surfaces.first);
      stories.push({
        story: "a Retry pressed as a failure is shown is the only ask that follows it",
        ...told(ref, "no answer"),
        pressed: surfaces.pressed(),
        asks: asksAmong(sent.asked),
        reads: tally(sent.asked).reads,
        work: sent.work,
        armed: sent.armed,
      });
      surfaces.release();
    }
  }

  return stories;
}

/**
 * What each projection asks when the browser loses its connection and has it back. The
 * server is on another machine or on this one: a story says which by failing requests or not.
 */
async function reconnects() {
  const stories = [];

  for (const ref of REFS) {
    const told = { name: ref.name, login: ref.params?.login ?? null };

    // 20. The connection goes with the ask on its way. The ask is given up unjudged, and
    // sent once when the connection comes back. A contributor's own page opens under a hold
    // here: the lookup it lost is still its first, which the hold does not stop.
    {
      const world = createWorld();
      if (told.login !== null) {
        world.server.holdUntil = T0 + 2 * 3_600_000;
      }
      world.server.unanswered = ({ method }) => method === "POST";
      const handle = world.store.projection(ref);
      await settle();
      const sent = world.look(handle).asked;
      world.connection(false);
      await settle();
      const lost = world.look(handle);
      const lostError = handle.error() !== null;
      world.server.unanswered = null;
      await world.clock.moveTo(T0 + 3_600_000);
      const hourLater = world.look(handle).asked;
      world.connection(true);
      await settle();
      const back = world.look(handle);
      stories.push({
        story: "an ask the connection took with it is sent once it is back",
        ...told,
        sent,
        lost: lost.asked,
        lostWork: lost.work,
        lostError,
        hourLater,
        back: back.asked,
        work: back.work,
      });
      handle.release();
    }

    // 21. So with a reader's press on its way, on data that is fresh. The projection tells
    // whoever pressed that it was aborted, says no failure, and sends nothing in its place.
    {
      const world = createWorld();
      const handle = world.store.projection(ref);
      await settle();
      world.look(handle);
      world.server.unanswered = ({ method }) => method === "POST";
      let ended = null;
      void handle.refreshRun().then((run) => {
        ended = run.ended;
      });
      await settle();
      world.connection(false);
      await settle();
      const lost = world.look(handle);
      world.server.unanswered = null;
      world.connection(true);
      await settle();
      stories.push({
        story: "a press the connection took with it is told aborted",
        ...told,
        lost: lost.asked,
        ended,
        work: lost.work,
        back: world.look(handle).asked,
      });
      handle.release();
    }

    // 22. The ask gets no answer. Each time the connection comes back it is sent once.
    {
      const world = createWorld();
      world.server.fail = { method: "POST", status: null };
      const handle = world.store.projection(ref);
      await settle();
      const opened = world.look(handle).asked;
      const returns = [];
      for (const answers of [false, true]) {
        await world.clock.moveTo(world.clock.now() + 60_000);
        world.server.fail = answers ? null : world.server.fail;
        world.connection(false);
        await settle();
        world.connection(true);
        await settle();
        returns.push(world.look(handle).asked);
      }
      stories.push({
        story: "an ask that got no answer is sent once each time the connection is back",
        ...told,
        opened,
        returns,
        work: world.look(handle).work,
      });
      handle.release();
    }

    // 23. A failed job's backoff stands when the connection comes back: it is waited out,
    // on a contributor's own page too, and asked at once it lifts.
    {
      const world = createWorld();
      world.server.jobsFail = true;
      const handle = world.store.projection(ref);
      await settle();
      const failed = world.look(handle);
      world.server.jobsFail = false;
      await world.clock.moveTo(T0 + BACKOFF_MS / 2);
      world.connection(false);
      await settle();
      world.connection(true);
      await settle();
      const back = world.look(handle).asked;
      await world.clock.moveTo(T0 + BACKOFF_MS);
      const lifted = world.look(handle);
      stories.push({
        story: "a backoff that stands when the connection is back is waited out",
        ...told,
        failed: failed.asked,
        said: failed.said,
        back,
        lifted: lifted.asked,
        work: lifted.work,
      });
      handle.release();
    }

    // 24. The connection comes back in the instant a backoff lifts, while no answer has
    // come yet to the read or the ask the first of the two sent. One ask is answered.
    for (const first of ["the lift", "the connection"]) {
      const world = createWorld();
      world.server.jobsFail = true;
      const reconnect = () => world.connection(true);
      if (first === "the connection") {
        world.clock.after(BACKOFF_MS, reconnect);
      }
      const handle = world.store.projection(ref);
      await settle();
      if (first === "the lift") {
        world.clock.after(BACKOFF_MS, reconnect);
      }
      world.look(handle);
      world.server.jobsFail = false;
      await world.clock.moveTo(T0 + BACKOFF_MS - 1000);
      world.connection(false);
      world.server.answerAfterMs = 1000;
      await world.clock.moveTo(T0 + BACKOFF_MS + 60_000);
      const lifted = world.look(handle);
      stories.push({
        story: "a lift and a reconnect that coincide end in one ask answered",
        ...told,
        first,
        asked: lifted.asked,
        work: lifted.work,
        armed: lifted.armed,
      });
      handle.release();
    }

    // 25. The connection to a server on another machine goes as that server starts the job,
    // before any read finds it running, and comes back: the job is followed to its end, and
    // nothing is asked.
    {
      const world = createWorld();
      world.server.runningReads = 2;
      world.server.answerAfterMs = 1000;
      const handle = world.store.projection(ref);
      await settle();
      await world.clock.moveTo(T0 + 1000);
      world.server.fail = { method: "GET", status: null };
      await world.clock.moveTo(T0 + 3000);
      world.server.answerAfterMs = 0;
      const opened = world.look(handle).asked;
      world.connection(false);
      await world.clock.moveTo(T0 + 20_000);
      const gone = tally(world.look(handle).asked);
      world.server.fail = null;
      world.connection(true);
      await world.clock.moveTo(T0 + 60_000);
      const back = world.look(handle);
      stories.push({
        story: "a job the connection was lost under is followed to its end",
        ...told,
        opened,
        gone,
        back: tally(back.asked),
        work: back.work,
        armed: back.armed,
      });
      handle.release();
    }
  }

  // 25b. A contributor's own page marks its snapshot refreshing when a job starts, so
  // leaving before the first poll lands and returning resumes polling cleanly to completion.
  {
    const ref = { name: "github-contributors", params: { login: "octocat" } };
    const world = createWorld();
    world.server.runningReads = 1;
    world.server.answerAfterMs = 1000;
    const handle = world.store.projection(ref);
    await settle();
    await world.clock.moveTo(T0 + 2000);
    const whileRunning = world.work(handle);
    const markedRefreshing = handle.get()?.refreshing === true;
    const opened = world.look(handle).asked;
    handle.release();
    await settle();
    const left = world.look(handle).asked;
    world.server.answerAfterMs = 0;
    await world.clock.moveTo(T0 + 5000);
    const back = world.store.projection(ref);
    await settle();
    await world.clock.moveTo(T0 + 10_000);
    const returned = world.look(back);
    stories.push({
      story: "a contributor's own page resumes following a running job when a reader returns",
      name: ref.name,
      login: ref.params.login,
      whileRunning,
      markedRefreshing,
      opened,
      left,
      returned: returned.asked,
      work: returned.work,
      stale: back.get()?.profiles?.octocat?.stale === true,
    });
    back.release();
  }

  // 25c. A contributor's own first lookup that got a transport error (503) stays unanswered,
  // so reconnect and remount both retry it through a budget_floor hold.
  {
    const ref = { name: "github-contributors", params: { login: "octocat" } };
    const onReconnect = createWorld();
    onReconnect.server.holdUntil = T0 + 2 * 3_600_000;
    onReconnect.server.fail = { method: "POST", status: 503 };
    const h1 = onReconnect.store.projection(ref);
    await settle();
    const openedReconnect = onReconnect.look(h1).asked;
    await onReconnect.clock.moveTo(T0 + 60_000);
    onReconnect.server.fail = null;
    onReconnect.connection(false);
    await settle();
    onReconnect.connection(true);
    await settle();
    const back = onReconnect.look(h1);
    h1.release();

    const onRemount = createWorld();
    onRemount.server.holdUntil = T0 + 2 * 3_600_000;
    onRemount.server.fail = { method: "POST", status: 503 };
    const h2 = onRemount.store.projection(ref);
    await settle();
    const openedRemount = onRemount.look(h2).asked;
    h2.release();
    await onRemount.clock.moveTo(T0 + 60_000);
    onRemount.server.fail = null;
    const h3 = onRemount.store.projection(ref);
    await settle();
    const returned = onRemount.look(h3);
    h3.release();

    stories.push({
      story:
        "a contributor's own unanswered first lookup retries through a hold on reconnect and return",
      name: ref.name,
      login: ref.params.login,
      openedReconnect,
      back: back.asked,
      openedRemount,
      returned: returned.asked,
    });
  }

  // 25d. Once a contributor's own page has been answered and sits under a standing backoff,
  // an aborted or 503 manual Retry never resets it back to "first lookup": reconnect and
  // remount both wait out the backoff and ask once at its lift.
  {
    const ref = { name: "github-contributors", params: { login: "octocat" } };
    const abortedWorld = createWorld();
    abortedWorld.server.jobsFail = true;
    const h1 = abortedWorld.store.projection(ref);
    await settle();
    abortedWorld.look(h1);
    abortedWorld.server.jobsFail = false;
    await abortedWorld.clock.moveTo(T0 + 60_000);
    abortedWorld.server.unanswered = ({ method }) => method === "POST";
    let ended = null;
    void h1.refreshRun().then((run) => {
      ended = run.ended;
    });
    await settle();
    abortedWorld.connection(false);
    await settle();
    abortedWorld.server.unanswered = null;
    const abortedRetry = abortedWorld.look(h1).asked;
    abortedWorld.connection(true);
    await settle();
    const afterReconnect = abortedWorld.look(h1).asked;
    await abortedWorld.clock.moveTo(T0 + BACKOFF_MS);
    const liftedAfterReconnect = abortedWorld.look(h1);
    h1.release();

    const failedRetryWorld = createWorld();
    failedRetryWorld.server.jobsFail = true;
    const h2 = failedRetryWorld.store.projection(ref);
    await settle();
    failedRetryWorld.look(h2);
    failedRetryWorld.server.jobsFail = false;
    await failedRetryWorld.clock.moveTo(T0 + 60_000);
    failedRetryWorld.server.fail = { method: "POST", status: 503 };
    await h2.refresh().catch(() => {});
    await settle();
    const failedRetry = failedRetryWorld.look(h2).asked;
    h2.release();
    failedRetryWorld.server.fail = null;
    await failedRetryWorld.clock.moveTo(T0 + 90_000);
    const h3 = failedRetryWorld.store.projection(ref);
    await settle();
    const afterReturn = failedRetryWorld.look(h3).asked;
    await failedRetryWorld.clock.moveTo(T0 + BACKOFF_MS);
    const liftedAfterReturn = failedRetryWorld.look(h3);
    h3.release();

    stories.push({
      story:
        "an aborted or unanswered Retry on a contributor's own page still waits out a standing backoff",
      name: ref.name,
      login: ref.params.login,
      ended,
      abortedRetry,
      afterReconnect,
      liftedAfterReconnect: liftedAfterReconnect.asked,
      failedRetry,
      afterReturn,
      liftedAfterReturn: liftedAfterReturn.asked,
    });
  }

  // 25e. A retry on reconnect or return promotes refreshWork out of failed while its POST is
  // in flight, and a 409 answer with no envelope clears the prior 500 error cleanly.
  {
    const reconnectWorld = createWorld();
    reconnectWorld.server.fail = { method: "POST", status: 500 };
    const h1 = reconnectWorld.store.projection({ name: "repo-metadata" });
    await settle();
    const failedWork = reconnectWorld.work(h1);
    reconnectWorld.look(h1);
    reconnectWorld.server.fail = null;
    reconnectWorld.server.unanswered = ({ method }) => method === "POST";
    await reconnectWorld.clock.moveTo(T0 + 60_000);
    reconnectWorld.connection(false);
    await settle();
    reconnectWorld.connection(true);
    await settle();
    const onReconnectWork = reconnectWorld.work(h1);
    const onReconnectFreshness = h1.freshness();
    h1.release();

    const remountWorld = createWorld();
    remountWorld.server.fail = { method: "POST", status: 500 };
    const h2 = remountWorld.store.projection({ name: "repo-metadata" });
    await settle();
    h2.release();
    remountWorld.server.fail = null;
    remountWorld.server.unanswered = ({ method }) => method === "POST";
    await remountWorld.clock.moveTo(T0 + 60_000);
    const h3 = remountWorld.store.projection({ name: "repo-metadata" });
    await settle();
    const onReturnWork = remountWorld.work(h3);
    const onReturnFreshness = h3.freshness();
    h3.release();

    const clearWorld = createWorld();
    clearWorld.server.fail = { method: "POST", status: 500 };
    const h4 = clearWorld.store.projection({ name: "repo-metadata" });
    await settle();
    h4.release();
    clearWorld.server.fail = { method: "POST", status: 409 };
    await clearWorld.clock.moveTo(T0 + 60_000);
    const h5 = clearWorld.store.projection({ name: "repo-metadata" });
    await settle();
    const after409Work = clearWorld.work(h5);
    const after409Error = h5.error() !== null;
    h5.release();

    stories.push({
      story: "a retry on reconnect or return shows work in flight and clears a prior failure",
      name: "repo-metadata",
      failedWork,
      onReconnectWork,
      onReconnectFreshness,
      onReturnWork,
      onReturnFreshness,
      after409Work,
      after409Error,
    });
  }

  return stories;
}

/**
 * What a projection asks after the server answers its ask with a refusal: a 409 that
 * carries no envelope, as a server answers once it serves no GitHub repository, or a
 * client error, as a server of another version answers a body it does not take.
 */
async function refusals() {
  const stories = [];

  // 26. The page's clock is a minute ahead of the server's, so the hold the server names
  // has lifted by the page's clock, and the projection asks. The answer carries no
  // envelope, so the ask stays asked for the hold it was sent under: the reads that follow
  // while the server names that hold ask nothing, and the first that names none asks.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.lagMs = 60_000;
    world.server.fail = { method: "POST", status: 409 };
    const handle = world.store.projection({ name });
    await settle();
    world.look(handle);
    await world.clock.moveTo(LIFT);
    const atLift = world.look(handle);
    await world.clock.moveTo(LIFT + 60_000 - 1000);
    const whileHeld = tally(world.look(handle).asked);
    await world.clock.moveTo(LIFT + 120_000);
    stories.push({
      story: "an answer with no envelope stays asked for the hold it was sent under",
      name,
      atLift: atLift.asked,
      whileHeld,
      serverLifted: world.look(handle).asked,
    });
    handle.release();
  }

  // 27. The server refuses the automatic ask with a client error. That is its answer, and
  // a surface that takes the projection again once they have let it go does not send the
  // ask again, as it does after a 500 or no answer at all (15). A reader's Retry still asks.
  for (const ref of REFS) {
    const world = createWorld();
    world.server.fail = { method: "POST", status: 400 };
    const surfaces = twoSurfaces(world, ref);
    await settle();
    const opened = world.look(surfaces.first);
    surfaces.release();
    world.server.fail = null;
    const back = twoSurfaces(world, ref);
    await settle();
    const returned = world.look(back.first);
    await back.second.refresh();
    await settle();
    stories.push({
      story: "an ask the server refuses is not sent again when a reader comes back",
      name: ref.name,
      login: ref.params?.login ?? null,
      opened: opened.asked,
      work: opened.work,
      returned: returned.asked,
      retried: world.look(back.first).asked.filter((line) => line.includes(" POST ")),
    });
    back.release();
  }

  return stories;
}

async function main() {
  const parts = {
    holds,
    "failed-jobs": failedJobs,
    "failed-requests": failedRequests,
    reconnects,
    refusals,
  };
  if (!Object.hasOwn(parts, PART)) {
    throw new Error(`no part ${PART}: one of ${Object.keys(parts).join(", ")}`);
  }
  const stories = await parts[PART]();
  // Only the first part's holds lift at LIFT; a failed job's backoff counts from its failure.
  const record = {
    ...(PART === "holds" ? { lift: iso(LIFT) } : {}),
    ...(PART === "failed-jobs" ? { backoffSeconds: BACKOFF_MS / 1000 } : {}),
    stories,
  };
  process.stdout.write(`${JSON.stringify(record, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
