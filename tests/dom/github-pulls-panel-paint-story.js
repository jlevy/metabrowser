// Extracted operational-status and paint story checks for `tests/dom/github-pulls-panel-session.js`.
// Shares the exact production panel, recorded server answers, and FakeElement DOM stand-in.
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { withOperationalRequests } = require("./operational-requests-fixture.js");
const { FakeNode, FakeElement } = require("./pulls-test-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const panelPath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pulls-panel.js");

function createPaintStories({
  assert,
  settle,
  recorded,
  optionalStacks,
  filesRecorded,
  pagePath,
  PREFETCH_ROUTE,
}) {
  function described(element) {
    const attributes = [...element.attributes].map(([name, value]) => `${name}="${value}"`);
    return [
      element.localName,
      element.className && `.${[...element.classes].join(".")}`,
      ...attributes,
    ]
      .filter(Boolean)
      .join(" ");
  }

  function operationalStory() {
    const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
    const document = { activeElement: null, createElement: (tag) => new FakeElement(tag) };
    globalThis.document = document;
    try {
      const { createLoadingProgress, mountOperationalStatus } =
        require("./sdk-ref-fixture.js").refHelpers(document);
      const missing = createLoadingProgress("missing", "Loading a list");
      assert(
        missing.childNodes.length === 1 &&
          missing.textContent === "" &&
          missing.getAttribute("aria-label") === "Loading a list",
        "a missing-content shape reserves space and carries only an accessible label",
      );
      const host = new FakeElement("div");
      const fallback = new FakeElement("button");
      let presses = 0;
      let restores = 0;
      const options = {
        scope: "github.pulls",
        activate: () => {
          presses += 1;
        },
        restoreFocus() {
          restores += 1;
          fallback.focus();
        },
      };
      const first = mountOperationalStatus(host, options);
      assert(host.hidden, "lazy operational state starts empty");
      const failed = {
        state: "degraded",
        text: "Could not refresh the list.",
        busy: false,
        retrying: false,
        action: { kind: "activate", label: "Retry", disabled: false },
        details: { at: "2026-09-17T12:00:00Z" },
      };
      first.update(failed);
      const [message, retry, _link, pendingSlot] = first.element.childNodes;
      assert(host.childNodes.length === 1, "one operational status owns the host");
      assert(message.getAttribute("role") === "status", "held rows use a polite status");
      assert(
        first.element.childNodes.length === 4 && pendingSlot.hidden,
        "operational status renders only message, retry, link, and pending (no inline Details)",
      );
      retry.focus();
      retry.listeners.get("click")();
      assert(presses === 1, "Retry invokes exactly the supplied operation");
      first.update({
        ...failed,
        busy: true,
        retrying: true,
        action: { kind: "activate", label: "Retry", disabled: true },
      });
      retry.listeners.get("click")();
      assert(
        presses === 1 && document.activeElement === retry,
        "retrying is inert and keeps focus",
      );
      first.update(null);
      assert(
        host.hidden && restores === 1 && document.activeElement === fallback,
        "recovery restores focus before its control leaves",
      );
      first.update({ ...failed, state: "failed" });
      assert(
        message.getAttribute("role") === "alert",
        "an unavailable first list announces failure once",
      );
      const replacement = mountOperationalStatus(host, { ...options, scope: "files" });
      assert(
        !host.hidden && !first.element.hidden && replacement.element.hidden,
        "a hidden lazy scope cannot erase the active operational status",
      );
      replacement.update({
        state: "working",
        text: "Loading files…",
        busy: true,
        retrying: false,
        action: null,
        details: null,
      });
      const pending = replacement.element.childNodes.at(-1);
      replacement.update({
        state: "working",
        text: "Loading files…",
        busy: true,
        retrying: false,
        action: null,
        details: null,
      });
      assert(
        pending === replacement.element.childNodes.at(-1) &&
          pending.getAttribute("aria-label") === "Loading files…" &&
          pending.textContent === "" &&
          replacement.element.firstElementChild.hidden,
        "polling keeps one accessible progress mark and no message",
      );
      first.dispose();
      first.update(failed);
      assert(
        host.firstElementChild === replacement.element && !host.hidden,
        "old disposal cannot erase a replacement scope",
      );
      const delayed = pending.classList.contains("mb-delayed-loading");
      replacement.update(null);
      assert(host.hidden && pending.hidden, "quick completion clears the indicator");
      replacement.dispose();
      assert(host.hidden && host.childNodes.length === 0, "disposal releases the shared host");
      return {
        oneScopedStatus: true,
        retryInertWhileBusy: true,
        recoveryRestoresFocus: true,
        firstFailureAlerts: true,
        replacementSurvivesOldDisposal: true,
        loadingUsesSharedDelay: delayed,
        disposed: true,
      };
    } finally {
      if (previous === undefined) {
        delete globalThis.document;
      } else {
        Object.defineProperty(globalThis, "document", previous);
      }
    }
  }

  async function paintStory(panel, selection = false, visibility = false) {
    const { SLOW_POLL_MS, FAST_POLL_MS } = await import(pathToFileURL(pagePath).href).then(
      withOperationalRequests,
    );
    const answers = [];
    const browserFailures = [];
    let lastResponse = null;
    const pageChanges = new Set();
    let pageHost = null;
    const timers = new Map();
    let nextTimer = 1;
    let now = Date.parse(recorded.more_done.body.fetched_at) + 30_000;
    let built = 0;
    // The work an append could spend on rows already painted: ages told, and rows keyed.
    let aged = 0;
    let keyed = 0;
    let filterOptions = [];
    class PanelElement extends FakeElement {
      set innerHTML(markup) {
        super.innerHTML = markup;
        if (this.classList.contains("github-pulls-filters")) {
          for (const option of filterOptions) {
            const chip = new FakeElement("button");
            chip.dataset.chipValue = option.value;
            chip.append(option.label);
            this.append(chip);
          }
        }
      }
      querySelectorAll(selector) {
        if (selector === "button" && this.classList.contains("github-pulls-filters")) {
          return this.childNodes;
        }
        return super.querySelectorAll();
      }
    }
    const document = {
      activeElement: null,
      visibilityState: "visible",
      addEventListener() {},
      createElement(tag) {
        if (tag === "li") {
          built += 1;
        }
        return new PanelElement(tag);
      },
      createDocumentFragment: () => new FakeNode("#fragment"),
      importNode: (node) => new FakeElement(node.localName),
    };
    /** @type {((entries: {isIntersecting: boolean}[]) => void) | null} */
    const saved = {};
    const globals = {
      document,
      window: {
        addEventListener() {},
        requestAnimationFrame: (paint) => setImmediate(paint),
        cancelAnimationFrame: clearImmediate,
        setTimeout(callback, delayMs) {
          timers.set(nextTimer, { callback, delayMs });
          nextTimer += 1;
          return nextTimer - 1;
        },
        clearTimeout: (handle) => timers.delete(handle),
      },
      getComputedStyle: () => ({ getPropertyValue: () => "24" }),
      HTMLElement: FakeElement,
      Element: FakeElement,
      MouseEvent: class {},
      DOMParser: class {
        parseFromString() {
          return { body: { firstElementChild: new FakeElement("svg") } };
        }
      },
      IntersectionObserver: class {
        takeRecords() {}
        observe() {}
        disconnect() {}
      },
      fetch: (route, init) =>
        route === "/api/plugin/github/stacks"
          ? Promise.resolve({
              status: optionalStacks.missing.status,
              headers: { get: () => optionalStacks.missing.etag },
              json: async () => optionalStacks.missing.body,
            })
          : route === PREFETCH_ROUTE
            ? Promise.resolve({
                status: 200,
                headers: { get: () => null },
                json: async () => ({ prefetch: "not_due" }),
              })
            : new Promise((resolve) => {
                answers.push({ route, init, resolve });
              }),
    };
    for (const [name, value] of Object.entries(globals)) {
      saved[name] = Object.getOwnPropertyDescriptor(globalThis, name);
      Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
    }
    const realNow = Date.now;
    Date.now = () => now;
    async function answer(recording, index = 0) {
      const [{ resolve }] = answers.splice(index, 1);
      lastResponse = {
        status: recording.status,
        headers: { get: () => recording.etag },
        json: async () => recording.body,
      };
      resolve(lastResponse);
      await settle();
    }
    try {
      const ages = require("./sdk-ref-fixture.js").ageHelpers(document, () => now);
      const sandboxObjects = require("./sdk-sandbox.js").createSdkSandbox().metabrowser.objects;
      const healthProviders = new Map();
      const mb = {
        objects: {
          ...sandboxObjects,
          mountList: undefined,
          registerHealthProvider(id, fn) {
            healthProviders.set(id, fn);
            return () => {
              if (healthProviders.get(id) === fn) {
                healthProviders.delete(id);
              }
            };
          },
        },
        eventReports: {
          failure(subject, detail) {
            browserFailures.push({ subject, detail });
            return true;
          },
        },
        ...require("./sdk-ref-fixture.js").refHelpers(document),
        perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
        filterControls: {
          groupHtml({ options }) {
            filterOptions = options;
            return "<div></div>";
          },
          bind: () => () => {},
        },
        // The shell's one age builder, as of the session's clock, counting each age it tells.
        ageLabel(...args) {
          aged += 1;
          return ages.ageLabel(...args);
        },
        retellAge(...args) {
          aged += 1;
          return ages.retellAge(...args);
        },
        formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
      };
      // What the server answered, but with the first row's title written as markup: what is under
      // test is how a title is painted, and every title GitHub sends is a user's text.
      const first = structuredClone(recorded.more_done);
      first.body.rows[0].title = '<img src=x onerror="alert(1)"> & <b>bold</b>';
      first.body.rows[0].base.ref = "release/←base";
      first.body.rows[0].head.ref = "feature/←<literal>";
      first.body.rows[0].head.repository = "fork/demo";
      const container = new FakeElement("div");
      if (selection) {
        document.body = container;
        container.bounds = () => ({
          top: 0,
          bottom: 700,
          height: 700,
          left: 0,
          right: 800,
          width: 800,
        });
      }
      const opened = [];
      const current = first.body.rows[1].number;
      // The navigation's one Refresh (static/refresh-plan.js), to which the list lends its parts:
      // what it lends, and what each asks when the plan runs it.
      const lent = new Map();
      const refreshParts = {
        provide(id, run) {
          lent.set(id, run);
          return () => {
            if (lent.get(id) === run) {
              lent.delete(id);
            }
          };
        },
      };
      const operationalHost = new FakeElement("div");
      const mounted = panel.mountPullsPanel(
        container,
        {
          kind: "pull-request-list",
          pullsNav: {
            operationalStatus: operationalHost,
            filter: "all",
            current,
            shown: true,
            refreshAhead: false,
            refreshParts,
            scrollRoot: selection ? container : null,
            open: (route) => opened.push(route.number),
            file: selection ? "src/app.txt" : null,
            fileHref: (number, path) => `/pull/${number}/files/${path}`,
            pageFor: (number) => pageHost?.pageFor(number) ?? null,
            stackFor: (number) => pageHost?.stackFor(number) ?? null,
            onPageChange: (listener) => {
              pageChanges.add(listener);
              return () => pageChanges.delete(listener);
            },
            filterChanged() {},
          },
        },
        mb,
      );
      await settle();
      const connection = operationalHost.firstElementChild;
      const [connectionText] = connection.childNodes;
      const [spinner, message] = connectionText.childNodes;
      const pending = container.childNodes.find((node) =>
        node.classList?.contains("github-pulls-foot"),
      )?.firstElementChild;
      assert(connection.hidden && pending?.textContent === "", "the cold list has one shape");
      if (!selection) {
        mounted.setShown(true);
        assert(operationalHost.hidden, "restoring a cold tab does not resurrect another indicator");
      }
      // The status line is there before the list answers, holding its line, so the list and
      // the connection line under it never move when it fills (they dropped 24 px).
      const statusLine = container.childNodes.find((node) =>
        node.classList?.contains("github-pulls-status"),
      );
      assert(
        !statusLine.hidden && statusLine.textContent.length > 0,
        "the status line holds its line before the list answers",
      );
      assert(
        !container.contains(connection) && operationalHost.contains(connection),
        "operational state is outside the list and count metadata",
      );
      // The list lends the page beside it and itself as it mounts; its own part, while the list
      // loads, asks the server nothing.
      const lentWhileLoading = [...lent.keys()];
      const askedBeforeRefresh = answers.length;
      await lent.get("pulls")();
      const listPartWhileLoading =
        answers.length === askedBeforeRefresh ? "asks nothing" : "asks for a refresh";
      assert(
        lentWhileLoading.join() === "page,pulls" && listPartWhileLoading === "asks nothing",
        "the list lends its parts as it mounts, and its own asks nothing while the list loads",
      );
      const live = container.childNodes.filter(
        (node) => node.getAttribute("aria-live") === "polite",
      );
      assert(
        live.length === 1 &&
          live[0].textContent === "" &&
          pending.getAttribute("role") === "status",
        "one operational announcement",
      );
      const loading = pending.getAttribute("aria-label");
      const pane = new FakeElement("div");
      const beforeLanding = answers.length;
      const pullsPageModule = await import(
        pathToFileURL(path.join(path.dirname(panelPath), "pulls-page.js")).href
      );
      const landingHandle = pullsPageModule.mountPullsPage(pane, {}, mb);
      await settle();
      const landingMounted =
        pane.firstElementChild?.classList?.contains("github-pulls-page") === true;
      assert(
        landingMounted && answers.length === beforeLanding,
        "the /pulls page shares the Pulls tab session with no independent list read",
      );
      landingHandle.dispose();
      const filters = container.childNodes.find((node) =>
        node.classList?.contains("github-pulls-filters"),
      );
      const filterChips = [...filters.querySelectorAll("button")].filter(
        (node) => node.dataset.chipValue !== undefined,
      );
      assert(filterChips.length === 3, "all filter chips have a tally");
      for (const chip of filterChips) {
        const tally = chip.childNodes.at(-1);
        assert(tally.classList.contains("tally-pending"), "unknown tally uses the shared pulse");
        assert(tally.textContent === "", "unknown count is never zero");
        assert(
          chip.getAttribute("aria-label").endsWith("count pending"),
          "unknown count is announced",
        );
      }
      filterChips.at(-1).focus();
      await answer(first);
      assert(
        spinner.hidden && !container.childNodes.includes(connection),
        "the connection line leaves after a successful load",
      );
      assert(
        document.activeElement === filterChips.at(-1),
        "tallies leave the focused chip mounted",
      );
      const filterTallies = filterChips.map((chip) => chip.textContent);
      assert(
        filterTallies.join("|") === "Open 100|Closed 2|All 102",
        "each filter uses its provider total from the first envelope",
      );
      assert(
        filterChips[1].getAttribute("aria-label") === "Closed, 2 pull requests",
        "tally is named",
      );
      const list = container.childNodes.find((node) => node.localName === "ul");
      const [hostile, shown] = list.childNodes;
      // A pull request is one zone, its item's first child (mb-1z7j): the row, the link and the
      // tree's item, which owns its files, whose run ends with the author, and whose last line is
      // their toggle, its lines and the chevron after them, and the age at the row's end (mb-pw8t,
      // mb-rb3n).
      const row = (item) => item.firstElementChild.firstElementChild;
      /** The first element under *node*, at any depth, with the class *name*. */
      const deep = (node, name) => {
        for (const part of node.childNodes ?? []) {
          if (part.classList?.contains(name)) {
            return part;
          }
          const found = deep(part, name);
          if (found !== undefined) {
            return found;
          }
        }
        return undefined;
      };
      const change = (item) => deep(row(item), "github-pulls-change");
      const fileWindow = () =>
        answers.findIndex((request) => request.route.includes("/pull-files?"));
      // The row says whether its files are open: its change line is hidden from assistive
      // technology, and only turns its chevron (mb-1z7j).
      const previewDisclosure = row(shown).getAttribute("aria-expanded");
      if (!selection) {
        assert(previewDisclosure === "false", "a PR preview stays collapsed");
        assert(fileWindow() === -1, "a PR preview reads no changed-file metadata");
        // Right on a row opens its files, as on a folder's (mb-1z7j).
        mounted.expand();
        await settle();
        assert(
          document.activeElement !== change(shown),
          "Right on a row leaves the focus off its toggle, which is no stop",
        );
        const group = shown.childNodes.find((node) =>
          node.classList?.contains("github-pull-files"),
        );
        const [progress] = group.firstElementChild.childNodes;
        assert(
          !progress.hidden &&
            progress.getAttribute("aria-label") === "Listing changed files…" &&
            progress.firstElementChild.classList.contains("recent-loading") &&
            progress.textContent === "",
        );
      }
      const fileRead = fileWindow();
      assert(fileRead >= 0, "expansion reads the file list");
      const filesRead = answers[fileRead].route;
      await answer({ status: 200, etag: null, body: filesRecorded.comparison }, fileRead);
      assert(!answers.some((request) => request.route.includes("/pull-files-refresh")));
      if (selection) {
        if (answers[0]?.route.includes("/pulls?")) {
          await answer(recorded.more_window);
        }
        const vm = require("node:vm");
        const runtime = {
          Object,
          Array,
          String,
          Error,
          TypeError,
          URIError,
          atob,
          btoa,
          TextDecoder,
          TextEncoder,
          Uint8Array,
          URLSearchParams,
        };
        runtime.window = runtime;
        for (const name of ["navigation.js", "pull-route.js", "refresh-plan.js"]) {
          vm.runInNewContext(
            fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", name), "utf8"),
            runtime,
          );
        }
        const routes = runtime.MetabrowserPullRoute;
        const handles = new Map();
        const other = Number(row(hostile).dataset.number);
        let pathname = `/pull/${current}/files/src/app.txt`;
        let claim = 0;
        let releaseNext;
        let delayNext = false;
        function makePage(route) {
          let path = route.file ?? "src/app.txt";
          const listeners = [];
          const handle = {
            callbacks: listeners,
            onCurrentFile(listener) {
              listeners.push(listener);
              listener(path === null ? null : { path });
              return () => {};
            },
            emit(next) {
              path = next;
              for (const listener of listeners) {
                listener(path === null ? null : { path });
              }
            },
            // What the navigation's Refresh reads and runs of the page beside the list, as the
            // page's part (static/refresh-plan.js).
            refreshes: 0,
            offered: true,
            canRefresh: () => handle.offered,
            refresh() {
              handle.refreshes += 1;
            },
            fileForPath: (path) => ({ kind: "file", path }),
            scrollToFile: (path) => ({ kind: "file", path }),
            // A jump may report later; its explicit address must win while unavailable.
            showFile() {},
            setTab() {},
            land() {},
            flush() {},
            dispose() {},
          };
          handles.set(route.stack ? `stack:${route.number}` : route.number, handle);
          return handle;
        }
        function address(href) {
          pathname = href;
          const route = routes.parsePull(href);
          mounted.setCurrent(route?.number ?? null, route?.file || null, {
            stack: routes.parseStack(href)?.number ?? null,
          });
        }
        pageHost = routes.createPullPageHost({
          claim: () => ++claim,
          isCurrent: (ticket) => ticket === claim,
          pathname: () => pathname,
          pushHref: address,
          replaceHref: address,
          mount(_claim, route) {
            return delayNext && route.number === other
              ? new Promise((resolve) => {
                  releaseNext = () => resolve(makePage(route));
                })
              : Promise.resolve(makePage(route));
          },
          mountList: async () => null,
        });
        const off = routes.onPageChange(() => {
          for (const listener of pageChanges) {
            listener();
          }
        });
        await pageHost.open({ number: current, tab: "files", file: "src/app.txt" });
        await settle();
        const walk = (node) => [node, ...node.childNodes.flatMap(walk)];
        const files = (number) =>
          walk(container).filter(
            (node) =>
              node.classList?.contains("github-pull-file-row") &&
              node.closest(".github-pull-files")?.getAttribute("id") ===
                `github-pull-files-${number}`,
          );
        const selected = (number) =>
          files(number)
            .filter((node) => node.getAttribute("aria-selected") === "true")
            .map((node) => node.getAttribute("href"));
        assert(selected(current).length === 1, "initial page observation selects its actual file");
        list.listeners.get("focusin")({ target: row(shown) });
        // Right on the row, whose files the address opened: into its files, as on a folder's.
        mounted.expand();
        const oldAnchor = walk(container).find(
          (node) =>
            node.getAttribute?.("tabindex") === "0" &&
            node.closest?.(".github-pull-files")?.getAttribute("id") ===
              `github-pull-files-${current}`,
        );
        assert(oldAnchor !== undefined, "positive control: reader has a roving anchor");
        const observations = { initial: selected(current) };
        mounted.setCurrent(current, null);
        observations.repeat = selected(current);
        handles.get(current).emit("src/app.txt");
        assert(
          selected(current).length === 1,
          "positive control: restore old active file before leaving",
        );
        delayNext = true;
        const opening = pageHost.open({
          number: other,
          tab: "files",
          file: "src/app.txt",
          reader: { fetchAfterMs: 0, initial: null },
        });
        await settle();
        observations.leaving = selected(current);
        assert(
          row(shown).getAttribute("aria-expanded") === "true",
          "reader-expanded old tree remains open",
        );
        assert(oldAnchor.getAttribute("tabindex") === "0", "leaving keeps the old roving anchor");
        handles.get(current).emit("docs/new.md");
        observations.ignoredOld = selected(current);
        releaseNext();
        await opening;
        await settle();
        const fileRequest = answers.findIndex((request) =>
          request.route.includes(`/pull-files?number=${other}`),
        );
        if (fileRequest !== -1) {
          const [request] = answers.splice(fileRequest, 1);
          request.resolve({
            status: 200,
            headers: { get: () => null },
            json: async () => ({ ...filesRecorded.comparison, number: other }),
          });
          await settle();
        }
        observations.arriving = selected(other);
        mounted.setCurrent(other, null);
        const rebound = handles.get(other);
        const staleSameHandle = rebound.callbacks.at(-1);
        // Rebinding the same handle creates a new subscription owner, not just the same PR.
        mounted.setCurrent(other, null);
        observations.sameHandle = selected(other);
        await pageHost.open({ number: other, tab: "files", file: "docs/new.md" });
        staleSameHandle({ path: "src/app.txt" });
        observations.explicit = selected(other);
        rebound.emit(null);
        observations.unavailable = selected(other);
        rebound.emit("docs/new.md");
        observations.reported = selected(other);
        delayNext = false;
        pathname = `/pull/${current}/files/src/app.txt`;
        const back = pageHost.onHistory(pathname, false);
        address(pathname);
        await settle();
        observations.history = selected(current);
        handles.get(other).emit("src/app.txt");
        observations.lateAfterHistory = selected(other);
        // The one Refresh (mb-ablv): the plan runs the page beside the list, the page the list's
        // current row names, through the page's own refresh, and the list through its catalog
        // job, each as a part of its own; a part whose refresh is already on its way asks again
        // for nothing.
        const beside = handles.get(current);
        const listRefreshes = () =>
          answers.filter((request) => request.route === "/api/plugin/github/pulls-refresh").length;
        const listBefore = listRefreshes();
        await lent.get("page")();
        void lent.get("pulls")();
        await settle();
        assert(
          beside.refreshes === 1 && listRefreshes() === listBefore + 1,
          "the page's part refreshes the page beside the list, and the list's part the list",
        );
        await lent.get("page")();
        void lent.get("pulls")();
        await settle();
        assert(
          beside.refreshes === 2 && listRefreshes() === listBefore + 1,
          "a press while the list's refresh is on its way refreshes the page alone",
        );
        beside.offered = false;
        await lent.get("page")();
        assert(beside.refreshes === 2, "a page with nothing to refresh is asked nothing");

        const stackNumber = 867;
        await pageHost.open({ number: stackNumber, tab: "changes", stack: true });
        const stack = handles.get(`stack:${stackNumber}`);
        assert(pageHost.stackFor(stackNumber) === stack, "the visible stack owns the page part");
        assert(pageHost.pageFor(stackNumber) === null, "a stack is not a pull request");
        const refreshPlan = runtime.MetabrowserRefreshPlan.createPlan({
          waiting() {},
          failed(_part, error) {
            throw error;
          },
          shown: (part) =>
            runtime.MetabrowserRefreshPlan.isShown(part, { front: "pulls", owner: "pull-request" }),
        });
        refreshPlan.provide("page", lent.get("page"));
        await refreshPlan.press();
        assert(stack.refreshes === 1, "the navigation's Refresh reaches the visible stack");
        assert(beside.refreshes === 2, "the previous pull request is no longer refreshed");
        mounted.dispose();
        assert(lent.size === 0, "a disposed list takes its parts back");
        handles.get(current).emit("docs/new.md");
        pageHost.dispose();
        off();
        assert(observations.repeat.length === 1, "same-page route retains current diff selection");
        assert(
          observations.leaving.length === 0 && observations.ignoredOld.length === 0,
          "inactive page selection clears and ignores a stale callback",
        );
        assert(
          observations.arriving.length === 1 && observations.sameHandle.length === 1,
          "new and repeated active page observations select their file",
        );
        assert(
          observations.explicit[0]?.endsWith("/docs/new.md") &&
            observations.unavailable[0]?.endsWith("/docs/new.md"),
          "explicit file survives an unavailable jump report",
        );
        assert(
          observations.history.length === 1 && observations.lateAfterHistory.length === 0,
          "Back restores old page selection without a late new-page callback",
        );
        return {
          observations,
          back: back.action,
          readerExpansionRetained: true,
          rovingAnchorRetained: true,
          disposed: container.childNodes.length,
        };
      }

      /** @param {any} parent @param {string} name */
      const child = (parent, name) =>
        parent.childNodes.find((node) => node.classList?.contains(name));
      // The row's run holds the title, a stack member's place, the number, and the author; its
      // last line, the lines changed with the chevron after them, and the age at its end
      // (mb-rb3n). A row names no branches; the pull request's page does.
      const heading = child(row(hostile), "github-pulls-heading");
      const copy = child(heading, "github-pull-row-copy");
      const tail = child(row(hostile), "github-pulls-tail");
      const end = child(tail, "github-pull-row-end");
      const numberLabel = child(end, "github-pulls-number");
      const by = child(copy, "github-pulls-by");
      // The stylesheet lays the run out as one flow (mb-85op, mb-pw8t, mb-rb3n): the state icon,
      // then the title, the place, the number, and the author, a dot before each part after the
      // title, every line of it in the text column; then the last line, the toggle and the age.
      // tests/dom/github-pulls-row-lines-chrome.mjs lays these rows out in Chrome.
      const classesOf = (node) =>
        node.childNodes
          .filter((child) => typeof child.className === "string")
          .map(
            (child) =>
              child.className.split(" ").find((name) => name.startsWith("github-pull")) ??
              child.className,
          );
      assert(
        JSON.stringify(classesOf(row(hostile))) ===
          JSON.stringify(["github-pulls-heading", "github-pulls-tail", "sr-only"]),
        `the row's link is its run, its last line, and its number, author, and age in words: ${classesOf(row(hostile))}`,
      );
      assert(
        JSON.stringify(classesOf(heading)) ===
          JSON.stringify([
            "github-pull-state-icon",
            "github-pull-readiness-said",
            "github-pull-row-copy",
          ]),
        JSON.stringify(classesOf(heading)),
      );
      assert(
        JSON.stringify(classesOf(copy)) ===
          JSON.stringify(["github-pulls-title", "github-pulls-place", "github-pulls-by"]),
        JSON.stringify(classesOf(copy)),
      );
      assert(
        JSON.stringify(classesOf(end)) ===
          JSON.stringify([
            "github-pull-stack-dot",
            "github-pulls-readiness",
            "github-pulls-number",
          ]),
        JSON.stringify(classesOf(end)),
      );
      assert(
        JSON.stringify(classesOf(by)) ===
          JSON.stringify(["github-pull-stack-dot", "github-pull-identity"]),
        "the author follows a bullet",
      );
      const identity = child(by, "github-pull-identity");
      const authorLabel = child(identity, "github-pulls-author");
      const firstAuthor = first.body.rows[0].actor?.login ?? first.body.rows[0].actor?.name;
      assert(authorLabel?.textContent === firstAuthor, "the identity preserves the login");
      assert(child(identity, "actor-avatar"), "the avatar follows the bullet");
      assert(by.getAttribute("aria-hidden") === "true", "the row supplies the author’s name");
      // The number holds its text alone, and the last line is the toggle, the lines, then the
      // chevron after them, then their words for a screen reader (mb-f0pz, mb-pw8t), then the
      // readiness's column (mb-3n21), and the age at the row's end, hidden, since the link's
      // name says it (mb-rb3n).
      const toggle = child(tail, "github-pulls-change");
      const tailAge = child(tail, "github-pulls-age");
      assert(
        classesOf(numberLabel).length === 0 &&
          JSON.stringify(classesOf(tail)) ===
            JSON.stringify(["github-pulls-change", "github-pulls-age", "github-pull-row-end"]) &&
          tailAge.getAttribute("aria-hidden") === "true" &&
          JSON.stringify(classesOf(toggle)) ===
            JSON.stringify([
              "github-pulls-change-line",
              "github-pulls-toggle",
              "github-pulls-change-words",
            ]),
        `the number is its text, and the toggle is the lines, the chevron, and their words: ${classesOf(toggle)}`,
      );
      assert(
        JSON.stringify(classesOf(hostile).slice(0, 1)) === JSON.stringify(["github-pulls-entry"]) &&
          JSON.stringify(classesOf(hostile.firstElementChild)) ===
            JSON.stringify(["github-pulls-row"]) &&
          JSON.stringify(classesOf(change(hostile))) ===
            JSON.stringify([
              "github-pulls-change-line",
              "github-pulls-toggle",
              "github-pulls-change-words",
            ]),
        "one zone, the link: its run ends with the author, and its last line is the toggle, the lines, the chevron after them, and their words, which describe the row, and the age",
      );
      assert(
        child(copy, "github-pulls-place").hidden &&
          child(copy, "github-pulls-place").textContent === "",
        "the place, after the title, is empty and hidden while no stack holds the row",
      );
      assert(
        numberLabel.firstChild.textContent === `#${first.body.rows[0].number}` &&
          by.textContent.includes(firstAuthor),
        "the summary line shows the number and the heading holds the author identity",
      );
      assert(
        !heading.textContent.includes("→") && !tail.textContent.includes("→"),
        "the row names no merge",
      );
      assert(
        child(row(hostile), "sr-only").textContent.startsWith(
          `${firstAuthor} · #${first.body.rows[0].number}`,
        ),
        "the link says the number, the author, and the age, which its run shows hidden",
      );
      const status = container.childNodes.find((node) =>
        node.classList?.contains("github-pulls-status"),
      );
      const total = status.firstElementChild;
      // The shared metadata line and tally painter keep both counts bold, the words
      // regular, and the separator muted.
      const [lead, scope] = total.childNodes;
      const [allCount, noun] = lead.childNodes;
      const [dot, pause, openCount, state] = scope.childNodes;
      assert(
        status.classList.contains("nav-metadata") &&
          allCount.classList.contains("summary-number") &&
          allCount.textContent === "102" &&
          openCount.classList.contains("summary-number") &&
          openCount.textContent === String(first.body.filter_totals.open),
        "the repository and open totals are both bold",
      );
      assert(
        noun.nodeName === "#text" &&
          noun.textContent === " pull requests" &&
          dot.classList.contains("summary-punctuation") &&
          dot.getAttribute("aria-hidden") === "true" &&
          pause.classList.contains("visually-hidden") &&
          pause.textContent === "," &&
          state.nodeName === "#text" &&
          state.textContent === " open",
        "the shared painter keeps plain words and a muted separator with a spoken pause",
      );
      const story = {
        "loading status": loading,
        "lent to the one Refresh": lentWhileLoading,
        "the list's part while the list loads": listPartWhileLoading,
        landing: landingMounted ? "shared github-pulls-page" : "missing",
        "filter tallies": filterTallies,
        "both counts are bold": [...lead.childNodes, ...scope.childNodes].map((node) => ({
          node: node.nodeName,
          text: node.textContent,
        })),
        "the list": described(list),
        "a row": [described(hostile), described(row(hostile))],
        "the row whose page is shown": described(row(shown)),
        "its parts": row(shown).childNodes.map(described),
        // The title is the row's first text, after the state icon and a stack member's place
        // (mb-vkhd). This reads the text, not the accessible name, which gives the state icon's
        // label first and then the title.
        "its text leads with its title": row(shown)
          .textContent.trim()
          .startsWith(
            child(
              child(child(row(shown), "github-pulls-heading"), "github-pull-row-copy"),
              "github-pulls-title",
            ).textContent,
          ),
        "a PR preview leaves its files expanded": previewDisclosure === "true",
        "Right on its row opens its cached changed files": filesRead,
        "they hang under its item as a group": shown.childNodes.map(described),
        "its row owns them, and its toggle, hidden, only turns its chevron": [
          described(row(shown)),
          described(change(shown)),
        ],
        "a title written as markup is one text node": child(
          copy,
          "github-pulls-title",
        ).childNodes.map((node) => ({ node: node.nodeName, data: node.data })),
        "rows built for the first window": built,
      };
      // The end of the list comes into view: the next window is appended, and only its rows are
      // built, aged, and keyed, and none of the hundred already painted.
      built = 0;
      aged = 0;
      const stringify = JSON.stringify;
      JSON.stringify = (value, ...rest) => {
        if (value !== null && typeof value === "object" && "href" in value && "number" in value) {
          keyed += 1;
        }
        return stringify(value, ...rest);
      };
      try {
        // Initial cache filling already requested this second window.
        await settle();
        await answer(recorded.more_window);
      } finally {
        JSON.stringify = stringify;
      }
      story["a cached window of 2 auto-fills the budget: rows built, aged, keyed"] = [
        built,
        aged,
        keyed,
      ];
      story["rows held"] = list.childNodes.length;
      // Two hours on, the list unchanged: a poll's answer moves the freshness, and with it each
      // row's age, in place.
      const age = () => deep(row(shown), "github-pulls-age").textContent;
      story["an age, before"] = age();
      built = 0;
      now += 2 * 60 * 60 * 1000;
      const poll = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
      timers.delete(poll[0]);
      poll[1].callback();
      await settle();
      answers
        .shift()
        .resolve({ status: 304, headers: { get: () => null }, json: async () => null });
      await settle();
      story["an age, two hours on"] = age();
      story["rows built to tell it"] = built;
      const due = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
      timers.delete(due[0]);
      due[1].callback();
      await settle();
      // First verify Tier 1: ambient network_error over cached rows suppresses the inline
      // operational banner and reports offline through registerHealthProvider("github-pulls").
      const ambientOutage = {
        ...first.body,
        last_refresh: {
          ...recorded["failed network_error"].body.last_refresh,
          at: new Date(now - 61_000).toISOString(),
        },
      };
      await answer({ status: 200, etag: null, body: ambientOutage });
      assert(answers[0].init.method === "POST", "watch starts a passive retry on ambient outage");
      assert(
        operationalHost.hidden && connection.hidden,
        "ambient network_error over cached rows suppresses the inline operational banner",
      );
      assert(healthProviders.has("github-pulls"), "pulls panel registers github-pulls health");
      const ambientHealth = healthProviders.get("github-pulls")();
      assert(
        ambientHealth.level === "offline" && ambientHealth.summary === "Could not reach GitHub.",
        `unexpected ambient health: ${JSON.stringify(ambientHealth)}`,
      );
      // Now transition to an actionable non-network failure (`gh_failed`) over cached rows,
      // which remains visible on the operational status bar without any inline Details button.
      const outage = {
        ...first.body,
        last_refresh: {
          ...recorded["failed gh_failed"].body.last_refresh,
          at: new Date(now - 61_000).toISOString(),
        },
      };
      await answer({
        status: 202,
        etag: null,
        body: { pulls: { ...outage, refreshing: true, rows: [] } },
      });
      const retryMessage =
        "GitHub CLI could not complete the request. Showing the pull requests last loaded.";
      const assertRetry = () => {
        assert(message.textContent === retryMessage, "the outage text stays visible");
        assert(live[0].textContent === "", "only the shared status announces the outage");
        assert(!connectionText.classList.contains("mb-delayed-loading"), "nothing waits to appear");
        assert(spinner.hidden, "no spinner over the cached rows");
        assert(
          message.classList.contains("mb-refreshing") &&
            message.classList.contains("mb-refreshing-muted") &&
            connectionText.getAttribute("aria-busy") === "true" &&
            connection.getAttribute("aria-busy") === null,
          "the outage breathes, muted, and its text, not the row's Refresh, is busy",
        );
      };
      assertRetry();
      // The list's part asks nothing while the passive retry runs: the retry is already the ask.
      const askedDuringRetry = answers.length;
      await lent.get("pulls")();
      assert(answers.length === askedDuringRetry, "the list's refresh waits for the retry");
      story["a passive retry over cached rows breathes the announced outage, with no spinner"] =
        retryMessage;
      assert(browserFailures.length === 0, "semantic failures belong to the backend job event");
      if (visibility) {
        window.requestAnimationFrame = () => 1;
        window.cancelAnimationFrame = () => {};
        mounted.setShown(false);
        assert(operationalHost.hidden, "a hidden Pulls tab releases the operational surface");
        mounted.setShown(true);
        await settle();
        const returnedReadAt = answers.findIndex(
          (pending) =>
            pending.route.split("?")[0] === "/api/plugin/github/pulls" &&
            !pending.init.signal?.aborted,
        );
        assert(returnedReadAt >= 0, "returning to Pulls revalidates the cached list");
        const [returnedRead] = answers.splice(returnedReadAt, 1);
        returnedRead.resolve({ status: 304, headers: { get: () => null }, json: async () => null });
        await settle();
        assert(
          !operationalHost.hidden && !connection.hidden && message.textContent === retryMessage,
          "returning to an unchanged cached outage restores its operational status",
        );
        const returned = message.textContent;
        mounted.dispose();
        mounted.setShown(true);
        assert(operationalHost.hidden, "a disposed panel cannot restore an operational status");
        return { hiddenWhileAway: true, returned, unchangedRead: 304, disposed: true };
      }
      const beforeRecovery = list.childNodes.length;
      const nextRead = [...timers.entries()].find(([, timer]) => timer.delayMs === FAST_POLL_MS);
      assert(nextRead !== undefined, "a retrying list keeps its poll");
      timers.delete(nextRead[0]);
      nextRead[1].callback();
      await settle();
      await answer({ status: 200, etag: null, body: { invalid: "<private response>" } });
      assert(
        browserFailures.length === 1 && browserFailures[0].subject === lastResponse,
        "an invalid successful response retains the original response for correlation",
      );
      assert(
        JSON.stringify(browserFailures[0].detail) ===
          JSON.stringify({
            action: "refresh",
            scope: "github.pulls",
            code: "invalid_response",
          }),
        "browser diagnostics contain only typed operation metadata",
      );
      const settledRead = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
      assert(settledRead !== undefined, "a failed read keeps polling the active operation");
      timers.delete(settledRead[0]);
      settledRead[1].callback();
      await settle();
      await answer({
        status: 200,
        etag: null,
        body: {
          ...outage,
          refreshing: false,
          last_refresh: { ...outage.last_refresh, at: new Date(now).toISOString() },
        },
      });
      const retry = connection.childNodes[1];
      retry.focus();
      const requestsBeforeRetry = answers.length;
      retry.listeners.get("click")();
      await settle();
      assert(answers.length === requestsBeforeRetry + 1, "Retry starts exactly one operation");
      assert(
        retry.getAttribute("aria-disabled") === "true" && document.activeElement === retry,
        "retrying retains keyboard focus and prevents a second operation",
      );
      retry.listeners.get("click")();
      assert(answers.length === requestsBeforeRetry + 1, "a busy Retry is inert");
      await answer({
        status: 200,
        etag: null,
        body: { pulls: { ...first.body, truncated: true, rows: [] } },
      });
      assert(
        operationalHost.hidden &&
          document.activeElement !== retry &&
          list.contains(document.activeElement),
        "successful recovery clears status and restores focus to the retained list",
      );
      assert(
        list.childNodes.length === beforeRecovery,
        "a failed read and recovery keep held rows",
      );
      const advisories = container.childNodes.filter((node) =>
        node.classList?.contains("github-pulls-advisory"),
      );
      assert(
        advisories.length === 1 &&
          advisories[0].classList.contains("notice") &&
          !operationalHost.contains(advisories[0]),
        "one content advisory stays with the list after the operation has recovered",
      );
      story["operational recovery"] = {
        heldRows: beforeRecovery,
        browserFailure: browserFailures[0].detail,
        retryKeptFocus: true,
        retryWasInert: true,
        focusReturnedToList: true,
        statusCleared: true,
        contentAdvisorySeparate: true,
      };
      // Reader-opened trees can all be expanded together. Closing them must apply the bound
      // immediately, without waiting for another tree to be created.
      const many = list.childNodes
        .filter((item) => Number(row(item).dataset.number) !== current)
        .slice(0, 12);
      // A press on a row's toggle toggles its files; a press elsewhere on the row opens it.
      const click = (item) =>
        list.listeners.get("click")({ target: change(item), preventDefault() {} });
      const retained = () =>
        list.childNodes.filter((item) =>
          item.childNodes.some(
            (child) =>
              child instanceof FakeElement && child.classList.contains("github-pull-files"),
          ),
        ).length;
      for (const item of many) {
        click(item);
      }
      for (const item of many.slice(0, -1)) {
        click(item);
      }
      const whileExpanded = retained();
      assert(
        whileExpanded === panel.MAX_HELD_TREES + 2,
        "expanded and current trees must survive trimming",
      );
      click(many.at(-1));
      const afterClosingAll = retained();
      assert(afterClosingAll === panel.MAX_HELD_TREES + 1, "closed trees must be bounded on close");
      assert(
        row(many[0]).getAttribute("aria-owns") === null,
        "the longest-closed tree must go first",
      );
      assert(row(shown).getAttribute("aria-owns") !== null, "the shown page's tree must remain");
      assert(
        row(many.at(-1)).getAttribute("aria-owns") !== null,
        "the most recently closed tree must remain",
      );
      story["closing twelve expanded trees enforces retention immediately"] = {
        whileExpanded,
        afterClosingAll,
      };
      mounted.dispose();
      story["disposed: what is left in the tab"] = container.childNodes.length;
      // With the host's toolbar, the filters are the tab's toolbar in the navigation's slot,
      // and the list starts with its status line; a disposed list leaves the slot.
      const slot = new FakeElement("div");
      const slotted = new FakeElement("div");
      const inSlot = panel.mountPullsPanel(
        slotted,
        {
          kind: "pull-request-list",
          pullsNav: {
            filter: "all",
            current: null,
            shown: true,
            refreshAhead: false,
            toolbar: slot,
            scrollRoot: null,
            open() {},
            file: null,
            fileHref: () => null,
            pageFor: () => null,
            onPageChange: () => () => {},
            filterChanged() {},
          },
        },
        mb,
      );
      await settle();
      assert(
        slot.childNodes.length === 1 &&
          slot.childNodes[0].classList.contains("github-pulls-filters"),
        "the filters fill the host's toolbar",
      );
      assert(
        slotted.childNodes[0].classList.contains("github-pulls-status") &&
          !slotted.childNodes.some((node) => node.classList?.contains("github-pulls-filters")),
        "the list under the toolbar starts with its status line",
      );
      inSlot.dispose();
      assert(slot.childNodes.length === 0, "a disposed list leaves the toolbar");
      // With the band under the toolbar too, as the shell draws it (server.py), the count
      // is the band's, outside the scroller that holds the list, so its rule
      // runs the pane's width and they stay in view while the list scrolls (mb-vgx3); a
      // disposed list leaves the band as it leaves the slot.
      const bandSlot = new FakeElement("div");
      const band = new FakeElement("div");
      const banded = new FakeElement("div");
      const inBand = panel.mountPullsPanel(
        banded,
        {
          kind: "pull-request-list",
          pullsNav: {
            filter: "all",
            current: null,
            shown: true,
            refreshAhead: false,
            toolbar: bandSlot,
            metadata: band,
            scrollRoot: null,
            open() {},
            file: null,
            fileHref: () => null,
            pageFor: () => null,
            onPageChange: () => () => {},
            filterChanged() {},
          },
        },
        mb,
      );
      await settle();
      const firstClass = (node) => node.className.split(" ")[0];
      story["with the host's toolbar and band: what each holds"] = {
        toolbar: bandSlot.childNodes.map(firstClass),
        band: band.childNodes.map(firstClass),
        tab: banded.childNodes.slice(0, 2).map(firstClass),
      };
      assert(
        band.childNodes.length === 1 &&
          band.childNodes[0].classList.contains("github-pulls-status"),
        "the count band contains no operational message",
      );
      assert(
        !banded.childNodes.some((node) => node.classList?.contains("nav-metadata")),
        "the list's container holds no metadata line",
      );
      inBand.dispose();
      story["with the host's toolbar and band: what each holds once disposed"] = {
        toolbar: bandSlot.childNodes.length,
        band: band.childNodes.length,
        tab: banded.childNodes.length,
      };
      assert(band.childNodes.length === 0, "a disposed list leaves the band");
      return story;
    } finally {
      Date.now = realNow;
      for (const [name, descriptor] of Object.entries(saved)) {
        if (descriptor === undefined) {
          delete globalThis[name];
        } else {
          Object.defineProperty(globalThis, name, descriptor);
        }
      }
    }
  }

  return { operationalStory, paintStory };
}

module.exports = { createPaintStories };
