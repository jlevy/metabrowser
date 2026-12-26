// The identity stories of `tests/dom/contributors-session.js`: what the production
// Contributors tab (`contributors-view.js`, `contributors-model.js`) asks GitHub about its
// rows' accounts, and what it says of each row meanwhile. The production object store and
// `github-contributors` source (`static/plugin-sdk-views.js`) run against the recorded
// server of `contributors-recorded-server.js` on its recorded clock, which is also the
// page's clock, the store's timers, and the source's polls, so a job takes two recorded
// seconds and a hold lifts when the story moves the clock to its time.
//
// Every scene prints the requests since the one before, each at its recorded time, then
// what the tab shows: each row with its account or its "Unlinked" badge, whether the mark
// for identities on their way is mounted, and the notice with its button.
//
// The `failures` stories mount Overview's panel (`repo-pulse-panel.js`) beside the tab, on
// the one store and so the one `github-contributors` projection a page has, and tell what
// both ask when requests fail: a view that asks again as each request fails, alone or in
// turn with the other, asks without end, which the recorded server fails the session for.

const { createSdkSandbox } = require("./sdk-sandbox.js");
const {
  ALICE,
  BOB,
  FAE,
  FRESHNESS_WINDOW_MS,
  PROFILE_TTL_MS,
  T0,
  createContributorsServer,
  createRecordedClock,
  gitIdOf,
  knownToGitHub,
  response,
  settle,
} = require("./contributors-recorded-server.js");

/** One Git contributor row, as `/api/git/contributors` lists it: Git names no account. */
function gitRow(name, oid, commits, share) {
  const id = gitIdOf(oid);
  return {
    type: "contributor",
    id,
    href: `/view/#contributor=${id}`,
    title: name,
    updated_at: "2026-12-18T10:00:00Z",
    actor: { name, login: null, avatar_url: null, is_bot: false, contributor_id: id },
    commits,
    coauthored_commits: 0,
    share,
    first_commit_at: "2026-11-23T09:00:00Z",
    last_commit_at: "2026-12-18T10:00:00Z",
    is_bot: false,
    emails_count: 1,
    sample_commit_oid: oid,
    sparkline: [1, 0, 1, 0],
  };
}

const GIT_ROWS = [
  gitRow("Alice", ALICE, 7, 0.5833),
  gitRow("Bob", BOB, 3, 0.25),
  gitRow("Fae", FAE, 2, 0.1667),
];
const FAE_PUSHED = { login: "octo-fae", gitId: gitIdOf(FAE) };

/** One of Overview's Top Contributors, as `/api/git/pulse` lists it. */
function topContributor(name, oid, commits, share) {
  const id = gitIdOf(oid);
  return {
    type: "contributor",
    id,
    href: `/view/#contributor=${id}`,
    title: name,
    updated_at: "2026-12-18T10:00:00Z",
    actor: { name, login: null, avatar_url: null },
    commits,
    share,
    last_commit_at: "2026-12-18T10:00:00Z",
    sample_commit_oid: oid,
  };
}

// What `/api/git/pulse` answers Overview's panel. Its Top Contributors are the first two
// of the tab's rows, so the two views ask different questions and a request says whose
// it is by what it names.
const PULSE = {
  is_repo: true,
  generation: "g-identities",
  scope: "default",
  window: "all",
  default_branch: "main",
  progress: { state: "ready", commits_scanned: 12, truncated: false },
  totals: { commits_default: 12, commits_all: 12, branches: 1, tags: 0, contributors_total: 3 },
  timeframe: { first_commit_at: "2026-11-23T09:00:00Z", last_commit_at: "2026-12-18T10:00:00Z" },
  cadence: { unit: "week", buckets: [] },
  active_branches: [],
  top_contributors: [
    topContributor("Alice", ALICE, 7, 0.5833),
    topContributor("Bob", BOB, 3, 0.25),
  ],
};
const REPOSITORY_CONTEXT = {
  provider: "github",
  host: "github.com",
  owner: "octo",
  name: "demo",
  served_prefix: "",
};

/**
 * @typedef {{
 *   assert: typeof import("node:assert/strict"),
 *   createMiniDocument: () => any,
 *   model: {createIdentityAsk: Function},
 *   viewMod: {renderContributorsView: Function},
 *   pulseMod: {mountRepoPulsePanel: Function},
 *   gitEnv: Record<string, unknown>,
 *   gitDetail: Record<string, unknown>,
 * }} StorySession the session's document stand-in, the production views, and its Git
 *   fixtures
 */

