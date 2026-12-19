// Browserless session: `mb.objects` store, atomic facet lanes, coalesced `ensure`,
// ref-counted `collection` and `projection` handles, pin/repository scope isolation,
// and refresh-plan registration on the production `static/plugin-sdk-views.js`.
//
// `node tests/dom/object-store-session.js` prints the record;
// `tests/test_object_store_session.py` holds it to its invariants.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const viewHeaderFile = path.resolve(__dirname, "../../src/metabrowser/static/view-header.js");

function createMiniDocument() {
  const createElement = (tag) => {
    const attrs = new Map();
    const classes = new Set();
    const node = {
      tagName: String(tag).toUpperCase(),
      ownerDocument: null,
      parentNode: null,
      childNodes: [],
      innerHTML: "",
      textContent: "",
      get className() {
        return [...classes].join(" ");
      },
      set className(val) {
        classes.clear();
        for (const c of String(val).split(/\s+/).filter(Boolean)) {
          classes.add(c);
        }
      },
      classList: {
        add: (...names) => {
          for (const n of names) {
            if (n) {
              classes.add(n);
            }
          }
        },
        remove: (...names) => {
          for (const n of names) {
            classes.delete(n);
          }
        },
        contains: (n) => classes.has(n),
      },
      setAttribute(name, value) {
        attrs.set(name, String(value));
      },
      getAttribute(name) {
        return attrs.has(name) ? attrs.get(name) : null;
      },
      hasAttribute(name) {
        return attrs.has(name);
      },
      removeAttribute(name) {
        attrs.delete(name);
      },
      appendChild(child) {
        if (child.parentNode) {
          child.parentNode.removeChild(child);
        }
        child.parentNode = node;
        node.childNodes.push(child);
        return child;
      },
      removeChild(child) {
        const idx = node.childNodes.indexOf(child);
        if (idx >= 0) {
          node.childNodes.splice(idx, 1);
          child.parentNode = null;
        }
        return child;
      },
      remove() {
        if (node.parentNode) {
          node.parentNode.removeChild(node);
        }
      },
      replaceChildren(...items) {
        for (const old of [...node.childNodes]) {
          node.removeChild(old);
        }
        for (const item of items) {
          node.appendChild(item);
        }
      },
    };
    node.ownerDocument = doc;
    return node;
  };
  const doc = { createElement };
  return doc;
}

function loadStoreRuntime() {
  const sandbox = createSdkSandbox();
  vm.runInContext(fs.readFileSync(viewHeaderFile, "utf8"), sandbox, { filename: viewHeaderFile });
  assert.ok(sandbox.MetabrowserObjectStore, "MetabrowserObjectStore was not exposed");
  assert.ok(sandbox.MetabrowserViewHeader, "MetabrowserViewHeader was not exposed");
  assert.ok(sandbox.metabrowser.objects, "mb.objects singleton was not exposed");
  return sandbox;
}

const turn = () => new Promise((resolve) => setImmediate(resolve));

