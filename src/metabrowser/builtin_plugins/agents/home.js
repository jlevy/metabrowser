// The agents home: one page for the Claude Code, Codex, Antigravity, and Gemini CLI homes
// under a served folder.
//
// A folder view of the `folder` kind that the plugin offers only where `holds_homes`
// accepts the folder (manifest.toml), and that is then the folder's default. Its data is
// the `catalog`, `live`, `usage`, and `turn-activity` routes, each reached from a command
// line with `metab api` (docs/project/architecture/arch-views-models-routes.md).
//
// The home and its meter poll through `createPoller` while the view is active, and receive
// coalesced SSE invalidations (`plugin.event`) via a deduplicated `SessionMonitor` watch
// lease so newly appended usage facts and live status changes appear within seconds.

import { activityBars, ageText, progressView, sizeBars } from "./home-model.js";
import {
  browserClock,
  createPoller,
  isRetryable,
  LIVE_POLL_MS,
  PROGRESS_POLL_MS,
  progressRun,
} from "./poller.js";
import { sessionGroupsHtml } from "./session-rows.js";
import {
  agentLabel,
  countHtml,
  createWatchLease,
  ensureViewStyles,
  folderParam,
  joinGroups,
  openSessionLink,
  refusal,
  separatorHtml,
  sessionFile,
  titleOf,
} from "./support.js";
import { mountMeter } from "./usage-meter.js";

/** The most recent sessions the home lists before the full list. */
export const RECENT_ROWS = 8;

/** @typedef {import("./session-rows.js").SessionRow} SessionRow */

/**
 * @typedef {object} CatalogAnswer
 * @property {string} folder
 * @property {number} now
 * @property {ReadonlyArray<{agent: string, path: string, state: string, sessions: number, running: number, size_bytes: number, discover_limit_reached: boolean}>} homes
 * @property {{sessions: number, summarized: number, running: number, size_bytes: number, by_agent: Record<string, number>}} totals
 * @property {{buckets: ReadonlyArray<{lower: number, upper: number | null, count: number}>}} size_histogram
 * @property {ReadonlyArray<{day: string, sessions: number}>} per_day
 * @property {import("./home-model.js").Progress} progress
 * @property {{summary_pass_at: number | null}} freshness
 * @property {{state: string}} cache
 */

/**
 * @typedef {object} LiveRow
 * @property {string} agent
 * @property {string} session_id
 * @property {string} home
 * @property {string} group
 * @property {string | null} title
 * @property {string | null} name
 * @property {string | null} project
 * @property {ReadonlyArray<string>} models
 * @property {ReadonlyArray<string>} source_paths
 * @property {number | null} updated_at
 */

let sectionSequence = 0;

/**
 * Bounded per-SDK stale-while-revalidate snapshot cache so returning to an agents home
 * paints its last known catalog, totals, and rosters immediately instead of blank dashes.
 * Keyed by the `mb` instance so separate documents or test harnesses never share state.
 *
 * @typedef {{
 *   catalog: CatalogAnswer | null,
 *   live: ReadonlyArray<LiveRow>,
 *   recent: ReadonlyArray<SessionRow & {group: string}>,
 *   liveTotal: number | null,
 *   liveNow: number,
 * }} HomeSnapshot
 */
const MAX_HOME_SNAPSHOTS = 8;
/** @type {WeakMap<MetabrowserPublicSdk, Map<string, HomeSnapshot>>} */
const homeSnapshotsBySdk = new WeakMap();

/** @param {MetabrowserPublicSdk} mb */
function homeSnapshotStore(mb) {
  let map = homeSnapshotsBySdk.get(mb);
  if (!map) {
    map = new Map();
    homeSnapshotsBySdk.set(mb, map);
  }
  return map;
}

/** @param {MetabrowserPublicSdk} mb @param {string} folder @param {HomeSnapshot} snap */
function saveHomeSnapshot(mb, folder, snap) {
  const map = homeSnapshotStore(mb);
  map.delete(folder);
  map.set(folder, snap);
  while (map.size > MAX_HOME_SNAPSHOTS) {
    const oldest = map.keys().next().value;
    if (oldest === undefined) {
      break;
    }
    map.delete(oldest);
  }
}