/**
 * What tells a story: `tell` opens a page, runs the story's scenes, and keeps them in
 * `stories`.
 *
 * @param {StorySession} session
 */
function storyteller({ assert, createMiniDocument, viewMod, pulseMod, gitEnv, gitDetail }) {
  /** @param {ReturnType<typeof gitRow>[]} rows */
  const directoryOf = (rows) => ({
    ...gitEnv,
    rows,
    totals: {
      .../** @type {Record<string, unknown>} */ (gitEnv.totals),
      contributors_total: rows.length,
      contributors_matching: rows.length,
    },
  });

  /**
   * Mount the tab in a page of its own: in view unless *inView* is false, against a
   * server *prepare* has set up. With *overview*, Overview's panel is mounted first on
   * the same store, as the page of a repository root has it, and is the view in front
   * whenever the tab is not.
   *
   * *rows* are the contributors Git lists, *jobMs* how long the server's jobs take, and
   * *maxPolls* how many polls a source's run may spend (`registerPulseProjections`), for
   * a story about the end of them that need not last the page's own thirty seconds.
   *
   * @param {{
   *   inView?: boolean,
   *   overview?: boolean,
   *   rows?: ReturnType<typeof gitRow>[],
   *   jobMs?: number,
   *   maxPolls?: number,
   * }} [options]
   * @param {(
   *   server: ReturnType<typeof createContributorsServer>,
   *   clock: ReturnType<typeof createRecordedClock>,
   *   known: ReturnType<typeof knownToGitHub>,
   * ) => void | Promise<void>} [prepare]
   */
  async function openTab(
    { inView = true, overview = false, rows = GIT_ROWS, jobMs, maxPolls } = {},
    prepare = () => {},
  ) {
    const clock = createRecordedClock();
    const doc = createMiniDocument();
    const sandbox = createSdkSandbox({
      document: doc,
      Date: clock.Date,
      ...(overview ? { METABROWSER_REPOSITORY_CONTEXT: REPOSITORY_CONTEXT } : {}),
    });
    const known = knownToGitHub();
    const server = createContributorsServer(clock, known, jobMs === undefined ? {} : { jobMs });
    await prepare(server, clock, known);
    const directory = directoryOf(rows);
    const fetch = async (url, init = {}) => {
      const answer = await server.fetch(url, init);
      if (answer !== null) {
        return answer;
      }
      const address = String(url);
      if (address.startsWith("/api/git/contributors")) {
        return response(200, directory);
      }
      if (address.startsWith("/api/git/contributor?")) {
        return response(200, gitDetail);
      }
      if (overview) {
        // Overview's own routes: its pulse, and nothing else a story is about.
        return address.startsWith("/api/git/pulse?")
          ? response(200, PULSE)
          : response(500, { error: "not under test" });
      }
      throw server.fail(new Error(`Unexpected request ${address}`));
    };
    const previous = {
      window: globalThis.window,
      document: globalThis.document,
      HTMLElement: globalThis.HTMLElement,
    };
    globalThis.window = sandbox;
    globalThis.document = doc;
    // The panel asks whether what it holds is an element, and every node here is one.
    globalThis.HTMLElement = Object;
    const storeApi = sandbox.MetabrowserObjectStore;
    const store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-identities", repository: "github.com/octo/demo" }),
      now: clock.now,
      setTimeout: clock.setTimeout,
      clearTimeout: clock.clearTimeout,
      isVisible: () => true,
      whenVisible: () => () => {},
    });
    storeApi.registerPulseProjections(store, {
      fetch,
      now: clock.now,
      setTimeout: clock.setTimeout,
      clearTimeout: clock.clearTimeout,
      ...(maxPolls === undefined ? {} : { maxPolls }),
    });
    // The page's reset of saved GitHub data, on this page's store and server. The clear
    // is answered at once or fails the session, so it needs no deadline.
    const savedGitHubData = storeApi.createSavedDataReset(store, {
      fetch,
      deadline: () => new AbortController().signal,
    });
    /** @type {Map<string, () => {level?: string, summary?: string}>} */
    const healthProviders = new Map();
    const observedStore = {
      ...store,
      registerHealthProvider(partId, fn) {
        healthProviders.set(partId, fn);
        return () => {
          if (healthProviders.get(partId) === fn) {
            healthProviders.delete(partId);
          }
        };
      },
    };
    const mb = Object.assign(Object.create(sandbox.metabrowser), {
      objects: observedStore,
      savedGitHubData,
      navigation: {
        current: () => ({ path: "", fragment: "" }),
        open: async () => {},
        openRoute: () => true,
      },
    });
    const container = doc.createElement("div");
    container.className = "content-body folder-contributors-host";
    doc.body.append(container);
    const overviewTab = overview ? doc.createElement("div") : null;
    const panelEl = overview ? doc.createElement("div") : null;
    // The shell says which tab is in view, one at a time (`setActiveView` in
    // view-composition.js).
    const show = async (active) => {
      if (overviewTab) {
        sandbox.MetabrowserViewState.setActive(overviewTab, !active);
      }
      sandbox.MetabrowserViewState.setActive(container, active);
      await settle();
    };
    await show(inView);
    /** @type {{dispose(): void} | null} */
    let panel = null;
    if (overviewTab && panelEl) {
      overviewTab.setAttribute("data-tab-content", "overview");
      overviewTab.append(panelEl);
      doc.body.append(overviewTab);
      panel = pulseMod.mountRepoPulsePanel(
        panelEl,
        { path: "" },
        { root: true, isGithub: true },
        Object.assign(Object.create(mb), {
          fileCatalog: {
            snapshot: () => ({ complete: true, files: [] }),
            subscribe: () => () => {},
          },
        }),
        {},
      );
      await settle();
    }
    const handle = await viewMod.renderContributorsView(container, { path: "" }, mb, {
      isGithub: true,
      pagePath: "/view/",
      debounceMs: 0,
    });
    await settle();

    /** @type {unknown} */
    let firstMark = null;
    const look = (when) => {
      const marks = container.querySelector(".folder-contributors-identity-status").children;
      if (marks.length > 0) {
        firstMark ??= marks[0];
        assert.equal(marks.length, 1, "one mark at most");
        assert.equal(marks[0], firstMark, "the mark keeps its node from answer to answer");
      }
      const slot = container.querySelector(".folder-contributors-notice-slot");
      const box = slot.hidden ? null : slot.children[0];
      const button = box?.querySelector("button") ?? null;
      const reportedHealth = healthProviders.get("folder.contributors")?.() ?? null;
      const health =
        reportedHealth?.level && reportedHealth.level !== "online"
          ? `${reportedHealth.level}: ${reportedHealth.summary ?? ""}`.trim()
          : null;
      return {
        when,
        inView: sandbox.MetabrowserViewState.isActive(container),
        asked: server.asked(),
        rows: container
          .querySelectorAll(".folder-contributors-row-head")
          .map((head) =>
            [
              head.querySelector(".actor-name")?.textContent,
              head.querySelector(".folder-contributors-login")?.textContent,
              ...head
                .querySelectorAll(".folder-contributors-badge")
                .map((badge) => `[${badge.textContent}]`),
            ]
              .filter(Boolean)
              .join(" "),
          ),
        identitiesOnTheirWay: marks.length > 0,
        notice:
          box === null
            ? null
            : [box.children[0].textContent, button && !button.hidden && `[${button.textContent}]`]
                .filter(Boolean)
                .join(" "),
        ...(health !== null ? { health } : {}),
        ...(panelEl
          ? {
              overview: panelEl.querySelectorAll(".repo-pulse-contributor-row").map((row) => {
                const login = row.querySelector(".repo-pulse-contributor-login");
                return [
                  row.querySelector(".actor-name")?.textContent,
                  !login.hidden && login.textContent,
                ]
                  .filter(Boolean)
                  .join(" ");
              }),
            }
          : {}),
      };
    };
    return {
      clock,
      server,
      store,
      known,
      look,
      show,
      /** Press the notice's button. */
      async press() {
        const slot = container.querySelector(".folder-contributors-notice-slot");
        const button = slot.hidden ? null : slot.querySelector("button");
        assert.ok(button && !button.hidden, "the tab shows no notice with a button to press");
        button.click();
        await settle();
      },
      /** The page's own Refresh, as the shell calls it on the view in front. */
      async refresh() {
        server.reader("refreshes the page");
        void handle.refresh();
        await settle();
      },
      /** The reader resets saved GitHub data, as the button of a notice does. */
      async reset() {
        assert.equal(await savedGitHubData.reset(), true, "the reset is answered");
        await settle();
      },
      close() {
        handle.dispose();
        panel?.dispose();
        globalThis.window = previous.window;
        globalThis.document = previous.document;
        globalThis.HTMLElement = previous.HTMLElement;
      },
    };
  }

  const stories = [];
  /**
   * @param {string} story
   * @param {Parameters<typeof openTab>} opening
   * @param {(tab: Awaited<ReturnType<typeof openTab>>, scenes: unknown[]) => Promise<void>} tell
   */
  const tell = async (story, opening, tell) => {
    const tab = await openTab(...opening);
    const scenes = [];
    try {
      await tell(tab, scenes);
    } finally {
      tab.close();
    }
    stories.push({ story, scenes });
  };
  return { tell, stories };
}

