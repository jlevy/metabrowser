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
      [
        "javascript href",
        { type: "pull-request", id: "1", href: "javascript:alert(1)", title: "A", number: 1 },
      ],
      [
        "data href",
        { type: "pull-request", id: "1", href: "data:text/html,<script>", title: "A", number: 1 },
      ],
      [
        "protocol-relative href",
        { type: "pull-request", id: "1", href: "//evil.example/pull/1", title: "A", number: 1 },
      ],
      [
        "control-padded href",
        { type: "pull-request", id: "1", href: "java\tscript:alert(1)", title: "A", number: 1 },
      ],
      [
        "vbscript href",
        { type: "pull-request", id: "1", href: "vbscript:msgbox(1)", title: "A", number: 1 },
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
    store.put(base, { feed: "list", generation: "1:5" });

    // Stale cross-feed writes across multiple generations must not overwrite a newer summary (A4).
    store.put(
      { ...base, title: "Stale search 1", updated_at: "2026-12-19T10:00:00Z" },
      { feed: "search", generation: "s1" },
    );
    store.put(
      { ...base, title: "Stale search 2", updated_at: "2026-12-19T10:00:00Z" },
      { feed: "search", generation: "s2" },
    );
    // Default-feed write omitting `feed` with non-null generation must not bypass timestamp checks (A4).
    store.put(
      { ...base, title: "Stale default", updated_at: "2026-12-19T09:00:00Z" },
      { generation: "d1" },
    );
    // Out-of-order older generation pair on the same owning feed must not overwrite.
    store.put(
      { ...base, title: "Out-of-order gen", updated_at: "2026-12-19T12:00:00Z" },
      { feed: "list", generation: "1:2" },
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
    // Unversioned write must not clobber a versioned facet unless `force: true` (A4).
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "blocked" } },
      facetRevisions: { readiness: null },
    });
    const countAfterIdempotent = notifications.length;

    // Second facet arrives with monotonic numeric revisions; lower revision must be rejected (A4).
    store.put(base, {
      facetsOnly: true,
      facets: { changes: { files: 3, additions: 20, deletions: 4 } },
      facetRevisions: { changes: 2 },
    });
    store.put(base, {
      facetsOnly: true,
      facets: { changes: { files: 99, additions: 0, deletions: 0 } },
      facetRevisions: { changes: 1 },
    });

    // Newer generation on same feed updates summary while preserving both facets.
    store.put(
      { ...base, title: "Updated title", updated_at: "2026-12-19T12:05:00Z" },
      { feed: "list", generation: "1:6" },
    );
    // Same-feed generation regressing updated_at must not overwrite newer summary (A4).
    store.put(
      { ...base, title: "Regressed title", updated_at: "2026-12-19T12:01:00Z" },
      { feed: "list", generation: "1:7" },
    );
    const finalObj = store.get({ type: "pull-request", id: "42" });

    // Parented references keep identical child IDs isolated under distinct parents.
    const fileUnderParent1 = {
      type: "changed-file",
      id: "README.md",
      parent: { type: "pull-request", id: "1" },
      href: "/pull/1/file/README.md",
      title: "README in parent one",
      updated_at: "2026-12-19T12:00:00Z",
    };
    const fileUnderParent2 = {
      type: "changed-file",
      id: "README.md",
      parent: { type: "pull-request", id: "2" },
      href: "/pull/2/file/README.md",
      title: "README in parent two",
      updated_at: "2026-12-19T12:00:00Z",
    };
    store.put(fileUnderParent1);
    store.put(fileUnderParent2);
    const parentKeysDistinct =
      runtime.canonicalObjectKey(fileUnderParent1) !==
        runtime.canonicalObjectKey(fileUnderParent2) &&
      store.get({
        type: "changed-file",
        id: "README.md",
        parent: { type: "pull-request", id: "1" },
      })?.title === "README in parent one" &&
      store.get({
        type: "changed-file",
        id: "README.md",
        parent: { type: "pull-request", id: "2" },
      })?.title === "README in parent two";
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
      parentKeysDistinct,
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

  // 6. SDK view-header frame (`mountFrame`, reached through `mb.mountViewHeaderFrame`).
  {
    const doc = createMiniDocument();
    const host = doc.createElement("div");
    const frame = await sandbox.metabrowser.mountViewHeaderFrame(host, {
      path: "/pulls/open",
      className: "pulls-open",
      eyebrowHtml: '<span class="file-header-path">octo/demo</span>',
      title: "Pull Requests",
      lineHtml: '<span class="view-header-item">12 open</span>',
      counterpart: true,
    });
    const initialElement = frame.element;
    const initialHadRuled = frame.element.classList.contains("view-header-frame--ruled");
    const initialCounterpart = frame.slots.end.hasAttribute("data-counterpart");
    // The title's button follows the title in its group, as in every view header
    // (docs/design-system.md, "View Headers").
    const run = frame.slots.title.parentNode?.childNodes ?? [];
    const endFollowsTitle =
      frame.slots.end.parentNode === frame.slots.title.parentNode &&
      run.indexOf(frame.slots.end) === run.indexOf(frame.slots.title) + 1;
    const slotsFrozenInitially = Object.isFrozen(frame.slots);

    // In-place update mutates slots, path, and className without recreating the header box (A10/A13).
    frame.update({
      path: "/pulls/closed",
      className: "pulls-closed",
      title: "Pull Requests",
      lineHtml: '<span class="view-header-item">13 open</span>',
      tabsHtml: '<button role="tab">Open</button>',
    });
    const sameElementAfterUpdate = frame.element === initialElement;
    const tabbedAfterUpdate =
      frame.element.classList.contains("view-header-frame--tabbed") &&
      !frame.element.classList.contains("view-header-frame--ruled") &&
      frame.slots.tabs !== null;
    const pathAndClassUpdated =
      frame.element.getAttribute("data-path") === "/pulls/closed" &&
      frame.element.classList.contains("pulls-closed") &&
      !frame.element.classList.contains("pulls-open") &&
      frame.element.classList.contains("view-header-frame--tabbed");
    const slotsFrozenAfterTabs = Object.isFrozen(frame.slots);

    // Removing tabs and clearing path/className restores the ruled state in place.
    frame.update({ tabsHtml: "", path: undefined, className: "" });
    const ruledAfterClearingTabs =
      frame.element.classList.contains("view-header-frame--ruled") &&
      frame.slots.tabs === null &&
      frame.element.getAttribute("data-path") === null &&
      !frame.element.classList.contains("pulls-closed");

    frame.dispose();
    steps.push({
      step: "SDK view-header frame renders, updates in place, and disposes cleanly",
      initialHadRuled,
      initialCounterpart,
      endFollowsTitle,
      slotsFrozenInitially,
      sameElementAfterUpdate,
      tabbedAfterUpdate,
      pathAndClassUpdated,
      slotsFrozenAfterTabs,
      ruledAfterClearingTabs,
      hostEmptyAfterDispose: host.childNodes.length === 0,
    });
  }

  // 7. Scope-guarded async ensure() and runProjection() across setScope() / invalidateScope() (A1).
  {
    let ensureCalls = 0;
    let firstEnsureSignalAborted = false;
    let resolveOldEnsure;
    let resolveNewEnsure;
    const store = runtime.createObjectStore({
      getScope: () => ({ revision: "rev-1", repository: "github.com/octo/demo" }),
    });
    store.registerType("commit", {
      scope: "revision",
      load(_ref, { signal }) {
        ensureCalls += 1;
        const callNumber = ensureCalls;
        if (callNumber === 1) {
          signal.addEventListener("abort", () => {
            firstEnsureSignalAborted = true;
          });
          return new Promise((resolve) => {
            resolveOldEnsure = resolve;
          });
        }
        return new Promise((resolve) => {
          resolveNewEnsure = resolve;
        });
      },
    });

    const pOld = store.ensure({ type: "commit", id: "abc" });
    await turn();
    store.setScope({ revision: "rev-2" });
    // New-scope ensure must NOT coalesce onto the stale old-scope flight.
    const pNew = store.ensure({ type: "commit", id: "abc" });
    await turn();
    // Stale old-scope load resolves ignoring abort; must never poison rev-2.
    resolveOldEnsure({
      type: "commit",
      id: "abc",
      href: "/commit/abc",
      title: "Stale rev-1 commit",
      updated_at: "2026-12-19T10:00:00Z",
    });
    await pOld;
    const poisonedByOldEnsure = store.get({ type: "commit", id: "abc" }) !== undefined;
    resolveNewEnsure({
      type: "commit",
      id: "abc",
      href: "/commit/abc",
      title: "Fresh rev-2 commit",
      updated_at: "2026-12-19T12:00:00Z",
    });
    const freshCommit = await pNew;

    // In-flight projection read/rejection after invalidateScope() while refs > 0 must not poison new scope.
    let resolveOldRead;
    let rejectOldRefresh;
    let seededCount = 0;
    let projDisposed = 0;
    store.registerProjection("scope-proj", () => ({
      scope: "revision",
      read() {
        return new Promise((resolve) => {
          resolveOldRead = resolve;
        });
      },
      refresh() {
        return new Promise((_resolve, reject) => {
          rejectOldRefresh = reject;
        });
      },
      seedObjects(snap, api) {
        seededCount += 1;
        if (snap?.item) {
          api.put(snap.item);
        }
      },
      dispose() {
        projDisposed += 1;
      },
    }));

    const ph = store.projection({ name: "scope-proj" });
    await turn();
    // Invalidate while ph still holds a ref and read() is in flight.
    store.setScope({ revision: "rev-3" });
    resolveOldRead({
      label: "stale-rev-2",
      item: {
        type: "commit",
        id: "poison",
        href: "/commit/poison",
        title: "Poison",
        updated_at: "2026-12-19T10:00:00Z",
      },
    });
    await turn();
    await turn();
    const afterStaleRead = {
      freshness: ph.freshness(),
      value: ph.get() ?? null,
      seededCount,
      poisonInStore: store.get({ type: "commit", id: "poison" }) !== undefined,
    };

    // Start a refresh, invalidate while it is pending, then reject it; freshness must stay "absent".
    const staleRefreshPromise = ph.refresh().catch(() => "caught");
    await turn();
    store.setScope({ revision: "rev-4" });
    rejectOldRefresh(new Error("old scope failed"));
    await staleRefreshPromise;
    await turn();
    const afterStaleRejection = {
      freshness: ph.freshness(),
      error: ph.error(),
    };

    // Releasing an invalidated projection calls source.dispose() immediately when refs hit 0 (A7).
    ph.release();

    steps.push({
      step: "scope-guarded async ensure and projection prevent cross-scope poisoning",
      firstEnsureSignalAborted,
      ensureCalls,
      poisonedByOldEnsure,
      freshCommitTitle: freshCommit?.title ?? null,
      afterStaleRead,
      afterStaleRejection,
      disposedOnInvalidatedRelease: projDisposed,
    });
  }

  // 8. Aborted ensure() non-joining, direct load() facet caching, and O(1) subscribed cap (A5, A12).
  {
    let loadCalls = 0;
    let rejectFirst;
    const store = runtime.createObjectStore();
    store.registerType("contributor", {
      scope: "revision",
      load(ref, { signal }) {
        loadCalls += 1;
        if (loadCalls === 1) {
          return new Promise((_resolve, reject) => {
            rejectFirst = reject;
            signal.addEventListener("abort", () => {
              // Defer rejection to a later turn to open the pre-finally window.
              setImmediate(() => reject(new DOMException("aborted", "AbortError")));
            });
          });
        }
        return Promise.resolve({
          type: ref.type,
          id: ref.id,
          href: `/view/#contributor=${ref.id}`,
          title: "Grace Hopper",
          updated_at: "2026-12-19T12:00:00Z",
          profile: { company: "Compiler Lab" },
        });
      },
    });

    const ac = new AbortController();
    const p1 = store.ensure(
      { type: "contributor", id: "gh:grace" },
      { facets: ["profile"], signal: ac.signal },
    );
    ac.abort();
    // Immediately call ensure() BEFORE flight 1's async rejection settles (A5).
    const p2 = store.ensure({ type: "contributor", id: "gh:grace" }, { facets: ["profile"] });
    const p1Outcome = await p1.then(
      () => "ok",
      (err) => err.name,
    );
    const loadedDirectly = await p2;
    void rejectFirst;
    const loadsAfterSecondCaller = loadCalls;
    // Direct return must populate facet cache so next ensure() hits cache with 0 extra loads (A5).
    const cachedDirect = await store.ensure(
      { type: "contributor", id: "gh:grace" },
      { facets: ["profile"] },
    );
    const loadsAfterCacheCheck = loadCalls;

    // Subscribed entries exceeding maxEntries stay pinned while unsubscribed entries evict in O(1) (A12).
    store.registerType("file", { scope: "revision", maxEntries: 3 });
    const unsubs = [];
    for (let i = 1; i <= 5; i += 1) {
      unsubs.push(store.subscribe({ type: "file", id: `sub-${i}` }, () => {}));
      store.put({
        type: "file",
        id: `sub-${i}`,
        href: `/view/sub-${i}`,
        title: `Sub ${i}`,
        updated_at: "2026-12-19T12:00:00Z",
      });
    }
    for (let i = 1; i <= 5; i += 1) {
      store.put({
        type: "file",
        id: `unsub-${i}`,
        href: `/view/unsub-${i}`,
        title: `Unsub ${i}`,
        updated_at: "2026-12-19T12:00:00Z",
      });
    }
    const pinnedSubsIntact = [1, 2, 3, 4, 5].every(
      (i) => store.get({ type: "file", id: `sub-${i}` }) !== undefined,
    );
    const unsubsEvictedWhileOverCap = [1, 2, 3, 4, 5].every(
      (i) => store.get({ type: "file", id: `unsub-${i}` }) === undefined,
    );
    for (const u of unsubs) {
      u();
    }

    steps.push({
      step: "aborted ensure relaunches cleanly, direct load caches facets, and cap stays O(1)",
      p1Outcome,
      loadsAfterSecondCaller,
      loadsAfterCacheCheck,
      directCompany: loadedDirectly?.profile?.company ?? null,
      directCacheHit: cachedDirect === loadedDirectly,
      pinnedSubsIntact,
      unsubsEvictedWhileOverCap,
    });
  }

  // 9. Projection mid-read refresh, bounded idle LRU disposal, post-release guards, collection invalidation, and pin-changed wiring (A7, A9).
  {
    let resolveInitialRead;
    let refreshInvocations = 0;
    const disposedIds = [];
    const store = runtime.createObjectStore({ maxIdleProjections: 2 });
    store.registerProjection("rollup", (ref) => ({
      scope: "revision",
      read() {
        if (ref.params?.path === "race") {
          return new Promise((resolve) => {
            resolveInitialRead = resolve;
          });
        }
        return Promise.resolve({ path: ref.params?.path, version: 1 });
      },
      refresh() {
        refreshInvocations += 1;
        return Promise.resolve({ path: ref.params?.path, version: 2 });
      },
      dispose() {
        disposedIds.push(ref.params?.path);
      },
    }));

    // Calling refresh() while initial read() is still pending invokes source.refresh() and supersedes read() (A7).
    const hRace = store.projection({ name: "rollup", params: { path: "race" } });
    await turn();
    const refreshedSnap = await hRace.refresh();
    // Stale read() settles after refresh(); must not overwrite refreshed snapshot.
    resolveInitialRead({ path: "race", version: 0 });
    await turn();
    const valueAfterSupersededRead = hRace.get()?.version;

    // Post-release subscribe() and refresh() are safe no-ops (A7).
    let postReleaseNotifications = 0;
    hRace.release();
    hRace.subscribe(() => {
      postReleaseNotifications += 1;
    });
    const refreshCallsBeforePostRelease = refreshInvocations;
    await hRace.refresh();
    const refreshCallsAfterPostRelease = refreshInvocations;

    // Bounded idle retention (`maxIdleProjections: 2`) disposes oldest idle projection (A7).
    const pA = store.projection({ name: "rollup", params: { path: "a" } });
    const pB = store.projection({ name: "rollup", params: { path: "b" } });
    await turn();
    pA.release();
    pB.release();
    const disposedByIdleCap = disposedIds.slice();

    // Collection invalidation notifies subscribers and cleans owned listeners on release (A7).
    store.registerCollection("files", () => {
      const listeners = new Set();
      return {
        scope: "revision",
        rows: () => [
          {
            type: "file",
            id: "a.md",
            href: "/view/a.md",
            title: "a.md",
            updated_at: "2026-12-19T12:00:00Z",
          },
        ],
        freshness: () => "current",
        subscribe(fn) {
          listeners.add(fn);
          return () => listeners.delete(fn);
        },
      };
    });
    const colHandle = store.collection({ name: "files" });
    let invalidatedSawEmpty = false;
    colHandle.subscribe(() => {
      invalidatedSawEmpty = colHandle.rows().length === 0 && colHandle.freshness() === "absent";
    });
    store.invalidateScope("revision");
    colHandle.release();

    // Singleton `mb.objects` listens to `metabrowser:pin-changed`.
    const eventListeners = new Map();
    const pinSandbox = createSdkSandbox({
      METABROWSER_SOURCE_PIN: { pin: "sha-initial" },
      MetabrowserSourcePinGuard: {
        shownPin: (page) => (page && typeof page.pin === "string" ? page.pin : undefined),
      },
      addEventListener(type, fn) {
        if (!eventListeners.has(type)) {
          eventListeners.set(type, new Set());
        }
        eventListeners.get(type).add(fn);
      },
      dispatchEvent(ev) {
        for (const fn of [...(eventListeners.get(ev.type) ?? [])]) {
          fn(ev);
        }
        return true;
      },
    });
    pinSandbox.metabrowser.objects.registerType("commit", { scope: "revision" });
    pinSandbox.metabrowser.objects.registerType("pull-request", { scope: "repository" });
    pinSandbox.metabrowser.objects.put({
      type: "commit",
      id: "c1",
      href: "/commit/c1",
      title: "Rev commit",
      updated_at: "2026-12-19T12:00:00Z",
    });
    pinSandbox.metabrowser.objects.put({
      type: "pull-request",
      id: "9",
      href: "/pull/9",
      title: "Repo PR",
      updated_at: "2026-12-19T12:00:00Z",
    });
    pinSandbox.dispatchEvent({ type: "metabrowser:pin-changed", detail: { pin: "sha-next" } });
    const pinChangedResult = {
      revision: pinSandbox.metabrowser.objects.scope().revision,
      commitEvicted: pinSandbox.metabrowser.objects.get({ type: "commit", id: "c1" }) === undefined,
      pullRetained:
        pinSandbox.metabrowser.objects.get({ type: "pull-request", id: "9" }) !== undefined,
    };

    steps.push({
      step: "projection mid-read refresh, bounded idle eviction, collection invalidation, and pin-changed wiring",
      refreshInvocations,
      refreshedVersion: refreshedSnap?.version ?? null,
      valueAfterSupersededRead,
      postReleaseRefreshSkipped: refreshCallsAfterPostRelease === refreshCallsBeforePostRelease,
      postReleaseNotifications,
      disposedByIdleCap,
      disposedAfterInvalidation: disposedIds,
      invalidatedSawEmpty,
      pinChangedResult,
    });
  }

  // 10. Idempotent store.subscribe() unsubscribe preserves later live subscribers and cap pinning (B2).
  {
    const store = runtime.createObjectStore();
    store.registerType("pull-request", { scope: "repository", maxEntries: 2 });
    const pinnedItem = {
      type: "pull-request",
      id: "1",
      href: "/pull/1",
      title: "Pinned item",
      updated_at: "2026-12-19T12:00:00Z",
    };
    store.put(pinnedItem);

    let sub1Calls = 0;
    let sub2Calls = 0;
    const u1 = store.subscribe({ type: "pull-request", id: "1" }, () => {
      sub1Calls += 1;
    });
    u1();

    const u2 = store.subscribe({ type: "pull-request", id: "1" }, () => {
      sub2Calls += 1;
    });
    // Double-calling u1() must neither delete u2's listener bucket nor mark key evictable.
    u1();

    store.put({
      ...pinnedItem,
      title: "Pinned item updated",
      updated_at: "2026-12-19T12:05:00Z",
    });

    // Exceed maxEntries: 2; actively subscribed item 1 must stay pinned while unsubscribed entries evict.
    store.put({
      type: "pull-request",
      id: "2",
      href: "/pull/2",
      title: "Item two",
      updated_at: "2026-12-19T12:00:00Z",
    });
    store.put({
      type: "pull-request",
      id: "3",
      href: "/pull/3",
      title: "Item three",
      updated_at: "2026-12-19T12:00:00Z",
    });
    const liveSubRetainedUnderCap = store.get({ type: "pull-request", id: "1" }) !== undefined;

    // Once u2 unsubscribes, item 1 becomes evictable under cap (and double-calling u2 is a safe no-op).
    u2();
    u2();
    store.put({
      type: "pull-request",
      id: "4",
      href: "/pull/4",
      title: "Item four",
      updated_at: "2026-12-19T12:00:00Z",
    });
    store.put({
      type: "pull-request",
      id: "5",
      href: "/pull/5",
      title: "Item five",
      updated_at: "2026-12-19T12:00:00Z",
    });
    const evictedAfterLiveUnsub = store.get({ type: "pull-request", id: "1" }) === undefined;

    steps.push({
      step: "idempotent subscribe unsubscribe preserves later subscribers and pinning",
      sub1Calls,
      sub2Calls,
      liveSubRetainedUnderCap,
      evictedAfterLiveUnsub,
    });
  }

  // 11. Facet revision checks use isNewerGeneration() for <epoch>:<seq> ordering and NaN/Infinity rejection (B3).
  {
    const store = runtime.createObjectStore();
    store.registerType("pull-request", { scope: "repository" });
    const base = {
      type: "pull-request",
      id: "77",
      href: "/pull/77",
      title: "Facet ordering PR",
      updated_at: "2026-12-19T12:00:00Z",
    };

    // Seed readiness via inherited `generation: "1:5"` and numeric changes at revision 5.
    store.put(base, {
      generation: "1:5",
      facets: { readiness: { verdict: "ready" }, changes: { files: 5 } },
      facetRevisions: { changes: 5 },
    });

    let notifCount = 0;
    const unsub = store.subscribe({ type: "pull-request", id: "77" }, () => {
      notifCount += 1;
    });

    // Stale <epoch>:<seq> (both inherited and explicit), identical pair, and NaN/Infinity must be rejected.
    store.put(base, {
      facetsOnly: true,
      generation: "1:2",
      facets: { readiness: { verdict: "stale-seq" } },
    });
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "stale-epoch" } },
      facetRevisions: { readiness: "0:99" },
    });
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "same-rev" } },
      facetRevisions: { readiness: "1:5" },
    });
    store.put(base, {
      facetsOnly: true,
      facets: { changes: { files: 999 }, readiness: { verdict: "nan-poison" } },
      facetRevisions: { changes: Number.NaN, readiness: Number.NaN },
    });
    store.put(base, {
      facetsOnly: true,
      facets: { changes: { files: 888 } },
      facetRevisions: { changes: Number.POSITIVE_INFINITY },
    });
    const afterRejected = store.get({ type: "pull-request", id: "77" });
    const rejectedNotifications = notifCount;

    // Newer <epoch>:<seq> (same epoch higher seq, then higher epoch lower seq) and higher finite number succeed.
    store.put(base, {
      facetsOnly: true,
      generation: "1:6",
      facets: { readiness: { verdict: "needs-review" } },
    });
    const verdictAfterSeqAdvance = store.get({ type: "pull-request", id: "77" })?.readiness
      ?.verdict;
    store.put(base, {
      facetsOnly: true,
      facets: { readiness: { verdict: "merged" }, changes: { files: 7 } },
      facetRevisions: { readiness: "2:0", changes: 6 },
    });
    const afterAccepted = store.get({ type: "pull-request", id: "77" });
    unsub();

    steps.push({
      step: "facet revision ordering enforces epoch:seq monotonicity and rejects non-finite numbers",
      rejectedNotifications,
      verdictAfterRejected: afterRejected?.readiness?.verdict ?? null,
      filesAfterRejected: afterRejected?.changes?.files ?? null,
      verdictAfterSeqAdvance,
      finalVerdict: afterAccepted?.readiness?.verdict ?? null,
      finalFiles: afterAccepted?.changes?.files ?? null,
      acceptedNotifications: notifCount - rejectedNotifications,
    });
  }

  // 12. Projection source.dispose() runs at most once even with maxIdleProjections: 0 and sync release during invalidateScope() (B4).
  {
    let zeroIdleDisposes = 0;
    const zeroIdleStore = runtime.createObjectStore({ maxIdleProjections: 0 });
    zeroIdleStore.registerProjection("ephemeral", () => ({
      scope: "revision",
      read: () => Promise.resolve({ ok: true }),
      dispose() {
        zeroIdleDisposes += 1;
      },
    }));
    const hZero = zeroIdleStore.projection({ name: "ephemeral" });
    await turn();
    hZero.subscribe(() => {
      hZero.release();
    });
    zeroIdleStore.invalidateScope("revision");
    zeroIdleStore.invalidateScope("revision");
    hZero.release();

    let defaultIdleDisposes = 0;
    const defaultStore = runtime.createObjectStore();
    defaultStore.registerProjection("ephemeral", () => ({
      scope: "revision",
      read: () => Promise.resolve({ ok: true }),
      dispose() {
        defaultIdleDisposes += 1;
      },
    }));
    const hDefault = defaultStore.projection({ name: "ephemeral" });
    await turn();
    hDefault.subscribe(() => {
      hDefault.release();
    });
    defaultStore.invalidateScope("revision");
    hDefault.release();

    steps.push({
      step: "projection source.dispose() runs at most once on synchronous release during invalidation",
      zeroIdleDisposes,
      defaultIdleDisposes,
    });
  }

  // 13. restartProjections(): a held projection refreshes past its in-flight answer, which is
  // dropped, and keeps its value until the refresh answers; an idle one is disposed, so the
  // next acquire starts a new source; a projection not named is left alone.
  {
    const log = [];
    let sources = 0;
    /** @type {Map<string, (value: unknown) => void>} */
    const answers = new Map();
    const store = runtime.createObjectStore();
    const register = (name) =>
      store.registerProjection(name, () => {
        sources += 1;
        const source = sources;
        return {
          scope: "repository",
          read() {
            log.push(`${name}#${source} read`);
            return new Promise((resolve) => answers.set(`${name}#${log.length} read`, resolve));
          },
          refresh() {
            log.push(`${name}#${source} refresh`);
            return new Promise((resolve) => answers.set(`${name}#${log.length} refresh`, resolve));
          },
          dispose() {
            log.push(`${name}#${source} dispose`);
          },
        };
      });
    register("held");
    register("idle");
    register("other");
    /** Answer the latest *kind* request of projection *name*. */
    const answer = (name, kind, value) => {
      const key = [...answers.keys()].findLast((k) => k.startsWith(`${name}#`) && k.endsWith(kind));
      answers.get(key)(value);
      answers.delete(key);
    };
    const held = store.projection({ name: "held" });
    const other = store.projection({ name: "other" });
    await turn();
    answer("held", "read", { answer: "before" });
    answer("other", "read", { answer: "other" });
    await turn();
    const idle = store.projection({ name: "idle" });
    await turn();
    answer("idle", "read", { answer: "idle" });
    await turn();
    idle.release();
    // A poll the held projection started before the clear is still on its way.
    void held.refresh({ poll: true });
    await turn();
    let settled = false;
    const restarted = store.restartProjections(["held", "idle"]).then(() => {
      settled = true;
    });
    await turn();
    const during = { value: held.get(), freshness: held.freshness(), settled };
    // The poll from before answers first; then the restart's refresh answers.
    const [stalePoll] = [...answers.keys()].filter((k) => k.startsWith("held#"));
    answers.get(stalePoll)({ answer: "stale poll" });
    answers.delete(stalePoll);
    await turn();
    const afterStalePoll = held.get();
    answer("held", "refresh", { answer: "after" });
    await restarted;
    const reacquired = store.projection({ name: "idle" });
    await turn();
    steps.push({
      step: "restartProjections refreshes held projections past stale answers and drops idle ones",
      log,
      during,
      afterStalePoll,
      after: { value: held.get(), freshness: held.freshness(), settled },
      other: other.get(),
      reacquiredFreshness: reacquired.freshness(),
    });
    held.release();
    other.release();
    reacquired.release();
  }

  // 14. Work a source tracks (`controls.track`) belongs to the epoch that started it, as its
  // answers do: a restart drops its count, so a request the source's cancel never reaches
  // does not hold the restarted projection at `refreshing`, and its late settle releases
  // nothing the new epoch counts. The source here cancels nothing, like step 13's.
  {
    const store = runtime.createObjectStore();
    /** @returns {{promise: Promise<unknown>, resolve: (value?: unknown) => void}} */
    const deferred = () => {
      /** @type {(value?: unknown) => void} */
      let resolve = () => {};
      const promise = new Promise((done) => {
        resolve = done;
      });
      return { promise, resolve };
    };
    /** @type {Map<string, ReturnType<typeof deferred>>} */
    const pending = new Map();
    store.registerProjection("tracked", (ref, _api, controls) => ({
      scope: "repository",
      read() {
        const automatic = deferred();
        pending.set(`${ref.params.story} automatic`, automatic);
        controls.track?.(automatic.promise);
        return { answer: "read" };
      },
      refresh() {
        if (ref.params.story === "restart tracks its own") {
          const own = deferred();
          pending.set(`${ref.params.story} restarted`, own);
          controls.track?.(own.promise);
        }
        const answer = deferred();
        pending.set(`${ref.params.story} refresh`, answer);
        return answer.promise;
      },
    }));
    const stories = {};
    for (const story of ["restart tracks nothing", "restart tracks its own"]) {
      const handle = store.projection({ name: "tracked", params: { story } });
      /** @type {string[]} */
      const notified = [];
      handle.subscribe(() => notified.push(handle.freshness()));
      await turn();
      const record = { afterRead: handle.freshness() };
      const restarted = store.restartProjections(["tracked"]);
      await turn();
      record.duringRestart = handle.freshness();
      pending.get(`${story} refresh`).resolve({ answer: "restarted" });
      await restarted;
      await turn();
      record.afterRestart = handle.freshness();
      // The automatic request from before the restart answers late.
      pending.get(`${story} automatic`).resolve();
      await turn();
      record.afterLateSettle = handle.freshness();
      pending.get(`${story} restarted`)?.resolve();
      await turn();
      record.afterOwnSettle = handle.freshness();
      record.value = handle.get();
      record.notified = notified;
      stories[story] = record;
      handle.release();
    }
    steps.push({
      step: "tracked work belongs to its epoch, so a restart drops what it counted",
      stories,
    });
  }

  // 15. refreshRun(): a caller is told how its own run ended, never rejected, whatever the
  // handle shows by the time it hears. The projection tells its subscribers of a failure
  // first, and one of them may start the next run there: `whenTold` is what the handle
  // showed as each caller heard. A caller that read the handle instead took another's
  // request for the end of its own.
  {
    const store = runtime.createObjectStore();
    /** @type {Map<string, {resolve: (value: unknown) => void, reject: (error: unknown) => void}>} */
    const requests = new Map();
    /** @type {string[]} */
    const sent = [];
    store.registerProjection("asked", () => ({
      scope: "repository",
      read: () => ({ answer: "read" }),
      refresh(options) {
        // A restart refreshes with no options.
        const ask = /** @type {{ask?: string} | undefined} */ (options)?.ask ?? "the restart's";
        sent.push(ask);
        return new Promise((resolve, reject) => requests.set(ask, { resolve, reject }));
      },
    }));
    // A source whose own hooks can throw while the projection takes an answer or a
    // failure: what it seeds from a snapshot, and when it asks to be read again.
    const awkward = { seeding: false, dating: false };
    store.registerProjection("awkward", () => ({
      scope: "repository",
      read: () => ({ answer: "read" }),
      refresh(options) {
        const ask = /** @type {{ask: string}} */ (options).ask;
        sent.push(ask);
        return new Promise((resolve, reject) => requests.set(ask, { resolve, reject }));
      },
      seedObjects() {
        if (awkward.seeding) {
          throw new Error("nothing to seed from");
        }
      },
      revalidateAt() {
        if (awkward.dating) {
          throw new Error("no time to give");
        }
        return null;
      },
    }));
    const handle = store.projection({ name: "asked" });
    await turn();
    /** What a caller hears of its run, with what *from* (its handle) showed as it heard. */
    const hear = (promise, from = handle) =>
      promise.then(
        (run) => ({
          ended: run.ended,
          ...(run.ended === "applied" ? { snapshot: run.snapshot } : {}),
          ...(run.ended === "failed" ? { error: run.error.message } : {}),
          whenTold: {
            freshness: from.freshness(),
            error: from.error()?.message ?? null,
            value: from.get(),
          },
        }),
        (error) => ({ rejected: error?.message ?? String(error) }),
      );
    const answer = (ask, value) => requests.get(ask).resolve(value);
    const fail = (ask, message, name = "Error") => {
      const error = new Error(message);
      error.name = name;
      requests.get(ask).reject(error);
    };
    const stories = {};

    {
      const told = hear(handle.refreshRun({ ask: "applied" }));
      await turn();
      answer("applied", { answer: "applied" });
      stories["its answer is taken"] = await told;
    }
    {
      const told = hear(handle.refreshRun({ ask: "failed" }));
      await turn();
      fail("failed", "no answer");
      stories["its request fails"] = await told;
    }
    {
      // Another caller on the same projection asks as soon as it is told of the failure,
      // as a second view does.
      /** @type {Promise<unknown> | null} */
      let next = null;
      const unsubscribe = handle.subscribe(() => {
        if (next === null && handle.error()) {
          next = hear(handle.refreshRun({ ask: "the next ask" }));
        }
      });
      const told = hear(handle.refreshRun({ ask: "fails first" }));
      await turn();
      fail("fails first", "no answer");
      stories["its request fails, and a subscriber asks next"] = await told;
      unsubscribe();
      await turn();
      fail("the next ask", "no answer either");
      stories["the subscriber's ask fails after it"] = await next;
    }
    {
      const overtaken = hear(handle.refreshRun({ ask: "overtaken, then answered" }));
      await turn();
      const overtaking = hear(handle.refreshRun({ ask: "overtaking" }));
      await turn();
      answer("overtaken, then answered", { answer: "late" });
      stories["another ask overtakes it, and its answer comes late"] = await overtaken;
      answer("overtaking", { answer: "overtaking" });
      stories["the ask that overtook it"] = await overtaking;
    }
    {
      const overtaken = hear(handle.refreshRun({ ask: "overtaken, then failed" }));
      await turn();
      const overtaking = hear(handle.refreshRun({ ask: "overtaking again" }));
      await turn();
      fail("overtaken, then failed", "late failure");
      stories["another ask overtakes it, and its request fails late"] = await overtaken;
      answer("overtaking again", { answer: "overtaking again" });
      await overtaking;
    }
    {
      // A second handle on the projection asks the same while the first ask is on its way.
      const other = store.projection({ name: "asked" });
      const before = sent.length;
      const first = hear(handle.refreshRun({ ask: "shared" }));
      const joined = hear(other.refreshRun({ ask: "shared" }));
      // `refresh()` of the same run still rejects, as it always has.
      const legacy = other.refresh({ ask: "shared" }).then(
        () => "resolved",
        (error) => `rejected: ${error.message}`,
      );
      await turn();
      fail("shared", "no answer");
      stories["two callers share one run"] = {
        requests: sent.length - before,
        first: await first,
        joined: await joined,
        refresh: await legacy,
      };
      other.release();
    }
    {
      const told = hear(handle.refreshRun({ ask: "aborted" }));
      await turn();
      fail("aborted", "The operation was aborted.", "AbortError");
      stories["its request is aborted"] = await told;
    }
    {
      const told = hear(handle.refreshRun({ ask: "restarted" }));
      await turn();
      const restarted = store.restartProjections(["asked"]);
      await turn();
      answer("restarted", { answer: "from before the restart" });
      stories["a restart overtakes it"] = await told;
      answer("the restart's", { answer: "restarted" });
      await restarted;
    }
    {
      const told = hear(handle.refreshRun({ ask: "invalidated" }));
      await turn();
      store.invalidateScope("repository");
      await turn();
      answer("invalidated", { answer: "from before the invalidation" });
      stories["an invalidation overtakes it"] = await told;
    }
    {
      const released = store.projection({ name: "asked" });
      released.release();
      const before = sent.length;
      const run = await released.refreshRun({ ask: "after release" });
      stories["its handle was released"] = { ended: run.ended, requests: sent.length - before };
    }
    {
      // The end told is the run's, whatever the source's own hooks throw on the way:
      // `refresh()` of the same run says what was thrown. What the handle shows after
      // such a throw is not this story's.
      const other = store.projection({ name: "awkward" });
      await turn();
      const both = async (ask) => {
        const told = hear(other.refreshRun({ ask }), other);
        const refresh = other.refresh({ ask }).then(
          () => "resolved",
          (error) => `rejected: ${error.message}`,
        );
        await turn();
        return async () => {
          const { whenTold: _shown, ...run } = await told;
          return { ...run, refresh: await refresh };
        };
      };
      awkward.seeding = true;
      const unseeded = await both("unseeded");
      answer("unseeded", { answer: "unseeded" });
      stories["its answer arrives, and the source cannot seed from it"] = await unseeded();
      awkward.seeding = false;
      awkward.dating = true;
      const undated = await both("undated");
      fail("undated", "no answer");
      stories["its request fails, and the source cannot say when to read again"] = await undated();
      awkward.dating = false;
      other.release();
    }
    handle.release();
    steps.push({
      step: "refreshRun tells each caller how its own run ended",
      stories,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