/**
 * The Files Overview disclosure vocabulary, applied to already mounted content.
 * Collapsing changes visibility only: pollers, chart instances and control state survive.
 * @param {HTMLElement} section
 * @param {HTMLElement} heading
 * @param {HTMLElement} body
 */
export function bindSectionDisclosure(section, heading, body) {
  const sequence = ++sectionSequence;
  const toggle = heading.ownerDocument.createElement("button");
  toggle.type = "button";
  toggle.className = "agents-section-toggle section-disclosure-trigger disclosure-toggle";
  toggle.textContent = heading.textContent;
  toggle.id = `agents-section-toggle-${sequence}`;
  body.id = `agents-section-body-${sequence}`;
  toggle.setAttribute("aria-controls", body.id);
  section.setAttribute("aria-labelledby", toggle.id);
  let expanded = true;
  const apply = () => {
    toggle.setAttribute("aria-expanded", String(expanded));
    section.classList.toggle("agents-section-collapsed", !expanded);
    body.classList.toggle("agents-section-body-collapsed", !expanded);
    body.inert = !expanded;
  };
  const click = () => {
    expanded = !expanded;
    apply();
  };
  heading.replaceChildren(toggle);
  toggle.addEventListener("click", click);
  apply();
  return () => toggle.removeEventListener("click", click);
}