/** @param {StorySession} session */
async function runIdentityStories(session) {
  const { tell, stories } = storyteller(session);

  await tell(
    "GitHub is slow: no row is called unlinked before GitHub says so",
    [],
    async (tab, scenes) => {
      scenes.push(tab.look("the tab opens"));
      await tab.clock.advance(1000);
      scenes.push(tab.look("a second later"));
      await tab.clock.advance(1500);
      scenes.push(tab.look("GitHub has answered"));
      await tab.clock.advance(10 * 60_000);
      scenes.push(tab.look("ten minutes later"));
    },
  );

  await tell(
    "a commit not pushed yet is asked about once, and again when the reader comes back",
    [],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("GitHub has answered"));
      tab.known.commits.set(FAE, FAE_PUSHED);
      await tab.show(false);
      await tab.show(true);
      scenes.push(tab.look("Fae pushes, and the reader comes back to the tab at once"));
      await tab.clock.advance(FRESHNESS_WINDOW_MS);
      scenes.push(tab.look("the server's freshness window passes"));
      await tab.show(false);
      await tab.show(true);
      await tab.clock.advance(2500);
      scenes.push(tab.look("the reader comes back to the tab again"));
    },
  );

  await tell(
    "a reader's Refresh asks about a commit pushed since at once",
    [],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("GitHub has answered"));
      tab.known.commits.set(FAE, FAE_PUSHED);
      await tab.refresh();
      await tab.clock.advance(2500);
      scenes.push(tab.look("Fae pushes, and the reader refreshes the page"));
    },
  );

  await tell(
    "a reader's Refresh joins the lookup of the contributor they have open, and is not sent again",
    [],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("GitHub has answered, and Alice's profile is open"));
      // A reader of another page refreshes Alice's profile, which looks her up alone.
      tab.server.otherPageAsks({ logins: ["octo-alice"], retry: true, selected: true });
      await tab.refresh();
      await tab.clock.advance(2500);
      scenes.push(tab.look("the reader refreshes the page while another page looks Alice up"));
    },
  );

  await tell(
    "an hour on a profile is stale: the tab asks for that one account as a batch, which is no reader's choice",
    [
      { rows: GIT_ROWS.slice(0, 2) },
      async (server, clock) => {
        server.otherPageAsks({ sample_oids: [ALICE, BOB] });
        await clock.advance(2000 + PROFILE_TTL_MS);
        // The page's own ask for a stale profile is speculative, and is refused.
        server.shareSpent = true;
      },
    ],
    async (tab, scenes) => {
      scenes.push(tab.look("the page opens an hour after another page's job"));
      await tab.clock.advance(2500);
      scenes.push(tab.look("GitHub has answered"));
    },
  );

  await tell(
    "a job fails: the tab says so, and asks again when the backoff lifts",
    [
      {},
      (server) => {
        server.githubDown = true;
      },
    ],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("the tab opens and its job fails"));
      tab.server.githubDown = false;
      await tab.clock.moveTo(T0 + 2000 + FRESHNESS_WINDOW_MS - 1000);
      scenes.push(tab.look("a second before the backoff lifts"));
      await tab.clock.advance(3500);
      scenes.push(tab.look("the backoff lifts"));
    },
  );

  await tell(
    "over the hourly ceiling: the tab says why it waits, and Retry asks",
    [
      {},
      (server) => {
        server.overCeiling = true;
      },
    ],
    async (tab, scenes) => {
      scenes.push(tab.look("the tab opens"));
      await tab.press();
      await tab.clock.advance(2500);
      scenes.push(tab.look("the reader presses Retry"));
      await tab.clock.advance(10 * 60_000);
      scenes.push(tab.look("ten minutes later"));
    },
  );

  await tell(
    "behind another tab the ask is speculative, and in view it is the reader's page asking",
    [
      { inView: false },
      (server) => {
        server.shareSpent = true;
      },
    ],
    async (tab, scenes) => {
      scenes.push(tab.look("the tab is mounted behind another, the speculative share spent"));
      await tab.show(true);
      await tab.clock.advance(2500);
      scenes.push(tab.look("the reader opens the tab"));
    },
  );

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "an ask that joins another page's job is sent again when that job ends",
      [
        {},
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (tab, scenes) => {
        tab.server.otherPageAsks({ logins: ["octo-zed"], speculative: true });
        arrive();
        await settle();
        scenes.push(tab.look("the tab's ask arrives just after another page's"));
        await tab.clock.advance(2250);
        scenes.push(tab.look("the other page's job ends"));
        await tab.clock.advance(2250);
        scenes.push(tab.look("the tab's own job ends"));
      },
    );
  }

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "an ask abandoned on its way is asked again",
      [
        {},
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (tab, scenes) => {
        scenes.push(tab.look("the tab's ask is on its way"));
        // Another surface of the page reads the same projection again, as its Refresh does.
        const other = tab.store.projection({ name: "github-contributors" });
        void other.refresh().catch(() => {});
        await settle();
        arrive();
        await tab.clock.advance(2500);
        scenes.push(tab.look("another surface refreshes the same data, which abandons it"));
        other.release();
      },
    );
  }

  // A page that polls sixteen times, where the page's own polls for thirty seconds.
  const SIXTEEN_POLLS = 16;
  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "other pages keep the repository busy: the tab's ask is sent again after each job, and the wait ends as it does for a job that never ends",
      [
        { maxPolls: SIXTEEN_POLLS },
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (tab, scenes) => {
        /** Another page's job starts just before the tab's ask on its way arrives. */
        const arriveBehindAnotherPage = async () => {
          const arriveNow = arrive;
          arrive = tab.server.delayNextPost();
          tab.server.otherPageAsks({ logins: ["octo-zed"], retry: true });
          arriveNow();
          await settle();
        };
        await arriveBehindAnotherPage();
        scenes.push(tab.look("the tab's ask arrives just after another page's"));
        await tab.clock.advance(2000);
        await arriveBehindAnotherPage();
        scenes.push(tab.look("that job ends, and the ask is sent again behind another page's"));
        await tab.clock.advance(2000);
        await arriveBehindAnotherPage();
        scenes.push(tab.look("and again, with every poll spent"));
        await tab.clock.advance(10_000);
        scenes.push(tab.look("ten seconds later"));
      },
    );
  }

  await tell(
    "a job that never ends: the tab stops waiting, says so, and offers Retry",
    [{ maxPolls: SIXTEEN_POLLS, jobMs: 3_600_000 }],
    async (tab, scenes) => {
      await tab.clock.advance(3750);
      scenes.push(tab.look("the tab has one poll left"));
      await tab.clock.advance(250);
      scenes.push(tab.look("every poll is spent"));
      await tab.clock.advance(10_000);
      scenes.push(tab.look("ten seconds later"));
    },
  );

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "the tab's ask gets no answer, then Retry's job fails: the tab asks again when that backoff lifts",
      [
        {},
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (tab, scenes) => {
        tab.server.lost = "no answer";
        arrive();
        await settle();
        scenes.push(tab.look("the server stops as the tab asks"));
        tab.server.lost = null;
        tab.server.githubDown = true;
        await tab.refresh();
        await tab.clock.advance(2500);
        scenes.push(tab.look("the server is back and GitHub is not: the reader refreshes"));
        tab.server.githubDown = false;
        await tab.clock.moveTo(T0 + 2000 + FRESHNESS_WINDOW_MS + 3500);
        scenes.push(tab.look("the backoff lifts"));
      },
    );
  }

  await tell(
    "a server whose clock is behind: nothing is asked until its own hold lifts",
    [
      {},
      (server) => {
        server.githubDown = true;
        server.lagMs = 30_000;
      },
    ],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("the tab opens and its job fails"));
      tab.server.githubDown = false;
      await tab.clock.moveTo(T0 + 2000 + FRESHNESS_WINDOW_MS - 1000);
      scenes.push(tab.look("the page's clock passes the hold's time, the server's has not"));
      await tab.clock.advance(3500);
      scenes.push(tab.look("the server's clock passes it"));
    },
  );

  return {
    freshnessWindowSeconds: FRESHNESS_WINDOW_MS / 1000,
    profileFreshSeconds: PROFILE_TTL_MS / 1000,
    stories,
  };
}

