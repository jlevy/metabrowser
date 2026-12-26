// Browserless session: what a GitHub source does when the server never answers one of its
// requests. The production object store and GitHub sources (`static/plugin-sdk-views.js`)
// and the page's request deadline (`withRequestDeadline` in static/request-error.js) run
// against the recorded server of github-refresh-recorded-server.js on its recorded clock.
// Each request's deadline is armed on that clock, for the length its source asks, so a
// story passes a deadline by moving the clock.
//
// Every story prints the requests the server is asked and the ones the page gives up, each
// at the recorded time, and what `mb.refreshWork` says a surface shows; of a reader's
// press, also how the projection tells its asker the run ended (`refreshRun`). The record's
// `deadlines_ms` is every length of deadline a request was given in any story: one.
// `tests/test_github_source_deadline_session.py` holds the record to its invariants and
// `cli-ui-github-source-deadline.tryscript.md` pins it, one console block a part.
//
//   node tests/dom/github-source-deadline-session.js          a request is never answered
//   node tests/dom/github-source-deadline-session.js bounds   what a deadline leaves alone

const {
  LIFT,
  NAMES,
  T0,
  createWorld,
  settle,
  tally,
  twoSurfaces,
} = require("./github-refresh-recorded-server.js");

const PART = process.argv[2] ?? "unanswered";
const HOUR = 3_600_000;

/** Every world a story was told in, each with its deadlines on the session's clock. */
const worlds = [];
function deadlineWorld() {
  const world = createWorld({ deadlines: true });
  worlds.push(world);
  return world;
}

/** A request the server takes and says nothing to, or answers with a body that never comes. */
const LOST = [
  { lost: "never answered", how: true },
  { lost: "body never arrives", how: "body" },
];

/** What a surface holding *handle* is shown now, and what the server has seen since. */
const see = (world, handle) => {
  const error = handle.error();
  return {
    asked: world.log.splice(0),
    work: world.work(handle),
    ...(error ? { error: error.name } : {}),
  };
};

/**
 * How a press on *handle* ends, as the projection tells whoever asked (`refreshRun`):
 * `applied`, `superseded`, or `failed` with the name of the error the run took. A view
 * decides its next ask by this, and puts a superseded one again. Read when a story looks,
 * since a press may never end.
 */
const pressOn = (handle, options) => {
  let ended = "not yet";
  void handle.refreshRun(options).then((run) => {
    ended = run.ended === "failed" ? `failed: ${run.error.name}` : run.ended;
  });
  return () => ended;
};

/** A press the server answers, waited for; one that joined a request never given up is left. */
async function pressAndWait(handle, options) {
  const ended = pressOn(handle, options);
  for (let round = 0; round < 40 && ended() === "not yet"; round += 1) {
    await settle();
  }
}

/** The length of the deadline a GitHub source gives a request, or null if it gives none. */
async function deadlineAsked() {
  const world = deadlineWorld();
  const handle = world.store.projection({ name: NAMES[0] });
  await settle();
  handle.release();
  return world.deadlines()[0] ?? null;
}

