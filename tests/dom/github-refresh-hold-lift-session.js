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
// `cli-ui-github-refresh-hold-lift.tryscript.md` pins the first two parts and
// `cli-ui-github-refresh-failed-requests.tryscript.md` the third: no part outgrows one
// console block, and no transcript the length a reviewer can read.
//
//   node tests/dom/github-refresh-hold-lift-session.js                  the server holds the ask
//   node tests/dom/github-refresh-hold-lift-session.js failed-jobs      a job starts and then fails
//   node tests/dom/github-refresh-hold-lift-session.js failed-requests  a request gets no answer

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

  for (const ref of REFS) {
    for (const { how, status } of FAILURES) {
      // 15. The automatic ask's own request fails. It is not sent again by itself, however
      // long the surfaces hold the projection, nor when they let it go and one takes it
      // again, as a reader who leaves the page and comes back does: a reader's Retry is
      // what asks next.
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
          story: "an ask whose request fails is not sent again by itself",
          ...told(ref, how),
          opened: opened.asked,
          work: opened.work,
          hourLater: hourLater.asked,
          armed: hourLater.armed,
          returned: returned.asked,
          retried: world.look(back.first).asked,
          shown: [...new Set([...surfaces.shown(), ...back.shown()])],
        });
        back.release();
      }

      // 16. The read that follows a running job fails, or the server stops under the job:
      // the wait for that job ends there, and nothing is asked or read again by itself.
      {
        const world = createWorld();
        world.server.runningReads = 3;
        world.server.fail = { method: "GET", status, onceRunning: true };
        const surfaces = twoSurfaces(world, ref);
        await settle();
        const opened = world.look(surfaces.first);
        await world.clock.moveTo(T0 + 3_600_000);
        const hourLater = world.look(surfaces.first);
        stories.push({
          story: "a read that fails while a job runs ends the wait for it",
          ...told(ref, how),
          opened: opened.asked,
          work: opened.work,
          hourLater: hourLater.asked,
          armed: hourLater.armed,
          shown: surfaces.shown(),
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
        asks: sent.asked.filter((line) => line.includes(" POST ")),
        reads: tally(sent.asked).reads,
        work: sent.work,
        armed: sent.armed,
      });
      surfaces.release();
    }
  }

  return stories;
}

async function main() {
  const parts = { holds, "failed-jobs": failedJobs, "failed-requests": failedRequests };
  if (!Object.hasOwn(parts, PART)) {
    throw new Error(`no part ${PART}: one of ${Object.keys(parts).join(", ")}`);
  }
  const stories = await parts[PART]();
  // Only the first part's holds lift at LIFT; a failed job's backoff counts from its failure.
  const record = PART === "holds" ? { lift: iso(LIFT), stories } : { stories };
  process.stdout.write(`${JSON.stringify(record, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