/**
 * What both views ask, mounted on the page's one projection, when requests fail.
 *
 * @param {StorySession} session
 */
async function runFailureStories(session) {
  const { tell, stories } = storyteller(session);
  const bothViews = { overview: true, inView: false };
  /** Another page's job has failed, so this page opens under the backoff it left. */
  const underAHold = async (server, clock) => {
    server.githubDown = true;
    server.otherPageAsks({ sample_oids: [ALICE] });
    await clock.advance(2000);
    server.githubDown = false;
  };
  const HOLD_LIFTS = T0 + 2000 + FRESHNESS_WINDOW_MS;

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "the server stops as Overview asks: each view's ask fails once",
      [
        bothViews,
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (page, scenes) => {
        scenes.push(page.look("the page opens, and Overview's ask is on its way"));
        page.server.lost = "no answer";
        arrive();
        await settle();
        scenes.push(page.look("the server stops before the ask arrives"));
        await page.clock.advance(60_000);
        scenes.push(page.look("a minute later"));
        page.server.lost = null;
        await page.show(true);
        await page.clock.advance(2500);
        scenes.push(page.look("the server is back, and the reader opens Contributors"));
      },
    );
  }

  await tell(
    "the server stops while a job runs: each view's request fails once",
    [bothViews],
    async (page, scenes) => {
      scenes.push(page.look("the page opens, and Overview asks"));
      await page.clock.advance(1000);
      await page.show(true);
      scenes.push(page.look("a second later the reader opens Contributors"));
      page.server.lost = "no answer";
      await page.clock.advance(1000);
      scenes.push(page.look("the server stops"));
      await page.clock.advance(60_000);
      scenes.push(page.look("a minute later"));
      page.server.lost = null;
      await page.refresh();
      await page.clock.advance(2500);
      scenes.push(page.look("the server is back, and the reader refreshes"));
    },
  );

  const WHEN_A_HOLD_LIFTS = /** @type {const} */ ({
    "no answer":
      "no server answers when a hold lifts: each view asks once, then the page only reads",
    "HTTP 500":
      "a proxy answers HTTP 500 when a hold lifts: each view asks once, then the page only reads",
    aborted:
      "requests are aborted when a hold lifts: each view asks once, then the page only reads",
  });
  for (const lost of /** @type {const} */ (["no answer", "HTTP 500", "aborted"])) {
    await tell(WHEN_A_HOLD_LIFTS[lost], [bothViews, underAHold], async (page, scenes) => {
      scenes.push(page.look("the page opens under a hold"));
      page.server.lost = lost;
      await page.clock.moveTo(HOLD_LIFTS + 1000);
      scenes.push(page.look("the hold's time comes"));
      await page.clock.advance(30_000);
      scenes.push(page.look("half a minute later"));
      page.server.lost = null;
      await page.clock.advance(35_000);
      scenes.push(page.look("requests are answered again"));
    });
  }

  await tell(
    "the routes raise: the page takes the server's plugin_error for an answer",
    [
      bothViews,
      (server) => {
        server.raising = true;
      },
    ],
    async (page, scenes) => {
      scenes.push(page.look("the page opens"));
      await page.clock.advance(60_000);
      scenes.push(page.look("a minute later"));
      page.server.raising = false;
      await page.show(true);
      await page.clock.advance(2500);
      scenes.push(page.look("the routes work again, and the reader opens Contributors"));
    },
  );

  return { stories, aViewThatCannotRepaint: await tellAViewThatCannotRepaint(session) };
}

