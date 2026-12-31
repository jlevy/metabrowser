const { withOperationalRequests } = require("./operational-requests-fixture.js");
// A selected Conversation paints before its optional GitHub projection, which then goes
// after everything painted; a first paint with the projection already held places it.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { Element, recorded, root, settle } = require("./github-pull-page-mount-behavior.js");
const { agesFrom, refHelpers } = require("./sdk-ref-fixture.js");

class TimelineElement extends Element {
  contains(node) {
    return node === this || [...this.descendants()].includes(node);
  }
  get previousElementSibling() {
    return this.parentNode?.children[this.parentNode.children.indexOf(this) - 1] ?? null;
  }
  get nextElementSibling() {
    return this.parentNode?.children[this.parentNode.children.indexOf(this) + 1] ?? null;
  }
  insertBefore(node, before) {
    // Browsers drop focus if an ancestor of the focused link is detached.
    if (node.parentNode !== null && node.contains(document.activeElement)) {
      document.activeElement = null;
    }
    node.remove();
    const at = before === null ? this.children.length : this.children.indexOf(before);
    assert.ok(at >= 0);
    this.children.splice(at, 0, node);
    node.parentNode = this;
  }
}

const firstRevision = "a".repeat(64);
const nextRevision = "b".repeat(64);
const firstCommit = "0123456789".repeat(4);
const lastCommit = "abcdef0123".repeat(4);
const wideId = "9007199254740993";
const timelineRoute = "/api/plugin/github/pull-timeline";
const timelineRefreshRoute = "/api/plugin/github/pull-timeline-refresh";

function fixture(state = "current") {
  const envelope = structuredClone(recorded.current.body);
  envelope.state = state;
  envelope.record_revision = firstRevision;
  envelope.comparison_route = null;
  const record = envelope.record;
  record.comparison = null;
  record.unavailable.comparison = "no_store";
  record.issue_comments[0].id = Number(wideId);
  record.issue_comments[0].timeline_id = wideId;
  record.reviews[0].id = Number(wideId);
  record.reviews[0].timeline_id = wideId;
  record.reviews[0].body = "review body";
  record.reviews.push({ ...record.reviews[1], id: 15, state: "PENDING", submitted_at: null });
  return envelope;
}

const response = (body, status = 200, etag = null) => ({
  status,
  headers: {
    get: (name) => (String(name).toLowerCase() === "etag" ? etag : null),
  },
  json: async () => body,
});

