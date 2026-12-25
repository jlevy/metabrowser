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

const { createSdkSandbox } = require("./sdk-sandbox.js");
const {
  ALICE,
  BOB,
  FAE,
  FRESHNESS_WINDOW_MS,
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

/**
 * @param {{
 *   assert: typeof import("node:assert/strict"),
 *   createMiniDocument: () => any,
 *   viewMod: {renderContributorsView: Function},
 *   gitEnv: Record<string, unknown>,
 *   gitDetail: Record<string, unknown>,
 * }} session the session's document stand-in, the production view, and its Git fixtures
 */
async function runIdentityStories({ assert, createMiniDocument, viewMod, gitEnv, gitDetail }) {
  const directory = {
    ...gitEnv,
    rows: GIT_ROWS,
    totals: {
      .../** @type {Record<string, unknown>} */ (gitEnv.totals),
      contributors_total: GIT_ROWS.length,
      contributors_matching: GIT_ROWS.length,
    },
  };

  /**
   * Mount the tab in a page of its own: in view unless *inView* is false, against a
   * server *prepare* has set up.
   *
   * @param {{inView?: boolean}} [options]
   * @param {(server: ReturnType<typeof createContributorsServer>) => void} [prepare]
   */
  async function openTab({ inView = true } = {}, prepare = () => {}) {
    const clock = createRecordedClock();
    const doc = createMiniDocument();
    const sandbox = createSdkSandbox({ document: doc, Date: clock.Date });
    const known = knownToGitHub();
    const server = createContributorsServer(clock, known);
    prepare(server);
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
      throw server.fail(new Error(`Unexpected request ${address}`));
    };
    const previous = { window: globalThis.window, document: globalThis.document };
    globalThis.window = sandbox;
    globalThis.document = doc;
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
    });
    const mb = Object.assign(Object.create(sandbox.metabrowser), {
      objects: store,
      navigation: {
        current: () => ({ path: "", fragment: "" }),
        open: async () => {},
        openRoute: () => true,
      },
    });
    const container = doc.createElement("div");
    container.className = "content-body folder-contributors-host";
    doc.body.append(container);
    // The shell says which tab is in view (`setActiveView` in view-composition.js).
    const show = async (active) => {
      sandbox.MetabrowserViewState.setActive(container, active);
      await settle();
    };
    await show(inView);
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
        void handle.refresh();
        await settle();
      },
      close() {
        handle.dispose();
        globalThis.window = previous.window;
        globalThis.document = previous.document;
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

  return { freshnessWindowSeconds: FRESHNESS_WINDOW_MS / 1000, stories };
}

module.exports = { runIdentityStories };