/**
 * The production ask (`createIdentityAsk`) of a view whose repaint throws, on the
 * production store and source: a reader's Retry overtakes the ask, so the view is
 * revisited, and what it throws there is said once and left with no one else to catch.
 * Without that the rejection is nobody's, which ends this session as it would report an
 * error on a page.
 *
 * @param {StorySession} session
 */
async function tellAViewThatCannotRepaint({ createMiniDocument, model }) {
  const clock = createRecordedClock();
  const sandbox = createSdkSandbox({ document: createMiniDocument(), Date: clock.Date });
  const server = createContributorsServer(clock, knownToGitHub());
  const storeApi = sandbox.MetabrowserObjectStore;
  const store = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-identities", repository: "github.com/octo/demo" }),
    now: clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    isVisible: () => true,
    whenVisible: () => () => {},
  });
  storeApi.registerPulseProjections(store, {
    fetch: async (url, init = {}) => {
      const answer = await server.fetch(url, init);
      if (answer === null) {
        throw server.fail(new Error(`Unexpected request ${String(url)}`));
      }
      return answer;
    },
    now: clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
  });
  const handle = store.projection({ name: "github-contributors" });
  await settle();
  /** @type {string[]} */
  const said = [];
  const consoleError = console.error;
  console.error = (...args) => {
    said.push(args.map((arg) => (arg instanceof Error ? arg.message : String(arg))).join(": "));
  };
  let revisits = 0;
  try {
    const ask = model.createIdentityAsk(handle, sandbox.metabrowser, {
      revisit() {
        revisits += 1;
        throw new Error("the view cannot repaint");
      },
    });
    const targets = { sampleOids: [ALICE, BOB], logins: [] };
    const arrive = server.delayNextPost();
    ask.want(targets, { inView: true });
    await settle();
    // The reader's Retry overtakes the view's ask before it arrives.
    void handle.refresh({ sample_oids: [ALICE, BOB], retry: true }).catch(() => {});
    arrive();
    await settle();
    const overtaken = server.asked();
    await clock.advance(2500);
    server.asked();
    // The overtaken ask was forgotten all the same: the same question, put by the view's
    // next paint, is sent.
    ask.want(targets, { inView: true });
    await settle();
    const putAgain = server.asked();
    return { overtaken, revisits, said, putAgain };
  } finally {
    console.error = consoleError;
    handle.release();
  }
}

