const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Exact production controller, recorded catalog rows, virtual time, and held batch receipts.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const raw = require("../fixtures/github-pulls-panel-responses.json").open_current.body;
const rows = raw.rows.slice(0, 24).map(JSON.parse);
// The rows a shown list's view holds at the top: 18, as Chromium painted the recorded
// catalog in a 1280 by 900 window (2026-12-25).
const VIEW_ROWS = 18;
const settle = async () => {
  for (let n = 0; n < 12; n++) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
async function run() {
  const { createPullsController, PEEK_MS } = await import(
    pathToFileURL(
      path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github/pulls-panel.js"),
    ).href
  ).then(withOperationalRequests);
  function rig({
    shown = false,
    busyUntil = 0,
    failure = null,
    cold = false,
    // How long a cold catalog's first read takes once an ask starts it.
    firstReadMs = 1000,
    refreshing = false,
    inventory = rows,
    resetAt = null,
    delayedRefresh = false,
    unownedUntil = 0,
    failedCatalogReads = 0,
    partialReceipts = 0,
    failedPrepareReads = 0,
    notGithub = false,
    unavailableUntil = 0,
    unavailableNumber = rows[0].number,
    holdReceipt = null,
    failedRefreshReads = 0,
    trackOwnership = false,
    holdFirstCore = false,
    // Server time a demand takes, which its request's abort ends early; Infinity never answers.
    prepareLatency = () => 0,
    // A demand naming this row fails every time, as a request that timed out does.
    failingNumber = null,
    // Whether a demand fails as a timed-out request does, by its body and the time.
    fails = () => false,
    // Whether to hold an answer the server already gave until the request is aborted.
    holdAnswer = null,
    // Every demand before this time is answered `held` with this failure, as a walk held
    // for the share or the catalog's backfill is.
    heldFailure = undefined,
    heldUntil = 0,
    // The failure a demand is answered `held` with, by its body and the time; undefined
    // answers it as ever. A held lane's batches are, as the share holds background work.
    heldWhen = () => undefined,
  } = {}) {
    let now = 0,
      online = true,
      visible = true,
      serial = 0;
    /** Every demand sent, when, and when its request was aborted. */
    const prepares = [];
    /** Answers held after the server gave them, and when their request was aborted. */
    const heldAnswers = [];
    const timers = new Map(),
      requests = [],
      batches = [],
      attempts = [],
      cached = new Set(),
      jobs = new Map();
    let releaseRefresh = null;
    let serverOwner = null;
    let nextCoverage = null;
    let finishRelease = null;
    let finishReceipt = null;
    let heldCore = null;
    let catalogSource = raw.source;
    let catalogReader = raw.reader;
    const releases = [];
    const revoked = [];
    let currentFailure = failure;
    let catalogGeneration = raw.generation;
    let catalogReadyAt = cold ? Infinity : 0;
    // The rows in view, as the scenario last put them there with `prepareVisible`; null is
    // the top of the list, before the scenario names any.
    let viewport = null;
    let sampleTimer = null;
    // The list's envelope as `list_envelope` builds it before the catalog lists anything:
    // `pending` while its first read runs, `absent` before any, with no generation.
    const unlisted = () => ({
      ...raw,
      state: catalogReadyAt === Infinity ? "absent" : "pending",
      reason: catalogReadyAt === Infinity ? "not_cached" : null,
      refreshing: catalogReadyAt !== Infinity,
      generation: null,
      rows: [],
      fetched: 0,
      total: null,
      next_after: null,
      complete: false,
      last_refresh: null,
    });
    // The window of list *name* after *after*, as a listed catalog answers it.
    const listed = (name, limit, after) => {
      const available = inventory.filter(
        (row) => row.number < after && (name === "all" || row.state === name),
      );
      const window = available.slice(0, limit);
      return {
        ...raw,
        source: catalogSource,
        reader: catalogReader,
        state: "current",
        refreshing,
        complete: !refreshing,
        generation: catalogGeneration,
        list: name,
        total: inventory.length,
        fetched: inventory.length,
        next_after: available.length > limit && window.length > 0 ? window.at(-1).number : null,
        rows: window,
      };
    };
    const deps = {
      request: async (method, route, options) => {
        requests.push({ method, route, body: options.body });
        if (route.endsWith("pull-cores-prepare")) {
          const body = options.body;
          if (body.numbers.length > 0) {
            const sent = {
              at: now,
              lane: body.lane,
              state: body.state,
              numbers: body.numbers,
              aborted: null,
            };
            prepares.push(sent);
            if (body.numbers.includes(failingNumber) || fails(body, now)) {
              sent.failed = true;
              throw new DOMException("The operation timed out.", "TimeoutError");
            }
            const latency = prepareLatency(body);
            if (latency > 0) {
              await new Promise((resolve, reject) => {
                const id = latency === Infinity ? null : ++serial;
                if (id !== null) {
                  timers.set(id, { fn: resolve, at: now + latency, delay: latency });
                }
                options.signal?.addEventListener(
                  "abort",
                  () => {
                    timers.delete(id);
                    sent.aborted = now;
                    reject(new DOMException("The operation was aborted.", "AbortError"));
                  },
                  { once: true },
                );
              });
            }
          }
          if (body.numbers.length === 0) {
            if (trackOwnership) {
              releases.push(body.window.id);
              await new Promise((resolve) => {
                finishRelease = resolve;
              });
              if (serverOwner !== body.window.id) {
                return { status: 200, body: { preparation: "not_owner" } };
              }
              serverOwner = null;
              if (heldCore?.owner === body.window.id) {
                heldCore.cancelled = true;
                jobs.delete(heldCore.key);
              }
            }
            return { status: 200, body: { preparation: "released" } };
          }
          if (heldFailure !== undefined && now < heldUntil) {
            return { status: 200, body: { preparation: "held", failure: heldFailure } };
          }
          const heldBy = heldWhen(body, now);
          if (heldBy !== undefined) {
            return { status: 200, body: { preparation: "held", failure: heldBy } };
          }
          if (heldCore?.owner === body.window.id && !heldCore.cancelled) {
            return { status: 202, body: { preparation: "joined" } };
          }
          if (failedPrepareReads > 0) {
            failedPrepareReads -= 1;
            throw new Error("one transient preparation failure");
          }
          if (
            body.window.generation !== catalogGeneration ||
            body.numbers.some(
              (number) =>
                !inventory.some(
                  (row) =>
                    row.number === number && (body.state === "all" || row.state === body.state),
                ),
            )
          ) {
            return { status: 200, body: { preparation: "not_owner" } };
          }
          if (nextCoverage !== null) {
            const preparation = nextCoverage;
            nextCoverage = null;
            const ready = preparation === "ready" ? body.numbers : body.numbers.slice(0, -1);
            for (const number of ready) {
              cached.add(number);
            }
            // Like the backend's cache-only ready/lease-held partial paths:
            // availability changes, but the previous server token stays owned.
            return {
              status: 200,
              body: {
                preparation,
                ready_numbers: ready,
                skipped_numbers: [],
                ...(preparation === "partial"
                  ? {
                      retry_numbers: body.numbers.slice(-1),
                      retry_at: new Date(65000).toISOString(),
                    }
                  : {}),
              },
            };
          }
          if (now < unownedUntil) {
            revoked.push(now);
            return { status: 200, body: { preparation: "not_owner" } };
          }
          if (partialReceipts > 0) {
            partialReceipts -= 1;
            return {
              status: 200,
              body: { preparation: "ready", ready_numbers: [], skipped_numbers: [] },
            };
          }
          attempts.push({ at: now, numbers: body.numbers, generation: body.window.generation });
          if (now < busyUntil) {
            return { status: 200, body: { preparation: "busy" } };
          }
          if (resetAt !== null && now >= resetAt) {
            currentFailure = null;
          }
          if (currentFailure) {
            return {
              status: 200,
              body: {
                preparation: "failed",
                failure: {
                  outcome: currentFailure,
                  message: null,
                  reset_at: resetAt === null ? null : new Date(resetAt).toISOString(),
                },
              },
            };
          }
          const retryNumbers = body.numbers.filter(
            (number) => number === unavailableNumber && now < unavailableUntil,
          );
          const readyNumbers = body.numbers.filter((number) => !retryNumbers.includes(number));
          const receipt = () =>
            retryNumbers.length > 0
              ? {
                  preparation: "partial",
                  ready_numbers: readyNumbers,
                  skipped_numbers: [],
                  retry_numbers: retryNumbers,
                  retry_at: new Date(unavailableUntil).toISOString(),
                }
              : { preparation: "ready", ready_numbers: body.numbers, skipped_numbers: [] };
          const missing = readyNumbers.filter((number) => !cached.has(number));
          const key = missing.join(",");
          if (missing.length === 0) {
            return {
              status: 200,
              body: receipt(),
            };
          }
          if (!jobs.has(key)) {
            if (trackOwnership) {
              serverOwner = body.window.id;
            }
            batches.push(missing);
            jobs.set(key, now + 1000);
            if (holdFirstCore) {
              holdFirstCore = false;
              heldCore = {
                owner: body.window.id,
                key,
                source: catalogSource,
                reader: catalogReader,
                epoch: catalogGeneration.split(":")[0],
                rows: missing.map((number) => inventory.find((row) => row.number === number)),
                cancelled: false,
              };
              jobs.set(key, Infinity);
            }
          }
          if (now < jobs.get(key)) {
            return { status: 202, body: { preparation: "joined" } };
          }
          for (const number of readyNumbers) {
            cached.add(number);
          }
          return {
            status: 200,
            body: receipt(),
          };
        }
        if (route.endsWith("pulls-refresh")) {
          if (failedRefreshReads > 0) {
            failedRefreshReads -= 1;
            throw new Error("one transient refresh failure");
          }
          if (delayedRefresh) {
            await new Promise((resolve) => {
              releaseRefresh = resolve;
            });
          }
          // As `pulls_refresh_handler` answers. Before the catalog lists anything, the first
          // ask starts its first read and a later one joins it. Over a listed catalog, an ask
          // joins the job running or finds nothing due, and its envelope is the list's as
          // `GET pulls` with `limit=0` reads it: its generation and totals, and no rows.
          if (notGithub) {
            return {
              status: 409,
              body: { error: "this server serves no GitHub repository", code: "not_github" },
            };
          }
          let refresh = refreshing ? "joined" : "not_due";
          if (now < catalogReadyAt) {
            refresh = catalogReadyAt === Infinity ? "started" : "joined";
          }
          if (refresh === "started") {
            catalogReadyAt = now + firstReadMs;
          }
          const state = options.body.state;
          return {
            status: refresh === "not_due" ? 200 : 202,
            body: {
              refresh,
              pulls: now < catalogReadyAt ? unlisted() : listed(state, 0, Infinity),
              status_route: `/api/plugin/github/pulls?state=${state}&limit=0`,
              status_scan: "not_due",
              status_scan_at: null,
            },
          };
        }
        assert.equal(method, "GET", "warming never asks for Git, comparisons, files, or details");
        if (notGithub) {
          return {
            status: 200,
            etag: null,
            body: { ...raw, state: "absent", reason: "not_github", rows: [], generation: null },
          };
        }
        if (now < catalogReadyAt) {
          return { status: 200, etag: null, body: unlisted() };
        }
        const q = new URL(route, "http://example").searchParams;
        if (q.get("state") === "all" && failedCatalogReads > 0) {
          failedCatalogReads -= 1;
          throw new Error("one transient local read failure");
        }
        return {
          status: 200,
          etag: null,
          body: listed(q.get("state"), Number(q.get("limit")), Number(q.get("after")) || Infinity),
        };
      },
      schedule(fn, delay) {
        const id = ++serial;
        timers.set(id, { fn, at: now + delay, delay });
        return id;
      },
      cancel: (id) => timers.delete(id),
      now: () => now,
      isVisible: () => visible,
      isOnline: () => online,
      formatCount: (count) => count.toLocaleString("en-US"),
      // After each paint the view reads which painted rows are in view and asks for them
      // (`queueCoreSample` in pulls-panel.js): PEEK_MS after the frame that follows the
      // paint, whose own few milliseconds this leaves out, superseding a read still
      // waiting, and only while the tab is shown and the page visible. Until the scenario
      // scrolls, the rows in view are the top VIEW_ROWS of what was painted.
      render(model) {
        if (!shown) {
          return;
        }
        timers.delete(sampleTimer);
        const painted = model.rows.map((row) => row.number);
        sampleTimer = ++serial;
        timers.set(sampleTimer, {
          at: now + PEEK_MS,
          delay: PEEK_MS,
          fn() {
            sampleTimer = null;
            if (visible) {
              controller.prepareVisible(
                viewport === null
                  ? painted.slice(0, VIEW_ROWS)
                  : painted.filter((number) => viewport.includes(number)),
              );
            }
          },
        });
      },
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged() {},
    };
    const request = deps.request;
    deps.request = async (method, route, options) => {
      const response = await request(method, route, options);
      if (route.endsWith("pull-cores-prepare") && holdAnswer?.(options.body, response)) {
        const kept = { at: now, body: options.body, aborted: null };
        heldAnswers.push(kept);
        await new Promise((_resolve, reject) => {
          options.signal?.addEventListener(
            "abort",
            () => {
              kept.aborted = now;
              reject(new DOMException("The operation was aborted.", "AbortError"));
            },
            { once: true },
          );
        });
      }
      const held = holdReceipt?.(options.body, response);
      if (held) {
        holdReceipt = null;
        await new Promise((resolve) => {
          finishReceipt = resolve;
        });
        return held;
      }
      return response;
    };
    const controller = createPullsController(deps);
    return {
      // A scenario's `prepareVisible` is the reader scrolling those rows into view.
      controller: {
        ...controller,
        prepareVisible(numbers) {
          viewport = numbers.slice();
          controller.prepareVisible(numbers);
        },
      },
      requests,
      prepares,
      heldAnswers,
      batches,
      attempts,
      cached,
      timers,
      revoked,
      releases,
      receiptHeld: () => finishReceipt !== null,
      finishReceipt() {
        assert.equal(typeof finishReceipt, "function");
        finishReceipt();
        finishReceipt = null;
      },
      owner: () => serverOwner,
      releasePending: () => finishRelease !== null,
      finishCore() {
        assert(heldCore !== null, "a provider reply is held");
        if (
          !heldCore.cancelled &&
          serverOwner === heldCore.owner &&
          heldCore.source === catalogSource &&
          heldCore.reader === catalogReader &&
          heldCore.epoch === catalogGeneration.split(":")[0]
        ) {
          for (const row of heldCore.rows) {
            if (inventory.some((current) => JSON.stringify(current) === JSON.stringify(row))) {
              cached.add(row.number);
            }
          }
        }
        jobs.delete(heldCore.key);
        heldCore = null;
      },
      changeIdentity(kind) {
        if (kind === "source") {
          catalogSource = "https://github.com/octo/other";
        }
        if (kind === "reader") {
          catalogReader = "gh:other-reader";
        }
        if (kind === "epoch") {
          catalogGeneration = "other-epoch:0";
        }
        controller.onFocus();
      },
      settleNextCoverage(preparation) {
        nextCoverage = preparation;
        // The old producer settles without its client polling the terminal reply.
        for (const batch of batches) {
          for (const number of batch) {
            cached.add(number);
          }
        }
      },
      finishRelease() {
        assert.equal(typeof finishRelease, "function");
        finishRelease();
        finishRelease = null;
      },
      releaseRefresh() {
        assert.equal(typeof releaseRefresh, "function");
        releaseRefresh();
      },
      deferVisible(until) {
        unavailableUntil = until;
        cached.delete(rows[0].number);
        jobs.clear();
        controller.prepareVisible([]);
        controller.prepareVisible(rows.map((row) => row.number));
      },
      revise(replacement, dirty = []) {
        inventory = replacement;
        catalogGeneration = `${catalogGeneration.split(":")[0]}:42`;
        for (const number of dirty) {
          cached.delete(number);
        }
      },
      async start() {
        await controller.start({ shown, refreshAhead: true });
        await settle();
      },
      async next() {
        const next = [...timers].sort((a, b) => a[1].at - b[1].at)[0];
        if (!next) {
          return false;
        }
        timers.delete(next[0]);
        now = next[1].at;
        next[1].fn();
        await settle();
        return true;
      },
      async until(done, limit = 120) {
        for (let n = 0; n < limit && !done(); n++) {
          assert(await this.next(), "pending warming has a wakeup");
        }
        assert(done());
      },
      offline() {
        online = false;
        controller.onOffline();
      },
      reconnect() {
        online = true;
        currentFailure = null;
        controller.onOnline();
      },
      hide() {
        visible = false;
        controller.onVisibilityChange();
      },
      show() {
        visible = true;
        controller.onVisibilityChange();
      },
      changeEpoch(replacement = inventory) {
        inventory = replacement;
        catalogGeneration = "replacement-epoch:0";
        cached.clear();
        jobs.clear();
        controller.onFocus();
      },
      now: () => now,
      listedAt: () => catalogReadyAt,
    };
  }
  let settledOwnershipReleases = 0;
  for (const [coverage, exit] of [
    ["partial", "hide"],
    ["partial", "dispose"],
    ["ready", "hide"],
  ]) {
    const ownership = rig({ shown: true, trackOwnership: true });
    await ownership.start();
    ownership.controller.prepareVisible(rows.slice(0, 8).map((row) => row.number));
    await settle();
    const previous = ownership.owner();
    assert(previous !== null, "a 202 producer owns the first token");
    ownership.settleNextCoverage(coverage);
    ownership.controller.prepareVisible(rows.slice(8, 16).map((row) => row.number));
    await settle();
    assert.deepEqual(
      ownership.releases,
      [previous],
      "settled coverage releases the actual old owner",
    );
    const admissions = () =>
      ownership.requests.filter(
        (request) =>
          request.route.endsWith("pull-cores-prepare") && request.body.numbers.length > 0,
      );
    ownership.controller.prepareVisible(rows.slice(16, 24).map((row) => row.number));
    await settle();
    assert.equal(admissions().length, 2, "the pending release serializes later cohort admission");
    if (exit === "hide") {
      ownership.controller.setShown(false);
    } else {
      ownership.controller.dispose();
    }
    await settle();
    assert.equal(admissions().length, 2, "hide or disposal cannot overtake the pending release");
    ownership.finishRelease();
    await settle();
    assert.equal(ownership.owner(), null);
    assert.deepEqual(
      ownership.releases,
      [previous],
      "the coverage-only token is never released as owner",
    );
    ownership.controller.dispose();
    settledOwnershipReleases += 1;
  }

  const startup = rig();
  await startup.start();
  assert.equal(startup.attempts.length, 0, "startup catalog paint precedes speculative work");
  await startup.until(() => startup.cached.size === rows.length);
  await startup.until(() => startup.timers.size === 0);
  assert.deepEqual(
    startup.batches.map((batch) => batch.length),
    [8, 8, 8],
  );
  assert.equal(
    startup.requests.some((r) => r.route.includes("/pull?")),
    false,
  );
  // Read ahead, the hidden tab also asks the lane once for its first rows' changed files.
  assert.equal(
    startup.requests.filter((r) => r.route.endsWith("pulls-prefetch")).length,
    1,
    "the tab's first rows' lists are asked for once",
  );
  const settledRequests = startup.requests.length;
  assert.equal(startup.timers.size, 0, "one completed hidden pass is not a perpetual watch");
  startup.changeEpoch();
  await settle();
  await startup.until(() => startup.cached.size === rows.length);
  assert.equal(startup.batches.length, 6, "catalog epoch replacement restarts the completed pass");
  startup.controller.dispose();

  const earlyEpoch = rig();
  await earlyEpoch.start();
  await earlyEpoch.next();
  assert.equal(earlyEpoch.batches.length, 1, "the first default-filter cohort is still priming");
  assert.equal(earlyEpoch.cached.size, 0);
  const replacementRows = rows.map((row, at) => ({ ...row, number: 60 - at }));
  earlyEpoch.changeEpoch(replacementRows);
  await settle();
  await earlyEpoch.until(() => earlyEpoch.cached.size === rows.length);
  assert.deepEqual(
    [...earlyEpoch.cached],
    replacementRows.map((row) => row.number),
  );
  assert.equal(earlyEpoch.batches.length, 4, "new identity replaces the unfinished prime cohort");
  earlyEpoch.controller.dispose();

  let retainedPrefixCohorts = 0;
  for (const change of ["unchanged", "changed", "removed"]) {
    const prefix = rig({ trackOwnership: true, holdFirstCore: true });
    await prefix.start();
    await prefix.next();
    const owner = prefix.owner();
    assert(owner !== null);
    const replacement = rows.flatMap((row, index) =>
      index !== 0 || change === "unchanged"
        ? [row]
        : change === "removed"
          ? []
          : [{ ...row, title: "Updated while the first cohort is held" }],
    );
    prefix.revise(replacement);
    prefix.controller.onFocus();
    await settle();
    assert.deepEqual(prefix.releases, [], "a same-identity prefix cannot cancel admitted work");
    prefix.finishCore();
    await prefix.until(() => prefix.releases.length === 1);
    assert.equal(prefix.releases[0], prefix.owner(), "settlement releases the actual owner");
    if (change === "unchanged") {
      assert.deepEqual(prefix.releases, [owner], "unchanged coverage retains the original owner");
    }
    prefix.finishRelease();
    await settle();
    // Every later cohort also serializes its exact-owner release.
    for (let turns = 0; turns < 80 && prefix.cached.size < replacement.length; turns++) {
      if (prefix.releasePending()) {
        prefix.finishRelease();
        await settle();
      } else {
        await prefix.next();
      }
    }
    assert.equal(prefix.cached.size, replacement.length);
    assert.equal(prefix.cached.has(rows[0].number), change !== "removed");
    assert.deepEqual(
      prefix.batches[0],
      rows.slice(0, 8).map((row) => row.number),
    );
    assert.equal(
      prefix.batches
        .slice(1)
        .flat()
        .filter((number) => number === rows[0].number).length,
      change === "changed" ? 1 : 0,
      "only a changed first member needs another provider attempt",
    );
    if (prefix.releasePending()) {
      prefix.finishRelease();
    }
    prefix.controller.dispose();
    await settle();
    retainedPrefixCohorts += 1;
  }

  let revokedPrefixOwners = 0;
  for (const change of ["source", "reader", "epoch", "dispose"]) {
    const revoked = rig({ trackOwnership: true, holdFirstCore: true });
    await revoked.start();
    await revoked.next();
    const owner = revoked.owner();
    if (change === "dispose") {
      revoked.controller.dispose();
    } else {
      revoked.changeIdentity(change);
    }
    await settle();
    assert.deepEqual(revoked.releases, [owner], "real ownership loss releases the old producer");
    revoked.finishRelease();
    await settle();
    revoked.finishCore();
    assert.equal(revoked.cached.size, 0, "a revoked provider reply cannot become cached coverage");
    revoked.controller.dispose();
    await settle();
    revokedPrefixOwners += 1;
  }

  const latePassReceipts = ["ready", "partial", "failed", "busy", "not_owner", "invalid"];
  for (const preparation of latePassReceipts) {
    const inventory = Array.from({ length: 600 }, (_, index) => ({
      ...rows[0],
      number: 1000 - index,
    }));
    const retryAt = 1000000000;
    const late = rig({
      inventory,
      unavailableNumber: 433,
      unavailableUntil: preparation === "partial" ? retryAt : 0,
      holdReceipt(body, response) {
        if (
          body?.state !== "all" ||
          !body.numbers.includes(440) ||
          response.body?.preparation !== (preparation === "partial" ? "partial" : "ready")
        ) {
          return null;
        }
        if (preparation === "ready" || preparation === "partial") {
          return response;
        }
        return {
          status: 200,
          body:
            preparation === "invalid"
              ? { preparation: "ready", ready_numbers: [], skipped_numbers: [] }
              : { preparation, failure: { outcome: "not_logged_in" } },
        };
      },
    });
    await late.start();
    await late.until(() => late.receiptHeld(), 2000);
    assert(late.cached.has(460), "the revised member was covered before the held receipt");
    late.revise(
      inventory.map((row) =>
        row.number === 460 ? { ...row, title: "Changed beyond the held 500-row prefix" } : row,
      ),
      [460],
    );
    late.controller.onFocus();
    await settle();
    assert.equal(late.cached.has(460), false);
    late.finishReceipt();
    await settle();
    await late.until(
      () => late.cached.has(460) || [...late.timers.values()].every((timer) => timer.at >= retryAt),
      2000,
    );
    assert(late.cached.has(460), `old ${preparation} cannot skip or pause the replacement pass`);
    assert(
      late.attempts.some(
        (attempt) => attempt.numbers.includes(460) && attempt.generation.endsWith(":42"),
      ),
      "the changed member is attempted under the replacement generation",
    );
    await late.until(() => late.cached.size === inventory.length, 2000);
    await late.until(() => late.timers.size === 0, 2000);
    late.controller.dispose();
  }

  const recentClosed = rows.slice(0, 12).map((row, at) => ({
    ...row,
    number: 200 - at,
    state: "closed",
  }));
  const ordered = rig({ inventory: [...recentClosed, ...rows] });
  await ordered.start();
  await ordered.until(() => ordered.cached.size === recentClosed.length + rows.length);
  assert.deepEqual(
    ordered.batches.slice(0, 3).flat(),
    rows.map((row) => row.number),
    "the default Open page is primed before newer Closed rows in All",
  );
  assert.deepEqual(
    ordered.batches.slice(3).flat(),
    recentClosed.map((row) => row.number),
  );
  ordered.controller.dispose();

  const viewport = rig({ shown: true, busyUntil: 5000 });
  await viewport.start();
  viewport.controller.prepareVisible(rows.map((row) => row.number));
  await settle();
  await viewport.until(() => viewport.cached.size === rows.length);
  assert.deepEqual(
    viewport.batches.flat(),
    rows.map((row) => row.number),
    "all viewport rows cross the batch boundary",
  );
  assert.deepEqual(
    viewport.attempts.slice(0, 4).map((a) => a.at),
    [0, 1000, 3000, 7000],
  );
  const readyAt = viewport.now();
  viewport.controller.prepareVisible(rows.slice(12).map((row) => row.number));
  await settle();
  await viewport.next();
  assert.equal(
    viewport.batches.length,
    3,
    "scrolling to a later prepared cohort uses durable metadata",
  );
  viewport.controller.dispose();

  const watched = rig({ shown: true, refreshing: true });
  await watched.start();
  await watched.until(() => watched.cached.size === rows.length);
  assert(
    watched.now() < 10000,
    "a continuous fast catalog watch cannot debounce the queue forever",
  );
  watched.controller.dispose();

  const longBusy = rig({ shown: true, busyUntil: 65000 });
  await longBusy.start();
  longBusy.controller.prepareVisible(rows.map((row) => row.number));
  await settle();
  await longBusy.until(() => longBusy.cached.size === rows.length);
  const recoveredAt = longBusy.attempts.find((attempt) => attempt.at >= 65000).at;
  assert(recoveredAt > 60000, "current demand survives a whole freshness window of unrelated work");
  assert.deepEqual(
    longBusy.batches.flat(),
    rows.map((row) => row.number),
  );
  longBusy.controller.dispose();

  const cold = rig({ cold: true });
  await cold.start();
  await cold.until(() => cold.cached.size === rows.length);
  assert.equal(
    cold.requests.filter((request) => request.route.endsWith("pulls-refresh")).length,
    1,
  );
  cold.controller.dispose();

  const coldRace = rig({ cold: true, delayedRefresh: true });
  await coldRace.start();
  await coldRace.next();
  await coldRace.next();
  assert(coldRace.timers.size > 0, "absent catalog stays unfinished while refresh is in flight");
  coldRace.releaseRefresh();
  await settle();
  await coldRace.until(() => coldRace.cached.size === rows.length);
  await coldRace.until(() => coldRace.timers.size === 0);
  coldRace.controller.dispose();

  const coldRefreshFailure = rig({ cold: true, failedRefreshReads: 1 });
  await coldRefreshFailure.start();
  await coldRefreshFailure.until(() => coldRefreshFailure.cached.size === rows.length);
  await coldRefreshFailure.until(() => coldRefreshFailure.timers.size === 0);
  assert.equal(
    coldRefreshFailure.requests.filter((request) => request.route.endsWith("pulls-refresh")).length,
    2,
    "a hidden retry recovers the failed initial refresh through normal freshness admission",
  );
  coldRefreshFailure.controller.dispose();

  const closedRows = rows.map((row) => ({ ...row, state: "closed" }));
  const revised = rig({ inventory: closedRows });
  await revised.start();
  await revised.until(() => revised.cached.size === 8);
  const added = { ...closedRows[0], number: 200, title: "New pull" };
  revised.revise([added, ...closedRows], [closedRows[0].number]);
  await revised.until(() => revised.cached.size === rows.length + 1);
  await revised.until(() => revised.timers.size === 0);
  assert(revised.cached.has(added.number), "same-epoch leading additions are revisited");
  assert(
    revised.cached.has(closedRows[0].number),
    "changed already-traversed rows are revalidated",
  );
  revised.controller.dispose();

  for (const shown of [false, true]) {
    const revoked = rig({ shown, unownedUntil: 65000 });
    await revoked.start();
    await revoked.until(() => revoked.cached.size === rows.length);
    assert(revoked.revoked.length < 10, "unchanged not_owner demand backs off across both lanes");
    assert(revoked.now() >= 65000);
    assert(revoked.revoked.at(-1) - revoked.revoked.at(-2) >= 16000);
    revoked.controller.dispose();
  }

  const partialCohort = rig({ unavailableUntil: 65000 });
  await partialCohort.start();
  await partialCohort.until(() => partialCohort.cached.size === rows.length - 1);
  assert(partialCohort.now() < 65000, "one unavailable member never blocks later cohorts");
  assert(!partialCohort.cached.has(rows[0].number));
  await partialCohort.until(() =>
    [...partialCohort.timers.values()].some((timer) => timer.at >= 65000),
  );
  await partialCohort.until(() => partialCohort.cached.size === rows.length);
  await partialCohort.until(() => partialCohort.timers.size === 0);
  assert(
    partialCohort.batches.at(-1).length === 1,
    "deferred retry asks only for the uncached member",
  );
  partialCohort.controller.dispose();

  const laterVisible = rig();
  await laterVisible.start();
  await laterVisible.until(() => laterVisible.cached.size === rows.length);
  await laterVisible.until(() => laterVisible.timers.size === 0);
  laterVisible.controller.setShown(true);
  await settle();
  laterVisible.deferVisible(65000);
  await settle();
  assert.equal(laterVisible.cached.size, rows.length - 1);
  await laterVisible.until(() => laterVisible.cached.size === rows.length);
  assert(
    laterVisible.now() >= 65000,
    "partial visible demand survives a previously completed pass",
  );
  laterVisible.controller.setShown(false);
  await laterVisible.until(() => laterVisible.timers.size === 0);
  laterVisible.controller.dispose();

  const transient = rig({ inventory: closedRows, failedCatalogReads: 1 });
  await transient.start();
  await transient.until(() => transient.cached.size === rows.length);
  await transient.until(() => transient.timers.size === 0);
  transient.controller.dispose();

  const transientPrepare = rig({ failedPrepareReads: 1 });
  await transientPrepare.start();
  await transientPrepare.until(() => transientPrepare.cached.size === rows.length);
  await transientPrepare.until(() => transientPrepare.timers.size === 0);
  transientPrepare.controller.dispose();

  const unavailable = rig({ notGithub: true });
  await unavailable.start();
  await unavailable.next();
  assert.equal(unavailable.timers.size, 0, "an unrefreshable source never starts a retry loop");
  assert.equal(unavailable.requests.length, 1);
  unavailable.controller.dispose();

  const partial = rig({ partialReceipts: 2 });
  await partial.start();
  await partial.until(() => partial.cached.size === rows.length);
  await partial.until(() => partial.timers.size === 0);
  partial.controller.dispose();

  const reconnect = rig();
  await reconnect.start();
  await reconnect.until(() => reconnect.cached.size === 8);
  const completed = reconnect.cached.size;
  reconnect.offline();
  const offlineRequests = reconnect.requests.length;
  assert.equal(reconnect.timers.size, 0);
  reconnect.reconnect();
  await reconnect.until(() => reconnect.cached.size === rows.length);
  assert.equal(reconnect.batches.length, 3, "reconnect retains the settled catalog cursor");
  assert(reconnect.requests.length > offlineRequests);
  reconnect.hide();
  assert.equal(reconnect.timers.size, 0);
  reconnect.controller.dispose();

  const rateHeld = rig({ failure: "rate_limited", resetAt: 10000 });
  await rateHeld.start();
  await rateHeld.until(() => rateHeld.attempts.length === 1);
  assert.deepEqual(
    [...rateHeld.timers.values()].map((timer) => timer.at),
    [10000],
    "an unfinished hidden pass wakes once at the known rate reset",
  );
  await rateHeld.until(() => rateHeld.cached.size === rows.length);
  assert(rateHeld.attempts[1].at >= 10000, "no provider admission occurs before reset");
  rateHeld.controller.dispose();

  const failed = rig({ failure: "not_logged_in" });
  await failed.start();
  await failed.until(() => failed.attempts.length === 1);
  assert.equal(failed.timers.size, 0, "a setup failure pauses the whole source pass");
  failed.reconnect();
  await failed.until(() => failed.cached.size === rows.length);
  failed.controller.dispose();

  // A batch that never gets an answer is passed over, so the rows after it are prepared.
  // It used to be asked for again and again with the walk stuck at 8 of 24 rows.
  const unanswered = rows[8].number;
  const failing = rig({ failingNumber: unanswered });
  await failing.start();
  await failing.until(() => failing.cached.size === rows.length - 8, 60);
  const passedOver = { cached: failing.cached.size, atMs: failing.now(), attempts: [] };
  // Each lane passes over it after two attempts; the walk returns to it after its pass.
  await failing.until(() => failing.now() >= 50000, 60);
  passedOver.attempts = failing.prepares
    .filter((p) => p.numbers.includes(unanswered) && p.at < 50000)
    .map((p) => `${p.state}@${p.at}`);
  failing.controller.dispose();

  // A visible demand does not wait for a background batch on its way: it aborts it.
  const preempted = rig({
    shown: true,
    prepareLatency: (body) => (body.state === "all" ? Infinity : 0),
  });
  await preempted.start();
  await preempted.until(() => preempted.prepares.some((p) => p.state === "all"));
  const background = preempted.prepares.find((p) => p.state === "all");
  const viewportRows = rows.slice(16).map((row) => row.number);
  const askedAt = preempted.now();
  preempted.controller.prepareVisible(viewportRows);
  await settle();
  const visibleSent = preempted.prepares.find(
    (p) => p.state !== "all" && p.at >= askedAt && p.numbers[0] === viewportRows[0],
  );
  assert(visibleSent !== undefined, "a visible demand never waits behind a background batch");
  assert.equal(background.aborted, askedAt, "the background batch on its way is aborted");
  await preempted.until(() => viewportRows.every((number) => preempted.cached.has(number)));
  const preemption = {
    visibleSentAfterMs: visibleSent.at - askedAt,
    backgroundAbortedAfterMs: background.aborted - askedAt,
  };
  preempted.controller.dispose();

  // The slowest answer ever logged, 6.5 s, is waited for in both lanes, and a server that
  // never answers is given up on after each lane's timeout.
  const slow = rig({ shown: true, prepareLatency: () => 6500 });
  await slow.start();
  slow.controller.prepareVisible(rows.slice(0, 8).map((row) => row.number));
  await slow.until(() => slow.cached.size === rows.length, 200);
  const slowCoveredMs = slow.now();
  assert(
    slow.prepares.every((p) => p.aborted === null),
    "no 6.5 s answer is given up on",
  );
  slow.controller.dispose();
  const silent = rig({ shown: true, prepareLatency: () => Infinity });
  await silent.start();
  silent.controller.prepareVisible(rows.slice(0, 8).map((row) => row.number));
  const givenUp = (state) =>
    silent.prepares.find((p) => (state === "all") === (p.state === "all") && p.aborted !== null);
  await silent.until(() => givenUp("all") !== undefined && givenUp("open") !== undefined, 200);
  const giveUpMs = {
    visible: givenUp("open").aborted - givenUp("open").at,
    background: givenUp("all").aborted - givenUp("all").at,
  };
  silent.controller.dispose();

  // Teardown aborts the batch on its way at once, then releases the token the server
  // admitted for it, so neither a request nor ownership outlives the panel's interest.
  const tornDown = [];
  for (const exit of ["dispose", "pause", "hide"]) {
    const teardown = rig({
      trackOwnership: true,
      holdAnswer: (body, response) => body.numbers.length > 0 && response.status === 202,
    });
    await teardown.start();
    await teardown.until(() => teardown.heldAnswers.length > 0);
    const [kept] = teardown.heldAnswers;
    const owner = teardown.owner();
    assert.equal(owner, kept.body.window.id, "the server admitted the batch it answered");
    const leftAt = teardown.now();
    if (exit === "dispose") {
      teardown.controller.dispose();
    } else if (exit === "pause") {
      teardown.controller.pause();
    } else {
      teardown.hide();
    }
    await settle();
    assert.equal(kept.aborted, leftAt, `${exit} aborts the batch on its way at once`);
    assert.deepEqual(teardown.releases, [owner], `${exit} then releases the admitted token`);
    teardown.finishRelease();
    await settle();
    assert.equal(teardown.owner(), null, `${exit} leaves no window owned`);
    teardown.controller.dispose();
    tornDown.push({ exit, abortedAfterMs: kept.aborted - leftAt, released: 1 });
  }

  // Staggered failures: one batch fails from the start in both lanes, another only from
  // 20 s, on the walk's return. No batch passed over is asked for again before its own
  // deadline, 30 s after it was passed over, whichever batch's deadline came first.
  const staggered = rig({
    failingNumber: rows[8].number,
    fails: (body, at) => body.numbers.includes(rows[16].number) && at >= 20000,
  });
  await staggered.start();
  await staggered.until(() => staggered.now() >= 300000, 400);
  const failedBy = new Map();
  for (const p of staggered.prepares.filter((sent) => sent.failed)) {
    const key = `${p.state}:${p.numbers.join(",")}`;
    failedBy.set(key, [...(failedBy.get(key) ?? []), p.at]);
  }
  const retriedEarly = [...failedBy].flatMap(([key, times]) =>
    times.slice(2).flatMap((at, i) => (at - times[i + 1] < 30000 ? [`${key}@${at}`] : [])),
  );
  assert.deepEqual(retriedEarly, [], "no batch passed over is asked for before its deadline");
  const staggeredFailures = [...failedBy.values()].map((times) => times.length);
  staggered.controller.dispose();

  // A walk held for two minutes, as for the catalog's backfill, backs off to the slow poll
  // whatever failure the answer names. A rate limit whose reset is still ahead is waited
  // for, with one wake at the reset. One whose reset had passed was waited for too, a
  // second at a time: 119 asks in the two minutes (review B1 of #761).
  const heldBackoff = {};
  for (const [label, failure] of [
    ["none", null],
    [
      "lapsedRateLimit",
      { outcome: "rate_limited", message: null, reset_at: new Date(-60000).toISOString() },
    ],
    ["staleNetworkError", { outcome: "network_error", message: null, reset_at: null }],
    [
      "rateLimitAhead",
      { outcome: "rate_limited", message: null, reset_at: new Date(60000).toISOString() },
    ],
  ]) {
    const held = rig({ heldFailure: failure, heldUntil: 120000 });
    await held.start();
    await held.until(() => held.now() >= 120000, 2000);
    const asks = held.prepares.filter((p) => p.at < 120000).map((p) => p.at);
    heldBackoff[label] = { asks: asks.length, gapsMs: asks.slice(1).map((at, i) => at - asks[i]) };
    held.controller.dispose();
  }

  // The view does not wait for a held walk, as Chromium showed for this case (2026-12-25):
  // a cold list whose first read takes 40 s, with every batch of the walk held. The rows in
  // view are asked for once the list lands and is painted.
  const heldCold = rig({
    cold: true,
    shown: true,
    firstReadMs: 40000,
    heldWhen: (body) => (body.lane === "background" ? null : undefined),
  });
  await heldCold.start();
  await heldCold.until(() => heldCold.now() >= heldCold.listedAt() + 35000, 2000);
  const sinceListed = heldCold.prepares
    .filter((p) => p.at >= heldCold.listedAt())
    .map((p) => ({ ...p, at: p.at - heldCold.listedAt() }));
  // When each batch in view was first asked for: the server answers one `joined` until its
  // job ends, and the controller then asks again.
  const firstAsked = new Map();
  for (const p of sinceListed.filter((p) => p.lane === "visible")) {
    firstAsked.set(p.numbers.join(","), firstAsked.get(p.numbers.join(",")) ?? p.at);
  }
  const laneHolds = {
    listedAtMs: heldCold.listedAt(),
    viewBatchesAskedAfterMs: [...firstAsked.values()],
  };
  heldCold.controller.dispose();

  return {
    catalogRows: rows.length,
    settledOwnershipReleases,
    prefixOwnership: { retained: retainedPrefixCohorts, revoked: revokedPrefixOwners },
    latePassReceipts,
    hiddenBatches: startup.batches.slice(0, 3).map((batch) => batch.length),
    busyAttemptsMs: viewport.attempts.slice(0, 4).map((a) => a.at),
    allVisibleReadyMs: readyAt,
    recoveredAfterLongBusyMs: recoveredAt,
    cachedAfterColdStart: cold.cached.size,
    recoveredRaceAndRevision: [coldRace.cached.size, revised.cached.size],
    recoveredTransientAndPartial: [transient.cached.size, partial.cached.size],
    cachedPastPartialCohort: partialCohort.cached.size,
    cachedAfterReconnect: reconnect.cached.size,
    completedBeforeDisconnect: completed,
    backgroundRequestsAfterCompletion: settledRequests,
    passedOver,
    preemption,
    slowCoveredMs,
    giveUpMs,
    tornDown,
    staggeredFailures,
    heldBackoff,
    laneHolds,
  };
}
run()
  .then((value) => process.stdout.write(`${JSON.stringify(value)}\n`))
  .catch((error) => {
    process.stderr.write(`${error.stack}\n`);
    process.exitCode = 1;
  });