/** @param {MetabrowserPublicSdk} mb */
export function createHomeView(mb) {
  return Object.freeze({
    /** @param {HTMLElement} container @param {{path?: string}} ctx */
    render: (container, ctx) => mountHome(container, ctx, mb),
  });
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string}} ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountHome(container, ctx, mb) {
  const folder = folderParam(ctx.path);
  const clock = browserClock();
  const controller = new AbortController();
  let disposed = false;
  let suspended = false;
  const cachedHome = homeSnapshotStore(mb).get(folder) ?? null;
  /** @type {CatalogAnswer | null} */
  let catalog = cachedHome?.catalog ?? null;
  /** @type {ReadonlyArray<SessionRow & {group: string}>} */
  let recent = cachedHome?.recent ?? [];
  /** @type {ReadonlyArray<LiveRow>} */
  let live = cachedHome?.live ?? [];
  /** @type {number | null} */
  let liveTotal = cachedHome?.liveTotal ?? null;
  let liveKnown = cachedHome !== null && cachedHome.liveTotal !== null;
  let liveNow = cachedHome?.liveNow ?? Date.now() / 1000;
  /** @type {Set<() => void>} */
  const visibilityListeners = new Set();

  function rememberSnapshot() {
    if (catalog || liveKnown) {
      saveHomeSnapshot(mb, folder, { catalog, live, recent, liveTotal, liveNow });
    }
  }

  container.replaceChildren();
  const root = document.createElement("div");
  root.className = "agents-home";
  root.innerHTML = '<div class="agents-sections"></div>';
  container.append(root);
  const sections = /** @type {HTMLElement} */ (root.querySelector(".agents-sections"));
  const summaryPending = mb.createLoadingProgress("updating", "Session catalog details");
  const livePending = mb.createLoadingProgress("missing", "Active sessions");
  const recentPending = mb.createLoadingProgress("missing", "Recent sessions");
  const summaryCount = document.createElement("span");
  summaryCount.classList.add("agents-index-status");
  const summaryResult = document.createElement("span");
  summaryResult.setAttribute("role", "status");
  /** @type {HTMLElement | null} */
  let activeSummaryProgress = null;
  const cacheNote = document.createElement("span");
  cacheNote.className = "agents-muted";
  cacheNote.textContent = "Summaries are not saved, so they are read again after a restart.";

  const visible = () => !suspended && clock.isVisible() && mb.viewState.isActive(container);
  const subscribe = (/** @type {() => void} */ listener) => {
    const stopPage = clock.subscribeVisibility(listener);
    const stopView = mb.viewState.subscribeActive(container, listener);
    visibilityListeners.add(listener);
    return () => {
      stopPage();
      stopView();
      visibilityListeners.delete(listener);
    };
  };
  function notifyVisibility() {
    for (const listener of visibilityListeners) {
      listener();
    }
  }

  /** One section's slot, created on first paint so a repaint replaces its content only. */
  const slots = new Map();
  /** @type {Array<() => void>} */
  const disclosures = [];
  /** @type {ReturnType<typeof mountMeter> | undefined} */
  let meter;

  /** @param {string} name @param {string} className */
  function slot(name, className) {
    let element = slots.get(name);
    if (!element) {
      element = document.createElement("section");
      element.className = `agents-section ${className}`;
      sections.append(element);
      slots.set(name, element);
    }
    return element;
  }

  /** A stable heading and body: data refreshes replace only the body's contents.
   * @param {string} name @param {string} className @param {string} label
   * @param {string} [controls]
   */
  function sectionBody(name, className, label, controls = "") {
    const section = slot(name, className);
    if (!section.firstChild) {
      section.innerHTML =
        `<div class="agents-heading-row agents-disclosure-head"><h3 class="section-heading agents-heading">${mb.escapeHtml(label)}</h3>${controls}</div>` +
        '<div class="agents-section-body"></div>';
      const heading = /** @type {HTMLElement} */ (section.querySelector(".agents-heading"));
      const body = /** @type {HTMLElement} */ (section.querySelector(".agents-section-body"));
      disclosures.push(bindSectionDisclosure(section, heading, body));
    }
    return /** @type {HTMLElement} */ (section.querySelector(".agents-section-body"));
  }

  /** Meter renderers keep their mounted elements while the home supplies disclosures. */
  function discloseMeter() {
    const meterRoot = slots.get("meter");
    if (!meterRoot || meterRoot.hidden) {
      return;
    }
    /** @type {Array<[string, string[]]>} */
    const meterSections = [
      ["agents-meter-head", ["agents-meter-lanes", "agents-meter-coverage"]],
      ["agents-meter-history-head", ["agents-meter-history", "agents-turn-activity"]],
    ];
    for (const [headerClass, contentClasses] of meterSections) {
      const header = /** @type {HTMLElement | null} */ (meterRoot.querySelector(`.${headerClass}`));
      if (!header) {
        continue;
      }
      const section = document.createElement("section");
      section.className = "agents-disclosure-section";
      const body = document.createElement("div");
      body.className = "agents-section-body";
      header.before(section);
      header.classList.add("agents-heading-row", "agents-disclosure-head");
      section.append(header, body);
      for (const className of contentClasses) {
        const element = meterRoot.querySelector(`.${className}`);
        if (element) {
          body.append(element);
        }
      }
      const heading = /** @type {HTMLElement | null} */ (header.querySelector(".agents-heading"));
      if (heading) {
        disclosures.push(bindSectionDisclosure(section, heading, body));
      }
    }
  }

  slot("head", "agents-head").innerHTML =
    '<h2 class="agents-title page-heading">Agents</h2><ul class="agents-homes"></ul>';
  const homeFacts = /** @type {HTMLElement} */ (root.querySelector(".agents-homes"));

  function paintTotals() {
    const esc = (/** @type {string} */ value) => mb.escapeHtml(value);
    const totals = catalog?.totals;
    const stat = (/** @type {string} */ label, /** @type {string} */ value) =>
      '<div class="agents-stat">' +
      `<span class="agents-stat-label">${esc(label)}</span>` +
      `<span class="agents-stat-value">${value}</span></div>`;
    const byAgent = Object.entries(totals?.by_agent ?? {}).map(
      ([agent, count]) => `${agentLabel(agent)} ${mb.formatInteger(count)}`,
    );
    slot("totals", "agents-totals").innerHTML =
      '<div class="agents-stats">' +
      stat("Sessions", totals ? esc(mb.formatInteger(totals.sessions)) : "—") +
      stat(
        "Active",
        `<span class="agents-active-count">${liveTotal === null ? "—" : esc(mb.formatInteger(liveTotal))}</span>`,
      ) +
      stat("Size on disk", totals ? esc(mb.formatSize(totals.size_bytes)) : "—") +
      stat(
        "By agent",
        byAgent.length
          ? `<span data-tip-text="${esc(byAgent.join(", "))}">${byAgent.map(esc).join(separatorHtml(mb))}</span>`
          : "—",
      ) +
      "</div>";
  }

  function paintCatalog() {
    if (!catalog) {
      return;
    }
    const answer = catalog;
    meter?.showTurnActivity(answer.homes.some((home) => home.agent === "codex"));
    const esc = (/** @type {string} */ value) => mb.escapeHtml(value);
    // The served folder's own home has the path "", which names nothing to show.
    const homes = answer.homes
      .map((home) => {
        const where = home.path && home.path !== "." ? esc(home.path) : "";
        const counts = countHtml(mb, [
          { number: mb.formatInteger(home.sessions) },
          home.sessions === 1 ? " session" : " sessions",
          { punctuation: "," },
          " ",
          { number: mb.formatSize(home.size_bytes) },
        ]);
        const identity = joinGroups(mb, [
          `<span class="agents-agent">${esc(agentLabel(home.agent))}</span>`,
          where ? `<span class="agents-home-path">${where}</span>` : "",
        ]);
        const limited = home.discover_limit_reached ? " · Newest threads only" : "";
        return (
          '<li class="agents-home-item">' +
          `<span class="agents-home-identity"${where ? ` data-tip-text="${where}"` : ""}>${identity}</span>` +
          `<span class="agents-muted agents-home-facts">${counts}${limited}</span></li>`
        );
      })
      .join("");
    homeFacts.innerHTML = homes;
    paintTotals();
    paintProgress(answer);

    const activity = activityBars(answer.per_day, answer.now);
    const bars = activity.bars
      .map(
        (bar) =>
          `<li class="agents-bar" style="--agents-bar-size: ${bar.sessions ? `max(2px, ${(bar.height * 100).toFixed(1)}%)` : "0px"}" ` +
          `data-tip-text="${esc(bar.day)}: ${esc(mb.formatInteger(bar.sessions))} sessions"></li>`,
      )
      .join("");
    sectionBody("activity", "agents-activity", "Sessions per day").innerHTML =
      `<ol class="agents-bars" aria-label="Sessions started per day, oldest first">${bars}</ol>` +
      (activity.total === 0
        ? '<p class="agents-muted agents-activity-description">No sessions started in this window.</p>'
        : `<p class="agents-muted agents-activity-description">${esc(activity.bars[0].day)} to ${esc(activity.bars[activity.bars.length - 1].day)} · Peak ${esc(mb.formatInteger(activity.peak))}</p>`);

    const sizes = sizeBars(answer.size_histogram.buckets, mb.formatSize);
    sectionBody("sizes", "agents-sizes", "Session sizes").innerHTML =
      sizes.bars.length === 0
        ? '<p class="agents-empty">No sessions yet.</p>'
        : '<ol class="agents-histogram" aria-label="Sessions by size on disk">' +
          sizes.bars
            .map(
              (bar) =>
                '<li class="agents-histogram-row">' +
                `<span class="agents-histogram-label">${esc(bar.label)}</span>` +
                `<span class="agents-histogram-track">${bar.count > 0 ? `<span class="agents-histogram-fill" style="--agents-bar-size: ${(bar.height * 100).toFixed(1)}%"></span>` : ""}</span>` +
                `<span class="agents-histogram-count">${esc(mb.formatInteger(bar.count))}</span></li>`,
            )
            .join("") +
          "</ol>";
    paintRecent();
    reorder();
  }

  function paintProgress(/** @type {CatalogAnswer | null} */ answer) {
    const view = answer
      ? progressView(answer.progress, mb.formatInteger)
      : { phase: "scanning", text: "", ariaLabel: "Session catalog", done: 0, total: 0 };
    const fresh = answer?.freshness.summary_pass_at;
    const busy = view.phase === "scanning" || view.phase === "summarizing";
    const freshness =
      view.phase === "complete" && fresh && answer ? ` Checked ${ageText(fresh, answer.now)}.` : "";
    const element = slot("progress", "agents-progress");
    element.setAttribute("data-phase", view.phase);
    const measured = busy && (answer?.progress.total ?? 0) > 0;
    summaryResult.hidden = busy;
    cacheNote.hidden = answer?.cache.state !== "unavailable";
    if (!busy && summaryResult.textContent !== view.text + freshness) {
      summaryResult.textContent = view.text + freshness;
    }
    if (!summaryResult.parentNode) {
      element.append(summaryResult, cacheNote);
    }
    if (measured && answer) {
      mb.renderIndexProgress(
        summaryCount,
        {
          label: view.ariaLabel || "Session catalog details",
          count: view.done ?? 0,
          total: view.total ?? answer.progress.total,
          unit: "session",
          verb: "checked",
          showUnit: true,
        },
        { delayed: true },
      );
    } else if (
      busy &&
      view.ariaLabel &&
      summaryPending.getAttribute("aria-label") !== view.ariaLabel
    ) {
      summaryPending.setAttribute("aria-label", view.ariaLabel);
    }
    const next = measured ? summaryCount : busy ? summaryPending : null;
    if (next !== activeSummaryProgress) {
      activeSummaryProgress?.remove();
      if (next) {
        cacheNote.before(next);
      }
      activeSummaryProgress = next;
    }
  }

  /** @param {HTMLElement} list @param {string} rows */
  function updateSessionRows(list, rows) {
    const focused = list.ownerDocument.activeElement;
    const path = list.contains(focused) ? focused?.getAttribute("data-agents-open") : null;
    list.innerHTML = rows;
    if (path) {
      const match = Array.from(list.querySelectorAll("a[data-agents-open]")).find(
        (anchor) => anchor.getAttribute("data-agents-open") === path,
      );
      if (match instanceof HTMLElement) {
        match.focus({ preventScroll: true });
      }
    }
  }

  function paintRecent() {
    const list = sectionBody(
      "recent",
      "agents-recent",
      "Recent sessions",
      '<button type="button" class="btn" data-agents-all-sessions>All sessions</button>',
    );
    list.classList.add("agents-recent-rows");
    if (liveTotal === null) {
      if (!liveKnown) {
        if (!list.contains(recentPending)) {
          const holder = document.createElement("div");
          holder.className = "agents-empty";
          holder.append(recentPending);
          list.replaceChildren(holder);
        }
        return;
      }
      updateSessionRows(list, '<p class="agents-empty">Recent sessions unavailable.</p>');
      return;
    }
    if (recent.length === 0 && !catalog?.progress.complete) {
      if (!list.contains(recentPending)) {
        const holder = document.createElement("div");
        holder.className = "agents-empty";
        holder.append(recentPending);
        list.replaceChildren(holder);
      }
      return;
    }
    const rows = sessionGroupsHtml(
      mb,
      recent.map((row) => ({
        agent: row.agent,
        session_id: row.session_id,
        home: row.home,
        group: row.group,
        title: titleOf(row),
        path: sessionFile(row),
        at: row.last_activity,
        project: row.project,
        models: row.models,
        status: null,
      })),
      {
        label: "Recent sessions",
        empty: "No recent sessions.",
        now: liveNow,
      },
    );
    updateSessionRows(list, rows);
  }

  function paintLive() {
    const body = sectionBody("live", "agents-live", "Active sessions");
    if (!body.firstChild) {
      body.innerHTML =
        '<p class="agents-muted agents-live-note">Verified agent processes, presence locks, and recent activity.</p>' +
        '<div class="agents-live-rows"></div>';
    }
    const list = /** @type {HTMLElement} */ (body.querySelector(".agents-live-rows"));
    if (liveTotal === null) {
      if (!liveKnown) {
        if (!list.contains(livePending)) {
          const holder = document.createElement("div");
          holder.className = "agents-empty";
          holder.append(livePending);
          list.replaceChildren(holder);
        }
        return;
      }
      updateSessionRows(list, '<p class="agents-empty">Activity unavailable.</p>');
      return;
    }
    const rows = sessionGroupsHtml(
      mb,
      live.map((row) => ({
        agent: row.agent,
        session_id: row.session_id,
        home: row.home,
        group: row.group,
        title: row.name || titleOf(row),
        path: sessionFile(row),
        at: row.updated_at,
        project: row.project,
        models: row.models,
        status: null,
      })),
      { label: "Active sessions", empty: "No active sessions.", now: liveNow },
    );
    updateSessionRows(list, rows);
  }

  /** The sections' order is fixed, whichever answer arrived first. Progress sits right
   * under the heading so session crawl counts stay visible above the fold. */
  function reorder() {
    let index = 0;
    for (const name of [
      "head",
      "progress",
      "meter",
      "totals",
      "activity",
      "sizes",
      "live",
      "recent",
    ]) {
      const element = slots.get(name);
      if (element) {
        const previous = sections.children.item(index++);
        if (element !== previous) {
          sections.insertBefore(element, previous);
        }
      }
    }
  }

  /** @param {unknown} error */
  function paintError(error) {
    if (disposed || controller.signal.aborted) {
      return;
    }
    const { message } = refusal(error);
    slot("error", "agents-error").innerHTML =
      `<div class="notice" data-severity="error" role="alert">${mb.escapeHtml(message)}</div>`;
  }

  /** @param {AbortSignal} signal */
  async function loadCatalog(signal) {
    const hadSessions = (catalog?.totals.sessions ?? 0) > 0;
    const answer = await mb.fetchPluginData("agents", "catalog", { folder }, { signal });
    if (signal.aborted || disposed) {
      return null;
    }
    catalog = /** @type {CatalogAnswer} */ (/** @type {unknown} */ (answer));
    liveNow = catalog.now;
    rememberSnapshot();
    slots.get("error")?.remove();
    slots.delete("error");
    mb.perf.measure(
      catalog.progress.complete ? "startup:agentsCatalogComplete" : "startup:agentsCatalogPartial",
      paintCatalog,
    );
    if (!liveStarted) {
      startLiveOnce();
    } else if (!hadSessions && catalog.totals.sessions > 0 && recent.length === 0) {
      livePoll.nudge();
    }
    return catalog;
  }

  /** @param {AbortSignal} signal */
  async function loadLive(signal) {
    const answer = await mb.fetchPluginData("agents", "live", { folder }, { signal });
    if (signal.aborted || disposed) {
      return;
    }
    live = /** @type {ReadonlyArray<LiveRow>} */ (answer.sessions ?? []);
    const roster = /** @type {{sessions?: ReadonlyArray<SessionRow & {group: string}>}} */ (
      /** @type {unknown} */ (answer.recent ?? {})
    );
    recent = roster.sessions ?? [];
    liveTotal = typeof answer.total === "number" ? answer.total : live.length;
    const activeCount = slots.get("totals")?.querySelector(".agents-active-count");
    if (activeCount) {
      activeCount.textContent = mb.formatInteger(liveTotal);
    }
    liveKnown = true;
    liveNow = typeof answer.now === "number" ? answer.now : Date.now() / 1000;
    rememberSnapshot();
    mb.perf.measure("startup:agentsLiveRoster", () => {
      paintLive();
      paintRecent();
    });
  }

  const progressPoll = createPoller({
    ...clock,
    isVisible: visible,
    subscribeVisibility: subscribe,
    intervalMs: PROGRESS_POLL_MS,
    run: progressRun(loadCatalog),
  });
  const livePoll = createPoller({
    ...clock,
    isVisible: visible,
    subscribeVisibility: subscribe,
    intervalMs: LIVE_POLL_MS,
    run: (signal) => loadLive(signal),
  });

  async function startLive() {
    try {
      await loadLive(controller.signal);
    } catch (_error) {
      if (disposed) {
        return;
      }
      liveKnown = true;
      paintLive();
      paintRecent();
    }
    if (!disposed) {
      livePoll.start();
    }
  }

  let liveStarted = false;
  function startLiveOnce() {
    if (!liveStarted && !disposed) {
      liveStarted = true;
      void startLive();
    }
  }

  let catalogStarted = false;
  function startCatalogOnce() {
    if (!catalogStarted && !disposed) {
      catalogStarted = true;
      void startCatalog();
    }
  }

  async function startCatalog() {
    try {
      const answer = await loadCatalog(controller.signal);
      if (answer && !answer.progress.complete) {
        progressPoll.start();
      }
    } catch (error) {
      paintError(error);
      if (isRetryable(error)) {
        progressPoll.start();
      } else if (!disposed) {
        homeSnapshotStore(mb).delete(folder);
        catalog = null;
        recent = [];
        live = [];
        liveTotal = null;
        liveKnown = true;
        homeFacts.replaceChildren();
        paintTotals();
        paintLive();
        paintRecent();
        slots.get("progress")?.remove();
        slots.delete("progress");
      }
    }
  }

  const watchLease = createWatchLease(
    { scope: "home", folder },
    { isVisible: visible, subscribeVisibility: subscribe },
  );
  const unsubEvents = mb.subscribePluginEvents?.("agents", "update", (payload) => {
    if (disposed || !visible()) {
      return;
    }
    const detail =
      /** @type {{folder?: unknown, catalog_changed?: unknown, live_changed?: unknown, facts_delta?: unknown}} */ (
        payload ?? {}
      );
    if (typeof detail.folder === "string" && detail.folder !== folder) {
      return;
    }
    if (detail.catalog_changed === true) {
      progressPoll.nudge();
    }
    if (detail.live_changed === true) {
      livePoll.nudge();
    }
    if (typeof detail.facts_delta === "number" && detail.facts_delta > 0) {
      meter?.nudge();
    }
  });

  const ready = mb.perf.measureAsync("startup:agentsOverview", async () => {
    await ensureViewStyles();
    if (disposed) {
      return;
    }
    meter = mountMeter(slot("meter", "agents-meter"), mb, folder, {
      ...clock,
      isVisible: visible,
      subscribeVisibility: subscribe,
    });
    discloseMeter();
    if (catalog) {
      paintCatalog();
      paintLive();
    } else {
      paintTotals();
      paintProgress(null);
      paintLive();
      paintRecent();
      reorder();
    }
    if (!suspended) {
      startCatalogOnce();
    }
  });

  /** @param {MouseEvent} event */
  function onClick(event) {
    if (openSessionLink(mb, event, container)) {
      return;
    }
    const target = /** @type {Element | null} */ (event.target);
    if (target?.closest?.("[data-agents-all-sessions]")) {
      void mb.navigation.open({ path: folder }, { viewId: "agent-sessions" });
    }
  }
  container.addEventListener("click", onClick);

  return Object.freeze({
    ready,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      notifyVisibility();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      notifyVisibility();
      if (!catalogStarted) {
        startCatalogOnce();
      } else if (!progressPoll.state().inFlight) {
        progressPoll.nudge();
      }
      if (liveStarted && !livePoll.state().inFlight) {
        livePoll.nudge();
      }
      meter?.refreshIfIdle();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      watchLease.dispose();
      unsubEvents?.();
      controller.abort();
      progressPoll.dispose();
      livePoll.dispose();
      meter?.dispose();
      for (const dispose of disclosures) {
        dispose();
      }
      container.removeEventListener("click", onClick);
      slots.clear();
      container.replaceChildren();
    },
  });
}