/**
 * What a reader's own hand does to the tab's standing question: the page's Refresh, a
 * notice's Retry, and a reset of saved GitHub data. The first two are told in a directory
 * one batch and two rows long, since a Refresh or a Retry names the first batch of rows
 * only (`CONTRIBUTORS_ENRICH_BATCH_SIZE` in `contributors-model.js`).
 *
 * @param {StorySession} session
 */
async function runReaderStories(session) {
  const { tell, stories } = storyteller(session);
  const batch = /** @type {{CONTRIBUTORS_ENRICH_BATCH_SIZE: number}} */ (session.model)
    .CONTRIBUTORS_ENRICH_BATCH_SIZE;
  // Uma and Val have not pushed their commits as a story begins.
  const UMA = "e1".padEnd(40, "0");
  const VAL = "e2".padEnd(40, "0");
  // The rows of the first batch after Alice and Bob: each commit is on GitHub under its
  // author's own account.
  const others = Array.from({ length: batch - 2 }, (_, index) => {
    const number = String(index + 3).padStart(2, "0");
    return { name: `Dev${number}`, login: `octo-dev${number}`, oid: `c0${number}`.padEnd(40, "0") };
  });
  const LONG_ROWS = [
    gitRow("Alice", ALICE, 30, 0.3),
    gitRow("Bob", BOB, 29, 0.29),
    ...others.map(({ name, oid }) => gitRow(name, oid, 2, 0.02)),
    gitRow("Uma", UMA, 1, 0.01),
    gitRow("Val", VAL, 1, 0.01),
  ];
  /** @param {ReturnType<typeof knownToGitHub>} known */
  const withTheFirstBatch = (known) => {
    for (const { name, login, oid } of others) {
      known.commits.set(oid, { login, gitId: gitIdOf(oid) });
      known.names[login] = name;
    }
    known.names["octo-uma"] = "Uma";
  };
  const longDirectory = /** @type {Parameters<typeof tell>[1]} */ ([
    { rows: LONG_ROWS },
    (_server, _clock, known) => withTheFirstBatch(known),
  ]);
  /**
   * A scene of the long directory: how many rows of the first batch show an account or a
   * badge, and the rows past it in full.
   *
   * @param {{rows: string[]}} scene
   */
  const pastTheBatch = ({ rows, ...scene }) => ({
    ...scene,
    firstBatchAnswered: rows.slice(0, batch).filter((row, index) => row !== LONG_ROWS[index].title)
      .length,
    rowsPastTheFirstBatch: rows.slice(batch),
  });

  await tell(
    "a commit past the first batch is pushed: the reader's Refresh has the tab ask about it again",
    longDirectory,
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(pastTheBatch(tab.look("GitHub has answered for the first batch")));
      await tab.clock.advance(2500);
      scenes.push(pastTheBatch(tab.look("and has neither commit past it")));
      tab.known.commits.set(UMA, { login: "octo-uma", gitId: gitIdOf(UMA) });
      await tab.clock.advance(FRESHNESS_WINDOW_MS);
      scenes.push(pastTheBatch(tab.look("Uma pushes, and the server's freshness window passes")));
      await tab.refresh();
      await tab.clock.advance(2500);
      scenes.push(pastTheBatch(tab.look("the reader refreshes the page")));
      await tab.clock.advance(2500);
      scenes.push(pastTheBatch(tab.look("GitHub has answered again")));
    },
  );

  {
    // The last row of the first batch has not pushed either, as the story begins.
    const lastOfBatch = others[others.length - 1];
    await tell(
      "the Refresh's own answer changes what the tab lacks: the question that follows is put once",
      [
        { rows: LONG_ROWS },
        (_server, _clock, known) => {
          withTheFirstBatch(known);
          known.commits.delete(lastOfBatch.oid);
        },
      ],
      async (tab, scenes) => {
        await tab.clock.advance(5000);
        scenes.push(pastTheBatch(tab.look("GitHub has answered what it can")));
        tab.known.commits.set(lastOfBatch.oid, {
          login: lastOfBatch.login,
          gitId: gitIdOf(lastOfBatch.oid),
        });
        await tab.clock.advance(FRESHNESS_WINDOW_MS);
        await tab.refresh();
        await tab.clock.advance(5000);
        scenes.push(
          pastTheBatch(
            tab.look("the last of the first batch pushes, and the reader refreshes the page"),
          ),
        );
      },
    );
  }

  await tell(
    "a Refresh that gets no answer leaves the tab's question asked, and the next one is answered",
    longDirectory,
    async (tab, scenes) => {
      await tab.clock.advance(5000);
      scenes.push(pastTheBatch(tab.look("GitHub has answered what it can")));
      tab.known.commits.set(UMA, { login: "octo-uma", gitId: gitIdOf(UMA) });
      await tab.clock.advance(FRESHNESS_WINDOW_MS);
      tab.server.lost = "no answer";
      await tab.refresh();
      await tab.clock.advance(FRESHNESS_WINDOW_MS);
      scenes.push(
        pastTheBatch(tab.look("Uma pushes, the server stops, and the reader refreshes the page")),
      );
      tab.server.lost = null;
      await tab.refresh();
      await tab.clock.advance(5000);
      scenes.push(pastTheBatch(tab.look("the server is back, and the reader refreshes again")));
    },
  );

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "the tab's ask gets no answer, and Retry's finds nothing new: the tab's question stays asked",
      [
        { rows: [gitRow("Fae", FAE, 2, 1)] },
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (tab, scenes) => {
        tab.server.lost = "no answer";
        arrive();
        await settle();
        scenes.push(tab.look("the server stops as the tab asks"));
        tab.server.lost = null;
        await tab.press();
        await tab.clock.advance(2500);
        scenes.push(tab.look("the server is back, and the reader presses Retry"));
        await tab.clock.advance(FRESHNESS_WINDOW_MS);
        scenes.push(tab.look("the server's freshness window passes"));
      },
    );
  }

  await tell(
    "saved GitHub data is reset: the tab asks again about a commit GitHub lacked",
    [{ rows: [gitRow("Fae", FAE, 2, 1)] }],
    async (tab, scenes) => {
      await tab.clock.advance(2500);
      scenes.push(tab.look("GitHub has no commit of Fae's"));
      tab.known.commits.set(FAE, FAE_PUSHED);
      await tab.clock.advance(1000);
      scenes.push(tab.look("Fae pushes"));
      await tab.reset();
      await tab.clock.advance(2500);
      scenes.push(tab.look("the reader resets saved GitHub data"));
    },
  );

  return { stories };
}

module.exports = { runFailureStories, runIdentityStories, runReaderStories };