/** A request that is never answered ends at its deadline, whichever request it is. */
async function unanswered(deadlineMs) {
  const stories = [];

  for (const name of NAMES) {
    for (const { lost, how } of LOST) {
      // 1. The first read. There is nothing to show and no time to read again at, so
      // nothing follows the failure until a reader's Retry.
      {
        const world = deadlineWorld();
        world.server.unanswered = ({ method }) => method === "GET" && how;
        const handle = world.store.projection({ name });
        await settle();
        const sent = see(world, handle);
        await world.clock.moveTo(T0 + deadlineMs - 1000);
        const before = see(world, handle);
        await world.clock.moveTo(T0 + deadlineMs);
        const at = see(world, handle);
        world.server.unanswered = null;
        await world.clock.moveTo(T0 + deadlineMs + HOUR);
        const later = see(world, handle);
        await pressAndWait(handle);
        stories.push({
          story: "a first read ends at its deadline",
          name,
          lost,
          sent,
          before,
          at,
          later,
          retried: see(world, handle),
        });
        handle.release();
      }

      // 2. The source's own ask. It is not sent again by itself, nor when the reader
      // leaves and comes back, as an ask whose connection was refused is not.
      {
        const world = deadlineWorld();
        world.server.unanswered = ({ method }) => method === "POST" && how;
        const handle = world.store.projection({ name });
        await settle();
        const sent = see(world, handle);
        await world.clock.moveTo(T0 + deadlineMs - 1000);
        const before = see(world, handle);
        await world.clock.moveTo(T0 + deadlineMs);
        const at = see(world, handle);
        world.server.unanswered = null;
        await world.clock.moveTo(T0 + deadlineMs + HOUR);
        const later = see(world, handle);
        handle.release();
        const back = world.store.projection({ name });
        await settle();
        const returned = see(world, back);
        await pressAndWait(back);
        stories.push({
          story: "an automatic ask ends at its deadline",
          name,
          lost,
          sent,
          before,
          at,
          later,
          returned,
          retried: see(world, back),
        });
        back.release();
      }
    }

    // 3. A read while a job runs: the wait for that job ends with the read.
    {
      const world = deadlineWorld();
      world.server.runningReads = 3;
      world.server.unanswered = ({ method, running }) => method === "GET" && running;
      const handle = world.store.projection({ name });
      await settle();
      const sent = see(world, handle);
      await world.clock.moveTo(T0 + deadlineMs - 1000);
      const before = see(world, handle);
      await world.clock.moveTo(T0 + deadlineMs);
      const at = see(world, handle);
      world.server.unanswered = null;
      await world.clock.moveTo(T0 + deadlineMs + HOUR);
      const later = see(world, handle);
      await pressAndWait(handle);
      stories.push({
        story: "a read while a job runs ends at its deadline",
        name,
        lost: "never answered",
        sent,
        before,
        at,
        later,
        retried: see(world, handle),
      });
      handle.release();
    }

    // 4. A reader's Retry. The press ends as a failure, and the next press is sent.
    {
      const world = deadlineWorld();
      const handle = world.store.projection({ name });
      await settle();
      const opened = see(world, handle);
      world.server.unanswered = ({ method }) => method === "POST";
      const pressEnded = pressOn(handle);
      await settle();
      const sent = see(world, handle);
      await world.clock.moveTo(T0 + deadlineMs - 1000);
      const before = { ...see(world, handle), pressEnded: pressEnded() };
      await world.clock.moveTo(T0 + deadlineMs);
      const at = { ...see(world, handle), pressEnded: pressEnded() };
      world.server.unanswered = null;
      await world.clock.moveTo(T0 + deadlineMs + HOUR);
      const later = see(world, handle);
      await pressAndWait(handle);
      stories.push({
        story: "a reader's Retry ends at its deadline",
        name,
        lost: "never answered",
        opened,
        sent,
        before,
        at,
        later,
        retried: see(world, handle),
      });
      handle.release();
    }
  }

  // 5. The releases' next page, read by its cursor. The rows already shown stay, and the
  // next press reads the page.
  for (const { lost, how } of LOST) {
    const world = deadlineWorld();
    world.server.releasesPaged = true;
    const handle = world.store.projection({ name: "github-releases" });
    await settle();
    const opened = see(world, handle);
    const rows = () => handle.get().rows.map((row) => row.id);
    world.server.unanswered = ({ method }) => method === "GET" && how;
    const pressEnded = pressOn(handle, { more: true });
    await settle();
    const sent = see(world, handle);
    await world.clock.moveTo(T0 + deadlineMs - 1000);
    const before = { ...see(world, handle), pressEnded: pressEnded() };
    await world.clock.moveTo(T0 + deadlineMs);
    const at = { ...see(world, handle), pressEnded: pressEnded(), rows: rows() };
    world.server.unanswered = null;
    await world.clock.moveTo(T0 + deadlineMs + HOUR);
    const later = see(world, handle);
    await pressAndWait(handle, { more: true });
    stories.push({
      story: "the releases' next page ends at its deadline",
      name: "github-releases",
      lost,
      opened,
      sent,
      before,
      at,
      later,
      retried: { ...see(world, handle), rows: rows() },
    });
    handle.release();
  }

  return stories;
}