async function main() {
  const sandbox = loadStoreRuntime();
  const runtime = sandbox.MetabrowserObjectStore;
  const steps = [];

  // 1. Strict normalizer boundary, feed/generation & timestamp merging, and atomic facet lanes.
  {
    const store = runtime.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    store.registerType("pull-request", {
      scope: "repository",
      normalize(raw) {
        if (!raw || typeof raw !== "object" || typeof raw.number !== "number") {
          throw new TypeError("pull-request requires numeric number");
        }
        return raw;
      },
    });

    const rejected = [];
    for (const [label, bad] of [
      ["missing number", { type: "pull-request", id: "1", href: "/pull/1", title: "A" }],
      ["invalid type token", { type: "pull_request", id: "1", href: "/pull/1", title: "A" }],
      [
        "non-UTC timestamp",
        {
          type: "pull-request",
          id: "1",
          href: "/pull/1",
          title: "A",
          number: 1,
          updated_at: "2026-12-19 10:00:00",
        },
      ],
    ]) {
      try {
        store.put(bad);
      } catch (error) {
        rejected.push({ label, error: error.name });
      }
    }

    const notifications = [];
    const unsub = store.subscribe({ type: "pull-request", id: "42" }, (obj) => {
      notifications.push({
        title: obj?.title ?? null,
        readiness: obj?.readiness ?? null,
        changes: obj?.changes ?? null,
      });
    });

    const base = {
      type: "pull-request",
      id: "42",
      href: "/pull/42",
      title: "Initial title",
      number: 42,
      updated_at: "2026-12-19T12:00:00Z",
      actor: { name: "Ada", login: "ada", contributor_id: "gh:ada" },
    };
    store.put(base, { feed: "list", generation: "g1" });

    // Stale cross-feed timestamp must not overwrite a newer summary.
    store.put(
      { ...base, title: "Stale title", updated_at: "2026-12-19T11:00:00Z" },
      { feed: "search" },
    );
    const afterStale = store.get({ type: "pull-request", id: "42" });

    // Atomic facet lanes update independently without touching summary or sibling facets.
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "ready" } },
      facetRevisions: { readiness: "sha-1:main" },
    });
    // Repeating identical facet revision triggers zero redundant subscriber calls.
    const countBeforeIdempotent = notifications.length;
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "ready" } },
      facetRevisions: { readiness: "sha-1:main" },
    });
    const countAfterIdempotent = notifications.length;

    // Second facet arrives; readiness remains intact.
    store.put(base, {
      facetsOnly: true,
      facets: { changes: { files: 3, additions: 20, deletions: 4 } },
      facetRevisions: { changes: "sha-1" },
    });

    // Newer generation on same feed updates summary while preserving both facets.
    store.put(
      { ...base, title: "Updated title", updated_at: "2026-12-19T12:05:00Z" },
      { feed: "list", generation: "g2" },
    );
    const finalObj = store.get({ type: "pull-request", id: "42" });
    unsub();

    steps.push({
      step: "strict normalizer, merge precedence, and atomic keyed facets",
      rejected,
      titleAfterStale: afterStale.title,
      idempotentDelta: countAfterIdempotent - countBeforeIdempotent,
      finalSummaryAndFacets: {
        title: finalObj.title,
        readiness: finalObj.readiness,
        changes: finalObj.changes,
      },
      notificationCount: notifications.length,
    });
  }

  // 2. Coalesced `ensure` with independent per-caller AbortSignal.
  {
    let loadCalls = 0;
    let sharedAborted = false;
    let resolveLoad;
    const store = runtime.createObjectStore();
    store.registerType("contributor", {
      scope: "revision",
      load(ref, { signal }) {
        loadCalls += 1;
        signal.addEventListener("abort", () => {
          sharedAborted = true;
        });
        return new Promise((resolve) => {
          resolveLoad = () => {
            store.put(
              {
                type: ref.type,
                id: ref.id,
                href: `/view/#contributor=${ref.id}`,
                title: "Ada Lovelace",
                updated_at: "2026-12-19T12:00:00Z",
                actor: { name: "Ada Lovelace", login: "ada", contributor_id: "gh:ada" },
              },
              {
                facets: { profile: { company: "Analytical Engine" } },
                facetRevisions: { profile: "etag-1" },
              },
            );
            resolve(undefined);
          };
        });
      },
    });

    const c1 = new AbortController();
    const c2 = new AbortController();
    const p1 = store.ensure(
      { type: "contributor", id: "gh:ada" },
      { facets: ["profile"], signal: c1.signal },
    );
    const p2 = store.ensure(
      { type: "contributor", id: "gh:ada" },
      { facets: ["profile"], signal: c2.signal },
    );

    // Aborting caller 1 rejects p1 without aborting the shared load for caller 2.
    c1.abort();
    let p1Aborted = false;
    try {
      await p1;
    } catch (error) {
      p1Aborted = error.name === "AbortError";
    }
    const abortedWhileWaiterRemains = sharedAborted;
    resolveLoad();
    const resolved = await p2;

    // Subsequent ensure with already-present facet hits cache with zero extra loads.
    const cached = await store.ensure(
      { type: "contributor", id: "gh:ada" },
      { facets: ["profile"] },
    );

    steps.push({
      step: "coalesced ensure with independent caller cancellation",
      loadCalls,
      p1Aborted,
      abortedWhileWaiterRemains,
      company: resolved.profile.company,
      cachedSame: cached === resolved,
    });
  }

  // 3. Ref-counted shared projection handle (`OD-5`) + automatic embedded object seeding.
  {
    let reads = 0;
    let refreshes = 0;
    let shouldFailRefresh = false;
    const store = runtime.createObjectStore();
    store.registerProjection("git-pulse", (ref) => ({
      scope: "revision",
      async read() {
        reads += 1;
        await turn();
        return {
          window: ref.params?.window ?? "30d",
          commits: 42,
          top_contributors: [
            {
              type: "contributor",
              id: "gh:ada",
              href: "/view/#contributor=gh:ada",
              title: "Ada",
              updated_at: "2026-12-19T12:00:00Z",
              actor: { name: "Ada", login: "ada", contributor_id: "gh:ada" },
            },
          ],
        };
      },
      async refresh() {
        refreshes += 1;
        await turn();
        if (shouldFailRefresh) {
          throw new Error("upstream offline");
        }
        return { window: ref.params?.window ?? "30d", commits: 45, top_contributors: [] };
      },
      seedObjects(snapshot, api) {
        for (const item of snapshot.top_contributors ?? []) {
          api.put(item, { feed: "git-pulse" });
        }
      },
    }));

    const h1 = store.projection({ name: "git-pulse", params: { window: "30d" } });
    const h2 = store.projection({ name: "git-pulse", params: { window: "30d" } });
    const states = [h1.freshness()];
    const unsub1 = h1.subscribe(() => states.push(h1.freshness()));

    await turn();
    await turn();
    const seeded = store.get({ type: "contributor", id: "gh:ada" });

    // Failed refresh preserves last-known-good snapshot and transitions to stale.
    shouldFailRefresh = true;
    let refreshErrored = false;
    try {
      await h1.refresh();
    } catch {
      refreshErrored = true;
    }
    const afterFailure = { freshness: h2.freshness(), commits: h2.get()?.commits };

    // Successful refresh updates both handles to current.
    shouldFailRefresh = false;
    await h2.refresh();
    const afterSuccess = { freshness: h1.freshness(), commits: h1.get()?.commits };
    unsub1();
    h1.release();
    h2.release();

    steps.push({
      step: "ref-counted shared projection handle and embedded object seeding",
      reads,
      refreshes,
      initialStates: states.slice(0, 2),
      seededContributor: seeded?.title ?? null,
      refreshErrored,
      afterFailure,
      afterSuccess,
    });
  }

  // 4. Pin-guard revision scoping retains repository-scoped provider objects across pin switches.
  {
    const providedParts = [];
    const store = runtime.createObjectStore({
      getScope: () => ({ revision: "sha-1", repository: "github.com/octo/demo" }),
      provideRefreshPart(id, _fn) {
        providedParts.push(id);
        return () => providedParts.push(`released:${id}`);
      },
    });
    store.registerType("commit", { scope: "revision" });
    store.registerType("pull-request", { scope: "repository" });

    store.put({
      type: "commit",
      id: "aaaa",
      href: "/commit/aaaa",
      title: "Fix bug",
      updated_at: "2026-12-19T12:00:00Z",
    });
    store.put({
      type: "pull-request",
      id: "7",
      href: "/pull/7",
      title: "Open PR",
      updated_at: "2026-12-19T12:00:00Z",
    });

    const releasePart = store.registerRefreshPart("pulls", () => {});
    // Switching revision pin drops revision-scoped commit but keeps repository-scoped PR.
    store.setScope({ revision: "sha-2" });
    const afterPinSwitch = {
      commitPresent: store.get({ type: "commit", id: "aaaa" }) !== undefined,
      pullPresent: store.get({ type: "pull-request", id: "7" }) !== undefined,
    };

    // Switching repository drops repository-scoped PR too.
    store.setScope({ repository: "github.com/octo/other" });
    const afterRepoSwitch = {
      pullPresent: store.get({ type: "pull-request", id: "7" }) !== undefined,
    };
    releasePart();

    // Closed shape registry rejects unknown shapes.
    let badShapeRejected = false;
    try {
      store.registerView("pull-request", "summary-row", { describe: () => ({}), paint: () => {} });
    } catch (error) {
      badShapeRejected = error?.name === "TypeError";
    }

    // Collection params reject pagination cursor `after`.
    let afterCursorRejected = false;
    try {
      runtime.canonicalParameterizedKey({ name: "pulls", params: { state: "open", after: "c1" } });
    } catch (error) {
      afterCursorRejected = error?.name === "TypeError";
    }

    steps.push({
      step: "pin scoping, repository persistence, refresh-plan bridge, and closed shapes",
      afterPinSwitch,
      afterRepoSwitch,
      providedParts,
      badShapeRejected,
      afterCursorRejected,
    });
  }

  // 5. Ref-counted shared collection handle: paging (`more`), `refresh`, live facet updates, and `release`.
  {
    let opened = 0;
    let released = 0;
    let pageCalls = 0;
    let refreshCalls = 0;
    const store = runtime.createObjectStore();
    store.registerType("pull-request", { scope: "repository" });
    store.registerCollection("pulls", (_ref, api) => {
      opened += 1;
      let ids = [];
      let state = "pending";
      const listeners = new Set();
      const memberUnsubs = new Map();
      const emit = () => {
        for (const fn of [...listeners]) {
          fn();
        }
      };
      const watchMembers = () => {
        for (const id of ids) {
          if (!memberUnsubs.has(id)) {
            memberUnsubs.set(
              id,
              api.subscribe({ type: "pull-request", id }, () => emit()),
            );
          }
        }
      };
      const seedPage = (items, generation) => {
        for (const item of items) {
          api.put(item, { feed: "pulls", generation });
        }
      };
      // Seed initial page synchronously on open so first subscribers observe the rows.
      pageCalls += 1;
      seedPage(
        [
          {
            type: "pull-request",
            id: "1",
            href: "/pull/1",
            title: "First PR",
            updated_at: "2026-12-19T12:00:00Z",
          },
        ],
        "g1",
      );
      ids = ["1"];
      watchMembers();
      state = "current";

      return {
        scope: "repository",
        rows: () =>
          ids
            .map((id) => api.get({ type: "pull-request", id }))
            .filter((item) => item !== undefined),
        freshness: () => state,
        async more() {
          pageCalls += 1;
          await turn();
          seedPage(
            [
              {
                type: "pull-request",
                id: "2",
                href: "/pull/2",
                title: "Second PR",
                updated_at: "2026-12-19T11:00:00Z",
              },
            ],
            "g1",
          );
          ids = [...ids, "2"];
          watchMembers();
          emit();
        },
        async refresh() {
          refreshCalls += 1;
          await turn();
          seedPage(
            [
              {
                type: "pull-request",
                id: "3",
                href: "/pull/3",
                title: "Newest PR",
                updated_at: "2026-12-19T13:00:00Z",
              },
              {
                type: "pull-request",
                id: "1",
                href: "/pull/1",
                title: "First PR",
                updated_at: "2026-12-19T12:00:00Z",
              },
            ],
            "g2",
          );
          ids = ["3", "1"];
          watchMembers();
          emit();
        },
        subscribe(fn) {
          listeners.add(fn);
          return () => listeners.delete(fn);
        },
        release() {
          released += 1;
          for (const unsub of memberUnsubs.values()) {
            unsub();
          }
          memberUnsubs.clear();
          listeners.clear();
        },
      };
    });

    const c1 = store.collection({ name: "pulls", params: { state: "open" } });
    const c2 = store.collection({ name: "pulls", params: { state: "open" } });
    let c2Notified = 0;
    const unsubC2 = c2.subscribe(() => {
      c2Notified += 1;
    });
    const afterFirstPage = {
      opened,
      ids: c1.rows().map((item) => item.id),
      freshness: c1.freshness(),
    };
    await c1.more();
    const afterLoadMore = {
      ids: c2.rows().map((item) => item.id),
      pageCalls,
    };
    // Facet update on member notifies collection subscribers without refetching.
    const notifiedBeforeFacet = c2Notified;
    store.put(
      {
        type: "pull-request",
        id: "1",
        href: "/pull/1",
        title: "First PR",
        updated_at: "2026-12-19T12:00:00Z",
      },
      {
        facetsOnly: true,
        facets: { readiness: { verdict: "ready" } },
        facetRevisions: { readiness: "r1" },
      },
    );
    const facetNotifiedCollection = c2Notified > notifiedBeforeFacet;
    await c1.refresh();
    const afterRefresh = {
      ids: c2.rows().map((item) => item.id),
      refreshCalls,
      readinessKept: c2.rows().find((item) => item.id === "1")?.readiness?.verdict ?? null,
    };
    unsubC2();
    c1.release();
    const releasedAfterFirst = released;
    c2.release();
    const releasedAfterLast = released;
    steps.push({
      step: "ref-counted shared collection handle: paging, refresh, live facet propagation, and release",
      afterFirstPage,
      afterLoadMore,
      facetNotifiedCollection,
      afterRefresh,
      releasedAfterFirst,
      releasedAfterLast,
    });
  }

  // 6. SDK view-header frame (`renderFrameHtml`, `mountFrame`, and `mb.mountViewHeaderFrame`).
  {
    const doc = createMiniDocument();
    const host = doc.createElement("div");
    const html = sandbox.MetabrowserViewHeader.renderFrameHtml({
      eyebrowHtml: '<span class="file-header-path">octo/demo</span>',
      title: "Pull Requests <demo>",
      lineHtml: '<span class="view-header-item">12 open</span>',
      counterpart: true,
    });
    const frame = await sandbox.metabrowser.mountViewHeaderFrame(host, {
      eyebrowHtml: '<span class="file-header-path">octo/demo</span>',
      title: "Pull Requests",
      lineHtml: '<span class="view-header-item">12 open</span>',
      counterpart: true,
    });
    const initialElement = frame.element;
    const initialHadRuled = frame.element.classList.contains("view-header-frame--ruled");
    const initialCounterpart = frame.slots.end.hasAttribute("data-counterpart");

    // In-place update mutates slots without recreating the header box and adds tabs.
    frame.update({
      title: "Pull Requests",
      lineHtml: '<span class="view-header-item">13 open</span>',
      tabsHtml: '<button role="tab">Open</button>',
    });
    const sameElementAfterUpdate = frame.element === initialElement;
    const tabbedAfterUpdate =
      frame.element.classList.contains("view-header-frame--tabbed") &&
      !frame.element.classList.contains("view-header-frame--ruled") &&
      frame.slots.tabs !== null;

    // Removing tabs restores the ruled state in place.
    frame.update({ tabsHtml: "" });
    const ruledAfterClearingTabs =
      frame.element.classList.contains("view-header-frame--ruled") && frame.slots.tabs === null;

    frame.dispose();
    steps.push({
      step: "SDK view-header frame renders, updates in place, and disposes cleanly",
      htmlEscapedTitle: html.includes("Pull Requests &lt;demo&gt;"),
      htmlHasRuled: html.includes("view-header-frame--ruled"),
      initialHadRuled,
      initialCounterpart,
      sameElementAfterUpdate,
      tabbedAfterUpdate,
      ruledAfterClearingTabs,
      hostEmptyAfterDispose: host.childNodes.length === 0,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