function mount(mountPullPage, envelope, how = {}) {
  const frames = new Map();
  const timers = new Map();
  const marks = [];
  const timelines = [];
  const refreshes = [];
  const markdown = [];
  const listeners = new Map();
  let current = envelope;
  let finishRefresh;
  globalThis.document = {
    visibilityState: "visible",
    activeElement: null,
    addEventListener() {},
    createElement: (tag) => new TimelineElement(tag),
    importNode: () => new TimelineElement("svg"),
  };
  globalThis.window = {
    location: { pathname: "/pull/7" },
    addEventListener(type, fn) {
      if (!listeners.has(type)) {
        listeners.set(type, new Set());
      }
      listeners.get(type).add(fn);
    },
    setTimeout(callback, delay) {
      const id = Symbol();
      timers.set(id, { callback, delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    requestAnimationFrame(callback) {
      const id = Symbol();
      frames.set(id, callback);
      return id;
    },
    cancelAnimationFrame: (id) => frames.delete(id),
    MetabrowserInertHtml: {
      sanitizeHtml: (html) => html,
      kpressProse(html) {
        const link = document.createElement("a");
        link.setAttribute("href", "https://example.com/message");
        link.textContent = html;
        return link;
      },
    },
  };
  globalThis.DOMParser = class {
    parseFromString() {
      return { body: { firstElementChild: null } };
    }
  };
  globalThis.fetch = async (route, options = {}) => {
    const parsed = new URL(String(route), "http://localhost");
    if (parsed.pathname === timelineRoute) {
      assert.equal(options.method, "GET");
      const request = {
        number: Number(parsed.searchParams.get("number")),
        record_revision: parsed.searchParams.get("record_revision"),
      };
      marks.push("timeline request");
      return new Promise((finish) =>
        timelines.push({
          request,
          etagSent: options.headers?.["if-none-match"] ?? null,
          signal: options.signal,
          answer: (
            state,
            events,
            revision = request.record_revision,
            retryable = false,
            retryAfterS = null,
            { refreshing = false, etag = null } = {},
          ) =>
            finish(
              response(
                {
                  state,
                  events,
                  record_revision: revision,
                  refreshing,
                  hold: null,
                  last_refresh: null,
                  ...(retryable ? { retryable } : {}),
                  ...(retryAfterS === null ? {} : { retry_after_s: retryAfterS }),
                },
                200,
                etag,
              ),
            ),
          answer304: (etag = null) => finish(response(null, 304, etag)),
        }),
      );
    }
    if (parsed.pathname === timelineRefreshRoute) {
      assert.equal(options.method, "POST");
      assert.equal(options.headers["content-type"], "application/json");
      const request = JSON.parse(options.body);
      marks.push("timeline refresh");
      return new Promise((finish) =>
        refreshes.push({
          request,
          signal: options.signal,
          answer: (
            refresh,
            state,
            events,
            revision = request.record_revision,
            retryable = false,
            retryAfterS = null,
          ) =>
            finish(
              response(
                {
                  refresh,
                  timeline: {
                    state,
                    events,
                    record_revision: revision,
                    refreshing: refresh === "started" || refresh === "joined",
                    hold: null,
                    last_refresh: null,
                    ...(retryable ? { retryable } : {}),
                    ...(retryAfterS === null ? {} : { retry_after_s: retryAfterS }),
                  },
                  status_route: `${timelineRoute}?number=${request.number}&record_revision=${revision}`,
                },
                refresh === "started" || refresh === "joined" ? 202 : 200,
              ),
            ),
        }),
      );
    }
    if (route === "/api/plugin/github/pull-refresh") {
      return new Promise((finish) => {
        finishRefresh = () => finish(response({ pull: current }, 202));
      });
    }
    if (route.startsWith("/api/plugin/github/pull-markdown?")) {
      const part = new URL(route, "http://localhost").searchParams.get("part");
      markdown.push(part);
      return response({ record_revision: current.record_revision, html: part, assets: {} });
    }
    if (route.startsWith("/api/plugin/github/stacks")) {
      return { status: 404, headers: { get: () => null } };
    }
    assert.equal(route, "/api/plugin/github/pull?number=7");
    return response(current);
  };
  const container = new TimelineElement("main");
  const handle = mountPullPage(
    container,
    { number: 7, tab: "", reader: { initial: { body: envelope }, fetchAfterMs: 0 } },
    {
      perf: {
        measure(label, work) {
          const result = work();
          marks.push(label);
          return result;
        },
        measureAsync: (_label, work) => work(),
      },
      ensureAsset: async () => {},
      loadKpressAssets: async () => {},
      ...refHelpers(document),
      ...agesFrom(document, how.formatAge ?? (() => ({ label: "1d ago", className: "age" }))),
      formatTimestamp: () => "Sep 16, 2026",
      navigation: { href: () => "/view/" },
      sourceKind: () => "filesystem",
      icons: { toggle: "" },
    },
  );
  return {
    handle,
    marks,
    markdown,
    timelines,
    refreshes,
    body: () => {
      const root = container.querySelector(".github-pull-body");
      return (
        root
          ?.querySelectorAll(".github-pull-subtab")
          .find((slot) => slot.getAttribute("data-subtab-state") === "active") ?? root
      );
    },
    note: () => container.querySelector(".github-pull-note"),
    dispatch(type) {
      for (const fn of listeners.get(type) ?? []) {
        fn();
      }
    },
    frame() {
      const ready = [...frames.values()];
      frames.clear();
      for (const callback of ready) {
        callback();
      }
    },
    hasTimer(delay) {
      return [...timers.values()].some((timer) => timer.delay === delay);
    },
    timer(delay) {
      const found = [...timers].filter(([, timer]) => timer.delay === delay);
      assert.ok(
        found.length > 0,
        `no ${delay}ms timer among ${[...timers.values()].map((timer) => timer.delay)}`,
      );
      // Advance every owner due at this time. The shared stacks reader and the page
      // can settle in either order; neither owns the other's polling timer.
      for (const [id, task] of found) {
        timers.delete(id);
        task.callback();
      }
    },
    replace(envelope) {
      current = envelope;
    },
    acknowledgeRefresh() {
      finishRefresh();
    },
  };
}

function order(body) {
  return body.children.map((node) => {
    if (node.classes.has("github-pull-commit")) {
      return node.querySelector(".github-pull-commit-subject").textContent;
    }
    const text = node.querySelector(":scope > .github-pull-text");
    if (text !== null) {
      return text.getAttribute("data-part");
    }
    return node.textContent;
  });
}

async function run() {
  const { mountPullPage, FAST_POLL_MS, SLOW_POLL_MS, TIMELINE_RETRY_MS } = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-page.js")).href
  ).then(withOperationalRequests);
  // The session's timers fire only when it says, so its clock moves only when it says too.
  // A held timeline read sets its wait's end by the clock and then arms what is left of it,
  // so on the wall clock a millisecond that turned between those two reads armed 59,999 ms
  // for the server's 60 s, and an exact wait failed to match (mb-eaia).
  const realNow = Date.now;
  let now = realNow();
  Date.now = () => now;
  const commit = {
    kind: "commit",
    oid: firstCommit,
    subject: "<img> First commit",
    committed_at: "2026-09-16T09:00:00Z",
  };
  const events = [
    { kind: "review", id: "15" }, // A pending review stays with the unmatched discussion.
    { kind: "comment", id: wideId },
    commit,
    commit, // A page boundary can repeat an event.
    { kind: "comment", id: wideId },
    { kind: "review", id: wideId },
    { kind: "commit", oid: lastCommit, subject: "Last commit", committed_at: null },
    { kind: "commit", oid: "https://example.com/", subject: "Invalid ID" },
  ];

  // The conversation paints at once, reading no commits; the cache GET misses, triggers
  // POST pull-timeline-refresh, polls GET with ETag (backing off on 304), and appends
  // late commits after everything painted with every painted node in place.
  const session = mount(mountPullPage, fixture());
  await session.handle.ready;
  await settle();
  session.frame();
  assert.equal(session.timelines.length, 0, "staging never starts a timeline read");
  const placed = session.body();
  const original = order(placed);
  const painted = [...placed.children];
  const heldDescription = placed.children[0].querySelector(".metabrowser-kpress-host");
  const focus = placed.children[1].querySelector("a[href]");
  assert.ok(heldDescription && focus, "the description's Markdown is in its first paint");
  document.activeElement = focus;
  assert.ok(session.markdown.includes(`review/${wideId}`));
  assert.ok(session.markdown.includes(`issue_comment/${wideId}`));
  session.handle.activate();
  session.frame();
  assert.equal(session.timelines.length, 0, "the useful Conversation paints first");
  session.frame();
  const [firstGet] = session.timelines;
  // Commits join a conversation already shown without a routine header note.
  assert.equal(placed.querySelector(".spinner"), null);
  assert.equal(session.note().hidden, true);
  assert.deepEqual(firstGet.request, { number: 7, record_revision: firstRevision });
  assert.equal(session.refreshes.length, 0, "GET runs before any POST refresh");
  assert.ok(
    session.marks.indexOf("githubPull:conversationReady") <
      session.marks.indexOf("timeline request"),
  );
  firstGet.answer("unavailable", [], firstRevision, false, null, { etag: '"tl-1"' });
  await settle();
  session.frame();
  session.frame();
  assert.equal(
    session.refreshes.length,
    1,
    "cache miss online triggers POST pull-timeline-refresh",
  );
  assert.deepEqual(session.refreshes[0].request, { number: 7, record_revision: firstRevision });
  session.refreshes[0].answer("started", "unavailable", []);
  await settle();
  assert.ok(session.hasTimer(1000), "polls GET after 202 started");
  session.timer(1000);
  await settle();
  assert.equal(session.timelines.length, 2);
  assert.equal(session.timelines[1].etagSent, '"tl-1"', "poll sends If-None-Match");
  session.timelines[1].answer304('"tl-1"');
  await settle();
  assert.ok(session.hasTimer(2000), "304 backs off polling delay");
  session.timer(2000);
  await settle();
  assert.equal(session.timelines.length, 3);
  session.timelines[2].answer("partial", events, firstRevision, false, null, { etag: '"tl-2"' });
  await settle();
  assert.equal(session.note().hidden, true);
  const appended = order(placed);
  assert.deepEqual(
    appended,
    [...original, "<img> First commit", "Last commit", "Some commits may be missing."],
    "late commits go after everything painted",
  );
  assert.deepEqual(placed.children.slice(0, painted.length), painted, "nothing painted moved");
  assert.equal(document.activeElement, focus);
  assert.ok(session.marks.includes("githubPull:timelineReady"));

  // Returning from Checks resumes the retained Conversation sibling slot with 0 rebuild,
  // keeping its painted DOM, description Markdown, and commit rows intact in place.
  window.location.pathname = "/pull/7/checks";
  session.handle.land({ tab: "checks" });
  window.location.pathname = "/pull/7";
  session.handle.land({ tab: "" });
  await settle();
  const retained = order(placed);
  assert.deepEqual(retained, appended);
  assert.equal(placed.children[0].querySelector(".metabrowser-kpress-host"), heldDescription);
  const [firstCommitRow, lastCommitRow] = placed.querySelectorAll(".github-pull-commit");
  assert.ok(firstCommitRow?.textContent.includes("committed 1d ago"));
  assert.doesNotMatch(lastCommitRow?.textContent ?? "", /committed/);
  const subjectLink = firstCommitRow?.querySelector(".github-pull-commit-subject");
  assert.equal(subjectLink?.getAttribute("href"), `/pull/7/commits/${firstCommit}`);
  const shaLink = firstCommitRow?.querySelector(".git-commit-sha");
  const destination = shaLink?.getAttribute("href");
  assert.equal(destination, `/pull/7/commits/${firstCommit}`);
  assert.equal(shaLink?.textContent, firstCommit.slice(0, 7));
  assert.equal(shaLink?.getAttribute("target"), null);
  assert.equal(shaLink?.getAttribute("rel"), null);
  // A commit with no author must never be misattributed to the PR opener.
  assert.equal(firstCommitRow?.querySelector(".github-pull-commit-actor"), null);
  session.frame();
  session.frame();
  assert.equal(session.timelines.length, 3, "a held projection is not read again");

  // The last published result is still shown if this exact record starts refreshing.
  session.replace({ ...fixture(), refreshing: true });
  session.timer(SLOW_POLL_MS);
  await settle();
  assert.deepEqual(order(placed), retained);
  assert.equal(session.timelines.length, 3);
  // A changed record keeps the rows it shows, and its same texts, until its own answers.
  session.replace({ ...fixture(), record_revision: nextRevision });
  session.timer(FAST_POLL_MS);
  await settle();
  assert.deepEqual(order(placed), retained);
  assert.equal(placed.children[0].querySelector(".metabrowser-kpress-host"), heldDescription);
  session.frame();
  session.frame();
  const replacement = session.timelines[3];
  assert.equal(replacement.request.record_revision, nextRevision);
  // A held response from the prior revision may still resolve after its abort.
  session.replace(fixture());
  session.timer(SLOW_POLL_MS);
  await settle();
  assert.equal(replacement.signal.aborted, true);
  replacement.answer("complete", [commit]);
  await settle();
  assert.deepEqual(order(placed), retained);
  session.frame();
  session.frame();
  const departing = session.timelines[4];
  assert.equal(departing.request.record_revision, firstRevision);
  // Its answer removes what it no longer has, and moves nothing else.
  departing.answer("complete", [commit]);
  await settle();
  assert.deepEqual(
    order(placed),
    retained.filter((part) => !["Last commit", "Some commits may be missing."].includes(part)),
  );
  assert.equal(session.refreshes.length, 1, "complete GET hit triggers zero POST refreshes");
  window.location.pathname = "/pull/7/files";
  session.handle.setTab("files");
  assert.equal(session.body().querySelector(".github-pull-commit"), null);
  session.handle.dispose();

  // A fresh Conversation paint with the timeline projection already held interleaves commits
  // among the cards in provider order (`discussion.fresh === true`).
  /** @type {string[]} */
  let interleaved = [];
  {
    const draftEnvelope = fixture();
    draftEnvelope.record.pull.draft = true;
    const freshInterleaved = mount(mountPullPage, draftEnvelope);
    await freshInterleaved.handle.ready;
    await settle();
    freshInterleaved.handle.activate();
    freshInterleaved.frame();
    freshInterleaved.frame();
    freshInterleaved.timelines[0].answer("partial", events, firstRevision, false, null, {
      etag: '"tl-fresh"',
    });
    await settle();
    freshInterleaved.replace(fixture());
    freshInterleaved.timer(SLOW_POLL_MS);
    await settle();
    interleaved = order(freshInterleaved.body());
    assert.deepEqual(interleaved.slice(0, 8), [
      "body",
      `issue_comment/${wideId}`,
      "<img> First commit",
      `review/${wideId}`,
      "Last commit",
      "review/3279967139",
      "review/15",
      "Some commits may be missing.",
    ]);
    freshInterleaved.handle.dispose();
  }

  // Enriching a commit's author/avatar on a later projection replaces the cached row cleanly.
  {
    const enriched = mount(mountPullPage, fixture());
    await enriched.handle.ready;
    await settle();
    enriched.handle.activate();
    enriched.frame();
    enriched.frame();
    enriched.timelines[0].answer("partial", [commit], firstRevision, true);
    await settle();
    assert.equal(enriched.body().querySelector(".github-pull-commit-actor"), null);
    enriched.frame();
    enriched.frame();
    enriched.refreshes[0].answer("started", "complete", [
      {
        ...commit,
        author: "coauthor",
        author_avatar_url: "https://avatars.githubusercontent.com/u/77?s=40",
      },
    ]);
    await settle();
    const actor = enriched.body().querySelector(".github-pull-commit-actor");
    assert.equal(actor?.getAttribute("data-tip-text"), "coauthor");
    assert.equal(
      actor?.querySelector(".actor-avatar-image")?.getAttribute("src"),
      "https://avatars.githubusercontent.com/u/77?s=40",
    );
    enriched.handle.dispose();
  }

  // A changed record keeps the rows it shows while its own timeline is on its way, and
  // retires them when that answers with nothing: they may name commits it no longer has.
  const superseded = mount(mountPullPage, fixture());
  await superseded.handle.ready;
  await settle();
  superseded.handle.activate();
  superseded.frame();
  superseded.frame();
  superseded.timelines[0].answer("complete", [commit]);
  await settle();
  assert.ok(superseded.body().querySelector(".github-pull-commit"));
  superseded.replace({ ...fixture(), record_revision: nextRevision });
  superseded.timer(SLOW_POLL_MS);
  await settle();
  assert.ok(superseded.body().querySelector(".github-pull-commit"), "kept while its read runs");
  superseded.frame();
  superseded.frame();
  assert.equal(superseded.timelines[1].request.record_revision, nextRevision);
  superseded.timelines[1].answer("unavailable", []);
  await settle();
  superseded.frame();
  superseded.frame();
  assert.equal(superseded.refreshes[0].request.record_revision, nextRevision);
  superseded.refreshes[0].answer("not_due", "unavailable", []);
  await settle();
  assert.equal(
    superseded.body().querySelector(".github-pull-commit"),
    null,
    "a record with no projection of its own shows no other record's commits",
  );
  assert.deepEqual(order(superseded.body()), original);
  superseded.handle.dispose();

  // A kept commit row tells its age again at each paint, as a kept card does: three hours on,
  // a refresh that adds a comment and a timeline that answers the same commit read it as of
  // now (review C5).
  {
    let clock = Date.parse("2026-09-16T18:00:00Z");
    const minutesAgo = (seconds) => ({
      label: `${Math.round((clock - seconds * 1000) / 60_000)} min`,
      className: "age",
    });
    const aged = mount(mountPullPage, fixture(), { formatAge: minutesAgo });
    await aged.handle.ready;
    await settle();
    aged.handle.activate();
    aged.frame();
    aged.frame();
    const recent = { ...commit, committed_at: "2026-09-16T17:50:00Z" };
    aged.timelines[0].answer("complete", [recent]);
    await settle();
    const commitAge = () =>
      aged.body().querySelector(".github-pull-commit")?.querySelector(".github-pull-age")
        ?.textContent;
    const atFirst = commitAge();
    clock += 180 * 60_000;
    const later = { ...fixture(), record_revision: nextRevision };
    later.record.issue_comments.push({
      ...later.record.issue_comments[0],
      id: 99,
      timeline_id: "99",
      body: "A later comment.",
    });
    aged.replace(later);
    aged.timer(SLOW_POLL_MS);
    await settle();
    aged.frame();
    aged.frame();
    aged.timelines.at(-1).answer("complete", [recent]);
    await settle();
    assert.deepEqual([atFirst, commitAge()], ["10 min", "190 min"], "a kept commit row's age");
    aged.handle.dispose();
  }

  // A stale page can show held commits via cache-only GET without putting a timeline
  // provider refresh ahead of metadata. A missed lookup waits until metadata settles.
  for (const outcome of ["hit", "miss", "late-miss", "replaced"]) {
    const stale = mount(mountPullPage, fixture("stale"));
    await stale.handle.ready;
    await settle();
    assert.equal(stale.timelines.length, 0, "a staged stale page reads no commits");
    stale.handle.activate();
    stale.frame();
    stale.frame();
    const [cached] = stale.timelines;
    assert.deepEqual(cached.request, { number: 7, record_revision: firstRevision });
    assert.equal(stale.refreshes.length, 0, "no POST while stale");
    assert.equal(stale.body().querySelector(".spinner"), null);
    if (outcome === "hit") {
      cached.answer("complete", [commit]);
      await settle();
      assert.ok(stale.body().querySelector(".github-pull-commit"));
    } else if (outcome === "miss") {
      cached.answer("unavailable", []);
      await settle();
      assert.deepEqual(order(stale.body()), original);
    }
    // A page opened by a click asks for its stale record's refresh at once.
    stale.timer(0);
    stale.frame();
    stale.frame();
    assert.equal(stale.timelines.length, 1);
    assert.equal(stale.refreshes.length, 0);
    stale.replace({ ...fixture("stale"), refreshing: true });
    stale.acknowledgeRefresh();
    await settle();
    stale.frame();
    stale.frame();
    assert.equal(stale.timelines.length, 1);
    assert.equal(stale.refreshes.length, 0);
    assert.equal(stale.body().querySelector(".spinner"), null);
    const settledRevision = outcome === "replaced" ? nextRevision : firstRevision;
    stale.replace({ ...fixture(), record_revision: settledRevision });
    stale.timer(FAST_POLL_MS);
    await settle();
    if (outcome === "late-miss") {
      assert.equal(stale.timelines.length, 1);
      cached.answer("unavailable", []);
      await settle();
    } else if (outcome === "replaced") {
      assert.equal(cached.signal.aborted, true);
      cached.answer("complete", [commit]);
      await settle();
      assert.equal(stale.body().querySelector(".github-pull-commit"), null);
    }
    stale.frame();
    stale.frame();
    if (outcome === "hit") {
      assert.equal(stale.timelines.length, 1);
      assert.equal(stale.refreshes.length, 0);
      assert.ok(stale.body().querySelector(".github-pull-commit"));
    } else if (outcome === "replaced") {
      // New revision checks cache GET first, then POST refresh on miss.
      assert.equal(stale.timelines.length, 2);
      assert.deepEqual(stale.timelines[1].request, { number: 7, record_revision: settledRevision });
      stale.timelines[1].answer("unavailable", []);
      await settle();
      stale.frame();
      stale.frame();
      assert.equal(stale.refreshes.length, 1);
      assert.deepEqual(stale.refreshes[0].request, { number: 7, record_revision: settledRevision });
      stale.refreshes[0].answer("not_due", "unavailable", [commit]);
      await settle();
      assert.deepEqual(order(stale.body()), original);
      stale.timer(SLOW_POLL_MS);
      await settle();
      stale.frame();
      stale.frame();
      assert.equal(stale.refreshes.length, 1, "the settled provider result is not requested again");
      assert.equal(stale.hasTimer(TIMELINE_RETRY_MS), false, "an unflagged failure never retries");
    } else {
      assert.equal(stale.refreshes.length, 1);
      assert.deepEqual(stale.refreshes[0].request, { number: 7, record_revision: settledRevision });
      stale.refreshes[0].answer("not_due", "unavailable", [commit]);
      await settle();
      assert.deepEqual(order(stale.body()), original);
      stale.timer(SLOW_POLL_MS);
      await settle();
      stale.frame();
      stale.frame();
      assert.equal(stale.refreshes.length, 1, "the settled provider result is not requested again");
      assert.equal(stale.hasTimer(TIMELINE_RETRY_MS), false, "an unflagged failure never retries");
    }
    stale.handle.dispose();
  }

  // Offline: cache-only GET runs, zero POST pull-timeline-refresh while offline, resumes on online.
  {
    const prevNavigator = globalThis.navigator;
    Object.defineProperty(globalThis, "navigator", {
      value: { onLine: false },
      configurable: true,
    });
    try {
      const offline = mount(mountPullPage, fixture());
      await offline.handle.ready;
      await settle();
      offline.handle.activate();
      offline.frame();
      offline.frame();
      assert.equal(offline.timelines.length, 1, "cache-only GET still runs offline");
      offline.timelines[0].answer("unavailable", []);
      await settle();
      offline.frame();
      offline.frame();
      assert.equal(offline.refreshes.length, 0, "zero POST pull-timeline-refresh while offline");
      Object.defineProperty(globalThis, "navigator", {
        value: { onLine: true },
        configurable: true,
      });
      offline.dispatch("online");
      await settle();
      offline.frame();
      offline.frame();
      assert.equal(offline.refreshes.length, 1, "resumes POST refresh on online");
      offline.refreshes[0].answer("not_due", "complete", [commit]);
      await settle();
      assert.ok(offline.body().querySelector(".github-pull-commit"));
      offline.handle.dispose();
    } finally {
      Object.defineProperty(globalThis, "navigator", {
        value: prevNavigator,
        configurable: true,
      });
    }
  }

  // The provider may flag one transient failure. The retry keeps partial output and
  // does not compete with metadata or leave its owning Conversation.
  for (const outcome of ["partial", "unavailable", "departed"]) {
    const transient = mount(mountPullPage, fixture());
    await transient.handle.ready;
    await settle();
    transient.handle.activate();
    transient.frame();
    transient.frame();
    transient.timelines[0].answer("unavailable", []);
    await settle();
    transient.frame();
    transient.frame();
    const firstAsk = transient.refreshes[0];
    firstAsk.answer(
      "not_due",
      outcome === "partial" ? "partial" : "unavailable",
      [commit],
      firstRevision,
      true,
    );
    await settle();
    assert.ok(transient.hasTimer(TIMELINE_RETRY_MS));
    assert.equal(transient.refreshes.length, 1);
    if (outcome === "departed") {
      window.location.pathname = "/pull/7/files";
      transient.handle.setTab("files");
      assert.equal(transient.hasTimer(TIMELINE_RETRY_MS), false);
      transient.handle.dispose();
      continue;
    }
    const commitLink = transient
      .body()
      .querySelector(".github-pull-commit")
      ?.querySelector("a[href]");
    if (outcome === "partial") {
      assert.ok(commitLink);
      document.activeElement = commitLink;
      transient.replace({ ...fixture(), refreshing: true });
      transient.timer(SLOW_POLL_MS);
      await settle();
      assert.equal(transient.refreshes.length, 1);
      assert.equal(
        transient.body().querySelector(".github-pull-commit")?.querySelector("a[href]"),
        commitLink,
      );
      transient.replace(fixture());
      transient.timer(FAST_POLL_MS);
      await settle();
    }
    transient.timer(TIMELINE_RETRY_MS);
    assert.equal(transient.refreshes.length, 2);
    assert.deepEqual(transient.refreshes[1].request, firstAsk.request);
    if (outcome === "partial") {
      assert.equal(
        transient.body().querySelector(".github-pull-commit")?.querySelector("a[href]"),
        commitLink,
      );
      transient.refreshes[1].answer("not_due", "complete", [
        { kind: "commit", oid: lastCommit, subject: "Recovered commit", committed_at: null },
        commit,
      ]);
      await settle();
      const rows = transient.body().querySelectorAll(".github-pull-commit");
      assert.equal(rows.length, 2);
      assert.equal(document.activeElement, commitLink);
      // The shown row stays where it is; the recovered one follows everything painted.
      assert.ok(rows[0].contains(commitLink));
      assert.match(rows[1].textContent, /Recovered commit/);
      assert.equal(
        transient.marks.filter((label) => label === "githubPull:timelineReady").length,
        1,
      );
    } else {
      transient.refreshes[1].answer("not_due", "unavailable", [], firstRevision, true);
      await settle();
    }
    assert.equal(transient.hasTimer(TIMELINE_RETRY_MS), false, "the retry budget is exhausted");
    transient.handle.dispose();
  }
  // A read the server's budget refused names how long to wait (`retry_after_s`): the page
  // asks again then, for as long as it is refused, and keeps the transient failure's one
  // retry for after it (review A4 of #737).
  {
    const waits = mount(mountPullPage, fixture());
    await waits.handle.ready;
    await settle();
    waits.handle.activate();
    waits.frame();
    waits.frame();
    waits.timelines[0].answer("unavailable", []);
    await settle();
    waits.frame();
    waits.frame();
    const refused = waits.refreshes[0];
    refused.answer("not_due", "unavailable", [], firstRevision, true, 60);
    await settle();
    assert.equal(waits.hasTimer(TIMELINE_RETRY_MS), false, "a held read is no transient failure");
    for (const asked of [2, 3]) {
      assert.ok(waits.hasTimer(60_000), "the page waits as long as the server said");
      waits.timer(60_000);
      assert.equal(waits.refreshes.length, asked);
      assert.deepEqual(waits.refreshes[asked - 1].request, refused.request);
      waits.refreshes[asked - 1].answer(
        "not_due",
        "unavailable",
        [],
        firstRevision,
        true,
        asked === 2 ? 60 : null,
      );
      await settle();
    }
    assert.equal(waits.hasTimer(60_000), false);
    waits.timer(TIMELINE_RETRY_MS);
    assert.equal(waits.refreshes.length, 4);
    waits.refreshes[3].answer("not_due", "complete", [commit]);
    await settle();
    assert.ok(waits.body().querySelector(".github-pull-commit"));
    assert.equal(waits.hasTimer(60_000) || waits.hasTimer(TIMELINE_RETRY_MS), false);
    waits.handle.dispose();
  }
  // The wait keeps its end. A page that paints while its refresh ask is on its way cancels
  // the waiting read, and asks again once that ask is answered for what is left of the
  // wait, not for the whole of it again (review B3 of #737).
  {
    const paints = mount(mountPullPage, fixture());
    await paints.handle.ready;
    await settle();
    paints.handle.activate();
    paints.frame();
    paints.frame();
    paints.timelines[0].answer("unavailable", []);
    await settle();
    paints.frame();
    paints.frame();
    const refused = paints.refreshes[0];
    refused.answer("not_due", "unavailable", [], firstRevision, true, 60);
    await settle();
    assert.ok(paints.hasTimer(60_000), "the page waits as long as the server said");
    now += 20_000;
    // The page's automatic refresh ask, left on its way.
    paints.timer(0);
    await settle();
    // Its poll answers while that ask is on its way, and the page paints.
    paints.timer(SLOW_POLL_MS);
    await settle();
    paints.frame();
    await settle();
    assert.equal(paints.hasTimer(60_000), false, "a refresh ask on its way holds the read");
    now += 5_000;
    paints.acknowledgeRefresh();
    await settle();
    paints.frame();
    await settle();
    assert.equal(paints.hasTimer(60_000), false, "the wait does not start again");
    assert.ok(paints.hasTimer(35_000), "the page waits what is left of it");
    assert.equal(paints.refreshes.length, 1);
    paints.timer(35_000);
    assert.equal(paints.refreshes.length, 2);
    assert.deepEqual(paints.refreshes[1].request, refused.request);
    paints.refreshes[1].answer("not_due", "complete", [commit]);
    await settle();
    assert.ok(paints.body().querySelector(".github-pull-commit"));
    paints.handle.dispose();
  }
  // The end is wall-clock time, so a clock that steps back while the page waits would
  // lengthen what is left by the step: the page waits no more than the server asked
  // (review D4 of #737).
  {
    const stepped = mount(mountPullPage, fixture());
    await stepped.handle.ready;
    await settle();
    stepped.handle.activate();
    stepped.frame();
    stepped.frame();
    stepped.timelines[0].answer("unavailable", []);
    await settle();
    stepped.frame();
    stepped.frame();
    stepped.refreshes[0].answer("not_due", "unavailable", [], firstRevision, true, 60);
    await settle();
    assert.ok(stepped.hasTimer(60_000));
    now -= 30_000;
    stepped.timer(0);
    await settle();
    stepped.timer(SLOW_POLL_MS);
    await settle();
    stepped.frame();
    await settle();
    stepped.acknowledgeRefresh();
    await settle();
    stepped.frame();
    await settle();
    assert.equal(stepped.hasTimer(90_000), false, "the step does not lengthen the wait");
    assert.ok(stepped.hasTimer(60_000), "the page waits what the server asked, no more");
    stepped.handle.dispose();
  }

  // Every review's heading is its author, "reviewed", and its age, and a chip after the age
  // only for a state the verb does not say (mb-novh).
  const stated = fixture();
  const approval = stated.record.reviews[1];
  for (const [id, state] of [
    [16, "CHANGES_REQUESTED"],
    [17, "DISMISSED"],
    [18, "ESCALATED"],
    [19, "constructor"],
  ]) {
    stated.record.reviews.push({ ...approval, id, state, body: `A ${state} review.` });
  }
  const states = mount(mountPullPage, stated);
  await states.handle.ready;
  await settle();
  states.frame();
  /** @type {Record<string, string>} */
  const reviewHeadings = {};
  for (const card of states.body().children) {
    if (!card.classes.has("github-pull-review")) {
      continue;
    }
    const head = card.querySelector(":scope > .github-pull-card-head");
    const chips = head.querySelectorAll(".github-pull-badge");
    for (const chip of chips) {
      assert.ok(chip.classes.has("file-header-badge"), "a review's chip is the shell's badge");
    }
    // The heading as read, each chip in brackets.
    const heading = head.children
      .map((part) =>
        typeof part === "string"
          ? part
          : part.classes.has("github-pull-badge")
            ? `[${part.textContent}]`
            : part.textContent,
      )
      .join("");
    const review = card.querySelector(":scope > .github-pull-text").getAttribute("data-part");
    reviewHeadings[review] = heading;
    const state = stated.record.reviews.find(
      (one) => `review/${one.timeline_id || one.id}` === review,
    )?.state;
    assert.deepEqual(
      chips.map((chip) => chip.getAttribute("data-state")),
      state === "COMMENTED" || state === "PENDING" ? [] : [state],
      `the chip of ${review} names its state, ${state}, for its ink`,
    );
  }
  assert.deepEqual(reviewHeadings, {
    [`review/${wideId}`]: "maintainer reviewed 1d ago",
    "review/16": "maintainer reviewed 1d ago [Changes requested]",
    "review/17": "maintainer reviewed 1d ago [Dismissed]",
    "review/18": "maintainer reviewed 1d ago [Escalated]",
    "review/19": "maintainer reviewed 1d ago [Constructor]",
    "review/3279967139": "maintainer reviewed 1d ago [Approved]",
    "review/15": "maintainer reviewed (pending)",
  });
  states.handle.dispose();

  // A4 defense-in-depth: if initial GET sees refreshing=true (without this tab having sent
  // POST pull-timeline-refresh) and the subsequent poll settles unavailable without retryable,
  // the client transitions once to POST pull-timeline-refresh instead of stranding.
  {
    const fallback = mount(mountPullPage, fixture());
    await fallback.handle.ready;
    await settle();
    fallback.handle.activate();
    fallback.frame();
    fallback.frame();
    assert.equal(fallback.timelines.length, 1);
    fallback.timelines[0].answer("unavailable", [], firstRevision, false, null, {
      refreshing: true,
      etag: '"fb-1"',
    });
    await settle();
    assert.equal(fallback.refreshes.length, 0, "enters polling while server reports refreshing");
    fallback.timer(1000);
    await settle();
    assert.equal(fallback.timelines.length, 2);
    fallback.timelines[1].answer("unavailable", [], firstRevision, false, null, {
      refreshing: false,
      etag: '"fb-2"',
    });
    await settle();
    fallback.frame();
    fallback.frame();
    assert.equal(
      fallback.refreshes.length,
      1,
      "poll settling unavailable with !refreshRequested triggers one POST refresh",
    );
    fallback.refreshes[0].answer("not_due", "unavailable", [], firstRevision, false);
    await settle();
    fallback.handle.dispose();
  }

  Date.now = realNow;
  return {
    interleaved: interleaved.slice(0, 8),
    appended: appended.slice(original.length),
    destination,
    heldMarkdownAndFocus: true,
    lateCommitsMoveNothing: true,
    staleCacheHitBeforeMetadata: true,
    staleCacheMissWaited: true,
    supersededReadAborted: true,
    departedReadAborted: true,
    unavailableKeepsDiscussion: true,
    transientRetryIsBoundedAndKeepsPartial: true,
    supersededRowsRetired: true,
    keptCommitRowsRetellAges: true,
    reviewHeadings,
  };
}

run()
  .then((result) => process.stdout.write(`${JSON.stringify(result, null, 2)}\n`))
  .catch((error) => {
    process.stderr.write(`${error.stack}\n`);
    process.exitCode = 1;
  });