/** What a deadline leaves alone, and how often a server that answers nothing is read. */
async function bounds(deadlineMs) {
  const stories = [];
  const sentAmong = (lines) => lines.filter((line) => /^\S+ (GET|POST) /.test(line));

  for (const name of NAMES) {
    // 6. Every answer comes a second inside its deadline: each is taken, and the
    // deadlines passing afterwards change nothing.
    {
      const world = deadlineWorld();
      world.server.answerAfterMs = deadlineMs - 1000;
      const handle = world.store.projection({ name });
      await settle();
      const sent = see(world, handle);
      await world.clock.moveTo(T0 + 5 * deadlineMs);
      const answered = see(world, handle);
      await world.clock.moveTo(T0 + HOUR);
      stories.push({
        story: "an answer inside its deadline is taken",
        name,
        sent,
        answered,
        later: see(world, handle),
      });
      handle.release();
    }

    // 7. The surface goes while its read is unanswered: the request ends there, as it
    // did before requests had a deadline, and the deadline's time brings nothing.
    {
      const world = deadlineWorld();
      world.server.unanswered = ({ method }) => method === "GET";
      const handle = world.store.projection({ name });
      await settle();
      const sent = world.log.splice(0);
      handle.release();
      await settle();
      const left = world.log.splice(0);
      await world.clock.moveTo(T0 + 2 * deadlineMs);
      stories.push({
        story: "a surface that goes ends its request at once",
        name,
        sent,
        left,
        later: world.log.splice(0),
      });
    }

    // 8. The server answers nothing from before a hold lifts. The read at the lift ends
    // at its deadline, and so does each retry of it: reads at a widening interval, each
    // waited out, and no ask. Once the server answers, the next read is answered and the
    // lifted hold is asked at once.
    {
      const world = deadlineWorld();
      world.server.holdUntil = LIFT;
      const handle = world.store.projection({ name });
      await settle();
      const opened = see(world, handle);
      world.server.unanswered = () => true;
      await world.clock.moveTo(LIFT + 600_000);
      const silent = see(world, handle);
      world.server.unanswered = null;
      await world.clock.moveTo(LIFT + 600_000 + deadlineMs + 2 * 60_000);
      stories.push({
        story: "a server that answers nothing at a lift is read at a widening interval",
        name,
        opened,
        silent: {
          ...tally(sentAmong(silent.asked)),
          givenUp: silent.asked.filter((line) => line.includes(" given up ")).length,
          work: silent.work,
        },
        answersAgain: see(world, handle),
      });
      handle.release();
    }

    // 9. Two surfaces hold the projection and the server answers nothing. One presses
    // Retry as it is shown each failure, three times: the first read and those three
    // presses are all the page sends.
    {
      const world = deadlineWorld();
      world.server.unanswered = () => true;
      const surfaces = twoSurfaces(world, { name }, 3);
      await settle();
      await world.clock.moveTo(T0 + HOUR);
      const hour = see(world, surfaces.first);
      stories.push({
        story: "a Retry pressed as a deadline's failure is shown is the only request that follows",
        name,
        pressed: surfaces.pressed(),
        sent: sentAmong(hour.asked),
        givenUp: hour.asked.filter((line) => line.includes(" given up ")).length,
        work: hour.work,
        shown: surfaces.shown(),
      });
      surfaces.release();
    }
  }

  return stories;
}

async function main() {
  const parts = { unanswered, bounds };
  if (!Object.hasOwn(parts, PART)) {
    throw new Error(`no part ${PART}: one of ${Object.keys(parts).join(", ")}`);
  }
  // With no deadline to pass, the stories wait a minute, and the record says none was asked.
  const stories = await parts[PART]((await deadlineAsked()) ?? 60_000);
  const deadlinesMs = [...new Set(worlds.flatMap((world) => world.deadlines()))];
  process.stdout.write(`${JSON.stringify({ deadlines_ms: deadlinesMs, stories }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
