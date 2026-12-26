// Cloud Status & Activity popover (shell-tools, 0 eager startup bytes).
//
// Two-plane health model:
//   Plane A — browser to the local Metabrowser server (EventSource state + local fetch
//             reachability). When Plane A is unreachable, the level is "disconnected".
//   Plane B — local Metabrowser server to upstream origins (GET /api/health, browser
//             navigator.onLine, and plugin health providers registered via
//             `metabrowser.objects.registerHealthProvider`).
//
// Plain local folder invariant: on `mode === "folder"` with no remote providers,
// `navigator.onLine === false` keeps the level "online" as long as Plane A is healthy.
//
// Pure functions (`describeHealth`, `scaleActivityBars`, `renderHealthTooltipHtml`,
// `createHealthMonitor`, `mountNetworkStatusControl`) are exposed on
// `window.MetabrowserHealthStatus` and exercised browserlessly in
// `tests/dom/health-status-session.js`.

(() => {
  const HEALTH_ROUTE = "/api/health";
  const CONNECTIVITY_ROUTE = "/api/source/connectivity";
  const FAILURES_ROUTE = "/api/event-log/failures";
  const GH_REQUESTS_ROUTE = "/api/plugin/github/gh-requests";

  const LIVE_POLL_MS = 1000;
  const IDLE_POLL_MS = 10000;
  const FOLDER_POLL_MS = 30000;
  const HEADER_BAR_COUNT = 12;
  const POPOVER_BAR_COUNT = 24;
  const PENDING_PROVIDERS_KEY = Symbol.for("metabrowser.pendingHealthProviders");

  /**
   * @typedef {"online" | "degraded" | "offline" | "disconnected"} HealthLevel
   * @typedef {"ok" | "reconnecting" | "unreachable"} SseState
   * @typedef {"folder" | "checkout" | "mirror"} SourceMode
   * @typedef {"errors" | "timeline" | "kinds" | "latency" | "github"} PopoverTab
   * @typedef {"idle" | "local" | "upstream" | "error"} ActivityBarKind
   * @typedef {{
   *   id: string,
   *   level: HealthLevel | "unknown",
   *   summary?: string,
   *   last_ok_at?: string | null,
   *   refreshing?: boolean,
   *   reset_at?: string | null,
   *   consecutive_failures?: number,
   *   dependsOnRemote?: boolean,
   * }} HealthSubsystem
   * @typedef {{
   *   state?: string,
   *   cause?: string | null,
   *   manual_offline?: boolean,
   *   constrained?: boolean,
   *   recovery_epoch?: number,
   *   hosts?: Record<string, unknown>,
   * }} ConnectivitySnapshot
   * @typedef {{
   *   bucket_s?: number,
   *   window_s?: number,
   *   in_flight?: { upstream?: number, local?: number, names?: ReadonlyArray<string> },
   *   buckets?: ReadonlyArray<ReadonlyArray<number>>,
   * }} ActivitySnapshot
   * @typedef {{
   *   level?: string,
   *   mode?: SourceMode,
   *   connectivity?: ConnectivitySnapshot,
   *   subsystems?: ReadonlyArray<HealthSubsystem>,
   *   activity?: ActivitySnapshot,
   *   event_log?: { state?: string, summary?: string },
   * }} ServerHealthSnapshot
   * @typedef {{
   *   sseState?: SseState,
   *   localServerReachable?: boolean,
   *   serverHealth?: ServerHealthSnapshot | null,
   *   navigatorOnline?: boolean,
   *   providers?: ReadonlyArray<HealthSubsystem>,
   *   refreshing?: boolean,
   * }} DescribeHealthInput
   * @typedef {{
   *   level: HealthLevel,
   *   label: string,
   *   ariaLabel: string,
   *   summary: string,
   *   detailLines: ReadonlyArray<string>,
   *   manualOffline: boolean,
   *   defaultTab: "errors" | "timeline",
   *   mode: SourceMode,
   *   inFlight: Readonly<{ upstream: number, local: number, names: ReadonlyArray<string> }>,
   *   subsystems: ReadonlyArray<HealthSubsystem>,
   *   connectivity: Readonly<{
   *     state: string,
   *     cause: string | null,
   *     manual_offline: boolean,
   *     constrained: boolean,
   *     recovery_epoch: number,
   *   }>,
   *   eventLog: Readonly<{ state: string, summary: string }>,
   * }} DescribedHealth
   * @typedef {{
   *   height: number,
   *   kind: ActivityBarKind,
   *   upstreamOk: number,
   *   upstreamErr: number,
   *   localReq: number,
   *   bytes: number,
   * }} ScaledActivityBar
   * @typedef {DescribedHealth & {
   *   serverHealth: ServerHealthSnapshot | null,
   *   buckets: ReadonlyArray<ReadonlyArray<number>>,
   *   refreshing: boolean,
   *   popoverOpen: boolean,
   * }} HealthMonitorSnapshot
   * @typedef {{
   *   fetch?: typeof fetch,
   *   setTimeout?: typeof setTimeout,
   *   clearTimeout?: typeof clearTimeout,
   *   now?: () => number,
   *   isHidden?: () => boolean,
   *   isNavigatorOnline?: () => boolean,
   *   subscribeSseState?: ((cb: (state: SseState) => void) => () => void) | null,
   *   initialSseState?: SseState,
   *   subscribeWindowEvents?: ((handlers: {
   *     onOnline: () => void,
   *     onOffline: () => void,
   *     onVisibilityChange: () => void,
   *     onHealthUpdate?: (payload: ServerHealthSnapshot) => void,
   *   }) => () => void) | null,
   *   idlePollMs?: number,
   *   livePollMs?: number,
   *   folderPollMs?: number,
   * }} HealthMonitorDeps
   * @typedef {{
   *   refresh(): void,
   *   setView(view: "errors" | "timeline" | "kinds" | "latency"): void,
   *   setFilter(filter: "network" | "all"): void,
   *   getView(): string,
   *   getFilter(): "network" | "all",
   *   dispose(): void,
   * }} LiveMinibrowserHandle
   * @typedef {{
   *   mountLiveMinibrowser?: (
   *     container: HTMLElement,
   *     options?: {
   *       view?: "errors" | "timeline" | "kinds" | "latency",
   *       filter?: "network" | "all",
   *       limit?: number,
   *       showFilterToggle?: boolean,
   *       onViewChange?: (view: "errors" | "timeline" | "kinds" | "latency") => void,
   *       onFilterChange?: (filter: "network" | "all") => void,
   *     },
   *   ) => LiveMinibrowserHandle,
   * }} EventLogPluginExports
   * @typedef {{
   *   doc?: Document,
   *   win?: Window,
   *   monitor?: ReturnType<typeof createHealthMonitor>,
   *   monitorDeps?: HealthMonitorDeps,
   *   fetch?: typeof fetch,
   *   loadEventLogPlugin?: () => Promise<EventLogPluginExports>,
   *   githubEnabled?: boolean,
   *   openCommand?: string,
   * }} MountNetworkStatusDeps
   */

  /** @returns {Record<string | symbol, unknown>} */
  function hostBag() {
    return /** @type {Record<string | symbol, unknown>} */ (/** @type {unknown} */ (window));
  }

  /** @param {unknown} value */
  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /** @param {unknown} value @returns {Record<string, unknown>} */
  function asRecord(value) {
    return value !== null && typeof value === "object"
      ? /** @type {Record<string, unknown>} */ (value)
      : {};
  }

  /** @param {unknown} value */
  function nonNegative(value) {
    return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
  }

  /** @param {unknown} value @returns {SourceMode} */
  function normalizeMode(value) {
    if (value === "mirror" || value === "checkout" || value === "folder") {
      return value;
    }
    return "folder";
  }

  /** @param {unknown} value @returns {HealthLevel | "unknown"} */
  function normalizeSubsystemLevel(value) {
    if (
      value === "online" ||
      value === "degraded" ||
      value === "offline" ||
      value === "disconnected"
    ) {
      return value;
    }
    if (value === "manual_offline") {
      return "offline";
    }
    return "unknown";
  }

  /**
   * Normalize one subsystem or registered provider record.
   *
   * @param {unknown} raw
   * @param {string} [fallbackId]
   * @returns {HealthSubsystem | null}
   */
  function normalizeSubsystem(raw, fallbackId) {
    const rec = asRecord(raw);
    const id = typeof rec.id === "string" && rec.id ? rec.id : (fallbackId ?? "");
    if (!id) {
      return null;
    }
    /** @type {HealthSubsystem} */
    const item = {
      id,
      level: normalizeSubsystemLevel(rec.level),
      summary: typeof rec.summary === "string" ? rec.summary : "",
      last_ok_at: typeof rec.last_ok_at === "string" ? rec.last_ok_at : null,
      refreshing: rec.refreshing === true,
      reset_at: typeof rec.reset_at === "string" ? rec.reset_at : null,
      consecutive_failures: nonNegative(rec.consecutive_failures),
      dependsOnRemote: rec.dependsOnRemote === true,
    };
    return Object.freeze(item);
  }

  /**
   * Pure two-plane health aggregation.
   *
   * Precedence:
   *   1. Plane A unreachable (SSE unreachable or local fetch failure) -> "disconnected"
   *   2. Remote-dependent mode (mode !== "folder" or any provider depends on remote) AND
   *      (manual offline, server offline, navigator offline, or remote subsystem offline) -> "offline"
   *   3. Plane A reconnecting, remote server degraded, or any subsystem/provider degraded -> "degraded"
   *   4. Otherwise -> "online"
   *
   * @param {DescribeHealthInput | null | undefined} input
   * @returns {DescribedHealth}
   */
  function describeHealth(input) {
    const opts = input ?? {};
    const serverHealth = opts.serverHealth ?? null;
    const mode = normalizeMode(serverHealth?.mode);
    const sseState = opts.sseState ?? "ok";
    const planeAUnreachable = sseState === "unreachable" || opts.localServerReachable === false;
    const planeAReconnecting = !planeAUnreachable && sseState === "reconnecting";

    /** @type {HealthSubsystem[]} */
    const serverSubsystems = [];
    if (Array.isArray(serverHealth?.subsystems)) {
      for (const entry of serverHealth.subsystems) {
        const parsed = normalizeSubsystem(entry);
        if (parsed) {
          serverSubsystems.push(parsed);
        }
      }
    }
    /** @type {HealthSubsystem[]} */
    const providerSubsystems = [];
    if (Array.isArray(opts.providers)) {
      for (const entry of opts.providers) {
        const parsed = normalizeSubsystem(entry);
        if (parsed) {
          providerSubsystems.push(parsed);
        }
      }
    }
    const allSubsystems = [...serverSubsystems, ...providerSubsystems];
    const hasRemoteProvider = providerSubsystems.some((entry) => entry.dependsOnRemote === true);
    const usesRemote = mode !== "folder" || hasRemoteProvider;

    const connRaw = serverHealth?.connectivity ?? {};
    const manualOffline =
      connRaw.manual_offline === true || serverHealth?.level === "manual_offline";
    const serverState =
      typeof connRaw.state === "string" && connRaw.state
        ? connRaw.state
        : typeof serverHealth?.level === "string" && serverHealth.level
          ? serverHealth.level
          : "online";
    const navOffline = opts.navigatorOnline === false;
    const serverOffline = serverState === "offline" || serverHealth?.level === "offline";
    const serverDegraded = serverState === "degraded" || serverHealth?.level === "degraded";
    const anyRemoteSubsystemOffline = allSubsystems.some(
      (entry) => entry.level === "offline" && (mode !== "folder" || entry.dependsOnRemote === true),
    );
    const anySubsystemDegraded = allSubsystems.some(
      (entry) => entry.level === "degraded" || entry.level === "disconnected",
    );

    /** @type {HealthLevel} */
    let level = "online";
    if (planeAUnreachable) {
      level = "disconnected";
    } else if (
      usesRemote &&
      (manualOffline || serverOffline || navOffline || anyRemoteSubsystemOffline)
    ) {
      level = "offline";
    } else if (planeAReconnecting || (usesRemote && serverDegraded) || anySubsystemDegraded) {
      level = "degraded";
    }

    const rawInFlight = serverHealth?.activity?.in_flight;
    const inFlightUpstream = nonNegative(rawInFlight?.upstream);
    const inFlightLocal = nonNegative(rawInFlight?.local);
    const inFlightNames = Array.isArray(rawInFlight?.names)
      ? rawInFlight.names.filter((name) => typeof name === "string" && name.length > 0).slice(0, 6)
      : [];

    const eventLogRaw = serverHealth?.event_log;
    const eventLogState =
      typeof eventLogRaw?.state === "string" && eventLogRaw.state ? eventLogRaw.state : "ready";
    const eventLogSummary =
      typeof eventLogRaw?.summary === "string" && eventLogRaw.summary
        ? eventLogRaw.summary
        : eventLogState === "off"
          ? "Event recording is off."
          : eventLogState === "paused"
            ? "Event recording is paused."
            : "Recording activity events.";

    let label = "Online";
    let ariaLabel = "Network and logs (online)";
    let summary =
      mode === "folder" ? "Connected to this local folder." : "Connected and up to date.";

    if (level === "disconnected") {
      label = "Server disconnected";
      ariaLabel = "Network and logs (server disconnected)";
      summary = "The local Metabrowser server is not responding.";
    } else if (level === "offline") {
      if (manualOffline) {
        label = "Working offline";
        ariaLabel = "Network and logs (working offline)";
        summary = "Working offline. Local files stay available.";
      } else {
        label = "Offline";
        ariaLabel = "Network and logs (offline)";
        summary = "Remote updates are unavailable. Local files stay available.";
      }
    } else if (level === "degraded") {
      if (planeAReconnecting) {
        label = "Reconnecting";
        ariaLabel = "Network and logs (reconnecting)";
        summary = "Reconnecting to the local Metabrowser server.";
      } else {
        label = "Degraded";
        ariaLabel = "Network and logs (degraded)";
        summary = "Some remote updates are slow or unavailable.";
      }
    }

    /** @type {string[]} */
    const detailLines = [];
    if (inFlightUpstream > 0 || opts.refreshing === true) {
      detailLines.push("Remote updates in progress.");
    } else if (inFlightLocal > 0) {
      detailLines.push("Reading local project data.");
    }
    for (const subsystem of allSubsystems) {
      if (detailLines.length >= 2) {
        break;
      }
      if (subsystem.level !== "online" && subsystem.summary) {
        detailLines.push(subsystem.summary);
      }
    }

    return Object.freeze({
      level,
      label,
      ariaLabel,
      summary,
      detailLines: Object.freeze(detailLines),
      manualOffline,
      defaultTab: level === "online" ? "timeline" : "errors",
      mode,
      inFlight: Object.freeze({
        upstream: inFlightUpstream,
        local: inFlightLocal,
        names: Object.freeze(inFlightNames),
      }),
      subsystems: Object.freeze(allSubsystems),
      connectivity: Object.freeze({
        state: serverState,
        cause: typeof connRaw.cause === "string" && connRaw.cause ? connRaw.cause : null,
        manual_offline: manualOffline,
        constrained: connRaw.constrained === true,
        recovery_epoch: nonNegative(connRaw.recovery_epoch),
      }),
      eventLog: Object.freeze({
        state: eventLogState,
        summary: eventLogSummary,
      }),
    });
  }

  /**
   * Scale recent activity buckets into normalized MenuMeters bars.
   *
   * Each bucket is `[up_ok, up_err, local_req, bytes_in, bytes_out]`. Returns exactly
   * `barCount` entries, left-padded with idle zeros when fewer buckets are present.
   * Completely idle buckets produce height `0` (rendered as a 1 px hairline).
   *
   * @param {ReadonlyArray<ReadonlyArray<number>> | null | undefined} buckets
   * @param {number} [barCount]
   * @returns {ScaledActivityBar[]}
   */
  function scaleActivityBars(buckets, barCount = HEADER_BAR_COUNT) {
    const count =
      typeof barCount === "number" && Number.isFinite(barCount) && barCount > 0
        ? Math.floor(barCount)
        : HEADER_BAR_COUNT;
    const source = Array.isArray(buckets) ? buckets.slice(-count) : [];
    const padCount = Math.max(0, count - source.length);
    /** @type {ScaledActivityBar[]} */
    const result = [];
    for (let index = 0; index < padCount; index += 1) {
      result.push(
        Object.freeze({
          height: 0,
          kind: "idle",
          upstreamOk: 0,
          upstreamErr: 0,
          localReq: 0,
          bytes: 0,
        }),
      );
    }
    for (const bucket of source) {
      const tuple = Array.isArray(bucket) ? bucket : [];
      const upstreamOk = nonNegative(tuple[0]);
      const upstreamErr = nonNegative(tuple[1]);
      const localReq = nonNegative(tuple[2]);
      const bytesIn = nonNegative(tuple[3]);
      const bytesOut = nonNegative(tuple[4]);
      const totalOps = upstreamOk + upstreamErr + localReq;
      const totalBytes = bytesIn + bytesOut;
      if (totalOps === 0 && totalBytes === 0) {
        result.push(
          Object.freeze({
            height: 0,
            kind: "idle",
            upstreamOk: 0,
            upstreamErr: 0,
            localReq: 0,
            bytes: 0,
          }),
        );
        continue;
      }
      /** @type {ActivityBarKind} */
      const kind = upstreamErr > 0 ? "error" : upstreamOk > 0 ? "upstream" : "local";
      const opsScore = Math.log1p(totalOps) / Math.log1p(20);
      const bytesScore = totalBytes > 0 ? Math.log1p(totalBytes / 1024) / Math.log1p(1024) : 0;
      const height = Math.min(1, Math.max(0.15, Number(Math.max(opsScore, bytesScore).toFixed(3))));
      result.push(
        Object.freeze({
          height,
          kind,
          upstreamOk,
          upstreamErr,
          localReq,
          bytes: totalBytes,
        }),
      );
    }
    return result;
  }

  /**
   * Render tooltip markup for the Cloud Status button using `.tip-name` and `.tip-detail`.
   *
   * @param {DescribedHealth} model
   * @returns {string}
   */
  function renderHealthTooltipHtml(model) {
    const title = `Network and logs — ${model.label}`;
    const details = [model.summary, ...model.detailLines.slice(0, 1)]
      .filter((line) => typeof line === "string" && line.length > 0)
      .map((line) => `<div class="tip-detail">${escapeHtml(line)}</div>`)
      .join("");
    return `<div class="tip-name">${escapeHtml(title)}</div>${details}`;
  }

  /**
   * Pure injectable controller for ETag-validated `/api/health` polling, SSE state
   * subscription, local fetch Plane A hooks, provider aggregation, and connectivity actions.
   *
   * @param {HealthMonitorDeps} [deps]
   */
  function createHealthMonitor(deps = {}) {
    const fetchImpl =
      deps.fetch ??
      (typeof globalThis.fetch === "function" ? globalThis.fetch.bind(globalThis) : null);
    const setTimer = deps.setTimeout ?? globalThis.setTimeout.bind(globalThis);
    const clearTimer = deps.clearTimeout ?? globalThis.clearTimeout.bind(globalThis);
    const isHidden =
      deps.isHidden ?? (() => (typeof document !== "undefined" ? document.hidden === true : false));
    const isNavigatorOnline =
      deps.isNavigatorOnline ??
      (() => (typeof navigator !== "undefined" ? navigator.onLine !== false : true));
    const idlePollMs = deps.idlePollMs ?? IDLE_POLL_MS;
    const livePollMs = deps.livePollMs ?? LIVE_POLL_MS;
    const folderPollMs = deps.folderPollMs ?? FOLDER_POLL_MS;

    /** @type {SseState} */
    let sseState =
      deps.initialSseState ??
      (hostBag().__mbSseState === "reconnecting" || hostBag().__mbSseState === "unreachable"
        ? /** @type {SseState} */ (hostBag().__mbSseState)
        : "ok");
    let localServerReachable = true;
    /** @type {ServerHealthSnapshot | null} */
    let serverHealth = null;
    /** @type {string | null} */
    let lastEtag = null;
    let popoverOpen = false;
    let refreshing = false;
    let started = false;
    let disposed = false;
    let pollInFlight = false;
    let pendingPoll = false;
    /** @type {ReturnType<typeof setTimeout> | null} */
    let pollTimer = null;

    /** @type {Map<string, () => unknown>} */
    const providers = new Map();
    /** @type {Set<(snapshot: HealthMonitorSnapshot) => void>} */
    const listeners = new Set();
    /** @type {Array<() => void>} */
    const teardowns = [];

    /** @returns {HealthSubsystem[]} */
    function readProviders() {
      /** @type {HealthSubsystem[]} */
      const collected = [];
      for (const [partId, fn] of providers.entries()) {
        try {
          const result = fn();
          const parsed = normalizeSubsystem(result, partId);
          if (parsed) {
            collected.push(parsed);
          }
        } catch (error) {
          console.error(`Health provider ${partId} failed`, error);
        }
      }
      return collected;
    }

    /** @returns {HealthMonitorSnapshot} */
    function computeSnapshot() {
      const described = describeHealth({
        sseState,
        localServerReachable,
        serverHealth,
        navigatorOnline: isNavigatorOnline(),
        providers: readProviders(),
        refreshing,
      });
      const buckets = Array.isArray(serverHealth?.activity?.buckets)
        ? serverHealth.activity.buckets
        : [];
      return Object.freeze({
        ...described,
        serverHealth,
        buckets,
        refreshing,
        popoverOpen,
      });
    }

    /** @type {HealthMonitorSnapshot} */
    let current = computeSnapshot();

    function emit() {
      current = computeSnapshot();
      for (const listener of [...listeners]) {
        try {
          listener(current);
        } catch (error) {
          console.error("Health monitor subscriber failed", error);
        }
      }
    }

    function cancelTimer() {
      if (pollTimer !== null) {
        clearTimer(pollTimer);
        pollTimer = null;
      }
    }

    function nextDelayMs() {
      const upstreamActive = nonNegative(serverHealth?.activity?.in_flight?.upstream) > 0;
      if (popoverOpen || upstreamActive || refreshing) {
        return livePollMs;
      }
      return normalizeMode(serverHealth?.mode) === "folder" ? folderPollMs : idlePollMs;
    }

    function scheduleNextPoll() {
      cancelTimer();
      if (!started || disposed || isHidden()) {
        return;
      }
      pollTimer = setTimer(() => {
        pollTimer = null;
        void pollNow();
      }, nextDelayMs());
    }

    /** @returns {Promise<HealthMonitorSnapshot>} */
    async function pollNow() {
      if (disposed || !fetchImpl) {
        return current;
      }
      if (pollInFlight) {
        pendingPoll = true;
        return current;
      }
      pollInFlight = true;
      cancelTimer();
      try {
        /** @type {Record<string, string>} */
        const headers = { accept: "application/json" };
        if (lastEtag) {
          headers["if-none-match"] = lastEtag;
        }
        const response = await fetchImpl(HEALTH_ROUTE, { headers });
        if (disposed) {
          return current;
        }
        if (response.status === 304) {
          const etag = response.headers?.get?.("etag");
          if (etag) {
            lastEtag = etag;
          }
          const wasUnreachable = !localServerReachable;
          localServerReachable = true;
          if (wasUnreachable) {
            emit();
          }
        } else if (response.ok) {
          const etag = response.headers?.get?.("etag");
          if (etag) {
            lastEtag = etag;
          }
          const payload = /** @type {ServerHealthSnapshot} */ (await response.json());
          if (!disposed) {
            serverHealth = payload;
            localServerReachable = true;
            emit();
          }
        } else if (response.status >= 500) {
          localServerReachable = false;
          emit();
        }
      } catch (error) {
        if (!disposed) {
          console.error("Health status poll failed", error);
          localServerReachable = false;
          emit();
        }
      } finally {
        pollInFlight = false;
        if (!disposed) {
          if (pendingPoll) {
            pendingPoll = false;
            void pollNow();
          } else {
            scheduleNextPoll();
          }
        }
      }
      return current;
    }

    /**
     * Post a connectivity update to `/api/source/connectivity`, then refresh `/api/health`.
     *
     * @param {Record<string, unknown>} body
     */
    async function postConnectivity(body) {
      if (disposed || !fetchImpl) {
        return current;
      }
      try {
        const response = await fetchImpl(CONNECTIVITY_ROUTE, {
          method: "POST",
          headers: {
            "content-type": "application/json",
            accept: "application/json",
          },
          body: JSON.stringify(body),
        });
        if (!disposed) {
          localServerReachable = response.status < 500;
        }
      } catch (error) {
        if (!disposed) {
          console.error("Connectivity update failed", error);
          localServerReachable = false;
          emit();
        }
      }
      lastEtag = null;
      return pollNow();
    }

    /** @param {string} partId @param {() => unknown} fn */
    function registerProvider(partId, fn) {
      providers.set(partId, fn);
      emit();
      return () => {
        if (providers.get(partId) === fn) {
          providers.delete(partId);
          emit();
        }
      };
    }

    function drainPendingProviders() {
      const pending = hostBag()[PENDING_PROVIDERS_KEY];
      if (!(pending instanceof Set)) {
        return;
      }
      for (const entry of [...pending]) {
        pending.delete(entry);
        const rec = /** @type {{
          partId?: unknown,
          fn?: unknown,
          cancelled?: unknown,
          release?: (() => void) | null,
        }} */ (entry ?? {});
        if (rec.cancelled || typeof rec.partId !== "string" || typeof rec.fn !== "function") {
          continue;
        }
        rec.release = registerProvider(rec.partId, /** @type {() => unknown} */ (rec.fn));
      }
    }

    /** @param {SseState} nextState */
    function handleSseState(nextState) {
      if (disposed || nextState === sseState) {
        return;
      }
      sseState = nextState;
      if (nextState === "ok") {
        localServerReachable = true;
      }
      emit();
      if (nextState === "ok" && started && !isHidden()) {
        void pollNow();
      }
    }

    /** @param {ServerHealthSnapshot} payload */
    function applySseHealthUpdate(payload) {
      if (disposed || !payload || typeof payload !== "object") {
        return;
      }
      serverHealth = payload;
      localServerReachable = true;
      emit();
      scheduleNextPoll();
    }

    function bindSources() {
      const sseSub =
        deps.subscribeSseState !== undefined
          ? deps.subscribeSseState
          : typeof hostBag().__mbSubscribeSseState === "function"
            ? /** @type {(cb: (state: SseState) => void) => () => void} */ (
                hostBag().__mbSubscribeSseState
              )
            : null;
      if (sseSub) {
        teardowns.push(sseSub(handleSseState));
      }

      const onOnline = () => {
        emit();
        if (started && !isHidden()) {
          void pollNow();
        }
      };
      const onOffline = () => {
        emit();
        if (started && !isHidden()) {
          void pollNow();
        }
      };
      const onVisibilityChange = () => {
        if (isHidden()) {
          cancelTimer();
        } else if (started) {
          void pollNow();
        }
      };

      if (typeof deps.subscribeWindowEvents === "function") {
        teardowns.push(
          deps.subscribeWindowEvents({
            onOnline,
            onOffline,
            onVisibilityChange,
            onHealthUpdate: applySseHealthUpdate,
          }),
        );
      } else if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
        /** @param {Event} event */
        const onHealthEvent = (event) => {
          const detail = /** @type {CustomEvent<ServerHealthSnapshot>} */ (event).detail;
          if (detail) {
            applySseHealthUpdate(detail);
          }
        };
        window.addEventListener("online", onOnline);
        window.addEventListener("offline", onOffline);
        window.addEventListener("metabrowser:health-update", onHealthEvent);
        if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
          document.addEventListener("visibilitychange", onVisibilityChange);
        }
        teardowns.push(() => {
          window.removeEventListener("online", onOnline);
          window.removeEventListener("offline", onOffline);
          window.removeEventListener("metabrowser:health-update", onHealthEvent);
          if (
            typeof document !== "undefined" &&
            typeof document.removeEventListener === "function"
          ) {
            document.removeEventListener("visibilitychange", onVisibilityChange);
          }
        });
      }
    }

    function start() {
      if (started || disposed) {
        return;
      }
      started = true;
      drainPendingProviders();
      bindSources();
      if (!isHidden()) {
        void pollNow();
      }
    }

    function stop() {
      started = false;
      cancelTimer();
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      started = false;
      cancelTimer();
      for (const teardown of teardowns.splice(0, teardowns.length)) {
        teardown();
      }
      listeners.clear();
      providers.clear();
    }

    return Object.freeze({
      start,
      stop,
      dispose,
      pollNow,
      snapshot: () => current,
      subscribe(/** @type {(snapshot: HealthMonitorSnapshot) => void} */ listener) {
        listeners.add(listener);
        return () => {
          listeners.delete(listener);
        };
      },
      registerProvider,
      applySseHealthUpdate,
      notifyFetchOk() {
        if (disposed) {
          return;
        }
        if (!localServerReachable) {
          localServerReachable = true;
          emit();
        }
      },
      notifyFetchError() {
        if (disposed) {
          return;
        }
        if (localServerReachable) {
          localServerReachable = false;
          emit();
        }
      },
      notifyRefresh(/** @type {boolean} */ active) {
        if (disposed) {
          return;
        }
        const next = Boolean(active);
        if (next === refreshing) {
          return;
        }
        refreshing = next;
        emit();
        if (next) {
          scheduleNextPoll();
        } else if (started && !isHidden()) {
          void pollNow();
        }
      },
      setPopoverOpen(/** @type {boolean} */ open) {
        if (disposed) {
          return;
        }
        const next = Boolean(open);
        if (next === popoverOpen) {
          return;
        }
        popoverOpen = next;
        emit();
        if (next && started && !isHidden()) {
          void pollNow();
        } else {
          scheduleNextPoll();
        }
      },
      setManualOffline(/** @type {boolean} */ enabled) {
        const flag = Boolean(enabled);
        return postConnectivity({
          manual_offline: flag,
          reason: flag ? "user_manual_offline" : "user_manual_online",
        });
      },
      checkNow() {
        if (current.manualOffline) {
          lastEtag = null;
          return pollNow();
        }
        return postConnectivity({ hint: "online", reason: "user_check" });
      },
    });
  }

  /**
   * Build one DOM element cleanly.
   *
   * @param {Document} doc
   * @param {string} tag
   * @param {string} [className]
   * @param {Array<Node | string>} [children]
   */
  function makeEl(doc, tag, className = "", children = []) {
    const node = doc.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (children.length > 0) {
      node.append(...children);
    }
    return node;
  }

  /** @param {number | null | undefined} value */
  function formatMs(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      return "—";
    }
    if (value < 1000) {
      return `${Math.round(value)} ms`;
    }
    return `${(value / 1000).toFixed(1)} s`;
  }

  /** @param {number | null | undefined} share */
  function formatPercent(share) {
    if (typeof share !== "number" || !Number.isFinite(share)) {
      return "—";
    }
    return `${Math.round(share * 100)}%`;
  }

  /**
   * Render a clean summary of `GET /api/plugin/github/gh-requests`.
   *
   * @param {Document} doc
   * @param {HTMLElement} host
   * @param {Record<string, unknown>} payload
   */
  function renderGithubSummary(doc, host, payload) {
    const totals = asRecord(payload.requests);
    const totalCount = nonNegative(totals.requests);
    const coreCost = nonNegative(totals.core);
    const graphqlPoints = nonNegative(totals.graphql_points);
    const share304 = typeof totals.share_304 === "number" ? totals.share_304 : null;
    const peakInFlight = nonNegative(totals.peak_in_flight);
    const latency = asRecord(totals.latency);
    const p50 = typeof latency.p50_ms === "number" ? latency.p50_ms : null;
    const p95 = typeof latency.p95_ms === "number" ? latency.p95_ms : null;

    if (totalCount === 0) {
      const empty = makeEl(doc, "div", "notice", [
        "No GitHub API activity recorded in this window.",
      ]);
      empty.setAttribute("role", "status");
      host.replaceChildren(empty);
      return;
    }

    const strip = makeEl(doc, "div", "network-status-gh-strip");
    /** @param {string} label @param {string} value */
    const addStat = (label, value) => {
      strip.append(
        makeEl(doc, "div", "network-status-gh-stat", [
          makeEl(doc, "span", "network-status-gh-label", [label]),
          makeEl(doc, "span", "network-status-gh-value", [value]),
        ]),
      );
    };
    addStat("Requests", String(totalCount));
    addStat("REST calls", String(coreCost));
    addStat("GraphQL points", String(graphqlPoints));
    addStat("Unchanged (304)", formatPercent(share304));
    addStat("Median", formatMs(p50));
    addStat("95th", formatMs(p95));
    addStat("Peak concurrent", String(peakInFlight));

    const lanesRaw = asRecord(payload.lanes);
    const laneNames = [
      ["visible", "Visible"],
      ["attended", "Attended"],
      ["prefetch", "Prefetch"],
      ["background", "Background"],
      ["unknown", "Other"],
    ];
    const tableBody = makeEl(doc, "tbody");
    for (const [key, label] of laneNames) {
      const row = asRecord(lanesRaw[key]);
      const count = nonNegative(row.requests);
      if (count === 0) {
        continue;
      }
      const rowLatency = asRecord(row.latency);
      const tr = makeEl(doc, "tr", "", [
        makeEl(doc, "td", "network-status-gh-cell", [label]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [String(count)]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [
          String(nonNegative(row.core)),
        ]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [
          formatPercent(typeof row.share_304 === "number" ? row.share_304 : null),
        ]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [
          formatMs(typeof rowLatency.p50_ms === "number" ? rowLatency.p50_ms : null),
        ]),
      ]);
      tableBody.append(tr);
    }

    const headRow = makeEl(doc, "tr");
    for (const [label, numeric] of [
      ["Priority", false],
      ["Requests", true],
      ["REST", true],
      ["304", true],
      ["Median", true],
    ]) {
      const th = makeEl(
        doc,
        "th",
        numeric ? "network-status-gh-cell network-status-gh-num" : "network-status-gh-cell",
        [String(label)],
      );
      th.setAttribute("scope", "col");
      headRow.append(th);
    }
    const table = makeEl(doc, "table", "network-status-gh-table", [
      makeEl(doc, "thead", "", [headRow]),
      tableBody,
    ]);
    host.replaceChildren(strip, table);
  }

  /**
   * Apply MenuMeters scaled bars to a list of `.nav-network-bar` elements.
   *
   * @param {ReadonlyArray<HTMLElement>} barElements
   * @param {ReadonlyArray<ScaledActivityBar>} scaled
   */
  function paintBars(barElements, scaled) {
    for (let index = 0; index < barElements.length; index += 1) {
      const bar = barElements[index];
      const entry = scaled[index];
      if (!bar || !entry) {
        continue;
      }
      bar.dataset.kind = entry.kind;
      bar.style.setProperty("--nav-network-bar-level", String(entry.height));
    }
  }

  /**
   * Mount the Cloud Status button, hover tooltip, body-portaled dismissible popover
   * (`#network-status-panel`), lazy-loaded live event-log minibrowser, and full-logs overlay.
   *
   * @param {MountNetworkStatusDeps} [deps]
   */
  function mountNetworkStatusControl(deps = {}) {
    const rawDoc = deps.doc ?? (typeof document !== "undefined" ? document : null);
    const rawWin = deps.win ?? (typeof window !== "undefined" ? window : null);
    if (!rawDoc || !rawWin) {
      return null;
    }
    const rawButton = rawDoc.getElementById("nav-network-btn");
    if (!rawButton) {
      return null;
    }
    const doc = rawDoc;
    const win = rawWin;
    const button = rawButton;

    // Remove delegated data-tip-text so app.js does not double-fire alongside our
    // pointer-only rich tooltip.
    button.removeAttribute("data-tip-text");

    const mb = win.metabrowser;
    const tooltip = win.MetabrowserTooltip;
    const fetchImpl =
      deps.fetch ??
      (typeof globalThis.fetch === "function" ? globalThis.fetch.bind(globalThis) : null);
    const monitor =
      deps.monitor ?? createHealthMonitor(deps.monitorDeps ?? { fetch: fetchImpl ?? undefined });
    const ownedMonitor = deps.monitor === undefined;

    // Ensure non-color status shape indicator and 12 micro-bars exist inside #nav-network-btn.
    let stateDot = /** @type {HTMLElement | null} */ (
      button.querySelector(".nav-network-state-dot")
    );
    if (!stateDot) {
      stateDot = makeEl(doc, "span", "nav-network-state-dot");
      stateDot.setAttribute("aria-hidden", "true");
      button.append(stateDot);
    }
    let headerMeter = /** @type {HTMLElement | null} */ (
      button.querySelector(".nav-network-meter")
    );
    if (!headerMeter) {
      headerMeter = makeEl(doc, "span", "nav-network-meter");
      headerMeter.setAttribute("aria-hidden", "true");
      button.append(headerMeter);
    }
    /** @type {HTMLElement[]} */
    const headerBars = Array.from(headerMeter.querySelectorAll(".nav-network-bar"));
    while (headerBars.length < HEADER_BAR_COUNT) {
      const bar = makeEl(doc, "span", "nav-network-bar");
      headerMeter.append(bar);
      headerBars.push(bar);
    }

    // Build body-portaled popover `#network-status-panel`.
    const panel = doc.createElement("div");
    panel.className = "menu network-status-panel";
    panel.id = "network-status-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Network and logs");
    panel.hidden = true;

    // ── Sticky Header ────────────────────────────────────────────────────────────
    const header = makeEl(doc, "div", "network-status-header");
    const headerTop = makeEl(doc, "div", "network-status-header-top");
    const badgeDot = makeEl(doc, "span", "nav-network-state-dot");
    badgeDot.setAttribute("aria-hidden", "true");
    const badgeText = makeEl(doc, "span", "network-status-badge-text", ["Online"]);
    const badge = makeEl(doc, "span", "file-header-badge network-status-badge", [
      badgeDot,
      badgeText,
    ]);
    const summaryEl = makeEl(doc, "p", "network-status-summary");

    const actions = makeEl(doc, "div", "network-status-actions");
    const checkBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "btn network-status-check", ["Check now"])
    );
    checkBtn.type = "button";
    const offlineToggleHost = makeEl(doc, "span", "network-status-offline-host");
    actions.append(checkBtn, offlineToggleHost);
    headerTop.append(badge, actions);

    const meterRow = makeEl(doc, "div", "network-status-meter-row");
    const wideMeter = makeEl(doc, "span", "network-status-meter-wide");
    wideMeter.setAttribute("aria-hidden", "true");
    /** @type {HTMLElement[]} */
    const wideBars = [];
    for (let index = 0; index < POPOVER_BAR_COUNT; index += 1) {
      const bar = makeEl(doc, "span", "nav-network-bar");
      wideMeter.append(bar);
      wideBars.push(bar);
    }
    const inflightChip = makeEl(doc, "span", "network-status-inflight", ["Idle"]);
    meterRow.append(wideMeter, inflightChip);

    const subsystemsEl = makeEl(doc, "div", "network-status-subsystems");
    subsystemsEl.hidden = true;

    header.append(headerTop, summaryEl, meterRow, subsystemsEl);

    // ── Sticky Sub-Tab Bar ───────────────────────────────────────────────────────
    const githubActive =
      deps.githubEnabled === true ||
      Boolean(win.METABROWSER_REPOSITORY_CONTEXT) ||
      Boolean(win.METABROWSER_SOURCE_PIN) ||
      Boolean(doc.querySelector('[data-tab="pulls"]'));

    /** @type {Array<{ id: PopoverTab, label: string }>} */
    const tabSpecs = [
      { id: "errors", label: "Errors" },
      { id: "timeline", label: "Timeline" },
      { id: "kinds", label: "By kind" },
      { id: "latency", label: "Latency" },
      ...(githubActive ? [{ id: /** @type {PopoverTab} */ ("github"), label: "GitHub API" }] : []),
    ];

    const tabNav = makeEl(doc, "div", "network-status-nav");
    const tabBar = makeEl(doc, "div", "tab-bar");
    tabBar.setAttribute("role", "tablist");
    tabBar.setAttribute("aria-label", "Network and log views");
    /** @type {Map<PopoverTab, HTMLButtonElement>} */
    const tabButtons = new Map();
    for (const spec of tabSpecs) {
      const tabBtn = /** @type {HTMLButtonElement} */ (
        makeEl(doc, "button", "tab-btn", [spec.label])
      );
      tabBtn.type = "button";
      tabBtn.setAttribute("role", "tab");
      tabBtn.setAttribute("aria-selected", "false");
      tabBtn.dataset.healthTab = spec.id;
      tabBar.append(tabBtn);
      tabButtons.set(spec.id, tabBtn);
    }
    tabNav.append(tabBar);

    // ── Scrollable Body (single scroll owner) ────────────────────────────────────
    const body = makeEl(doc, "div", "network-status-body");
    const eventLogSlot = makeEl(doc, "div", "network-status-event-log");
    const githubSlot = makeEl(doc, "div", "network-status-github");
    githubSlot.hidden = true;
    body.append(eventLogSlot, githubSlot);

    // ── Sticky Footer ────────────────────────────────────────────────────────────
    const footer = makeEl(doc, "div", "network-status-footer");
    const writerStatus = makeEl(doc, "span", "network-status-writer-status");
    const footerActions = makeEl(doc, "div", "network-status-footer-actions");

    const openFullBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "btn network-status-full-btn", ["Open full logs"])
    );
    openFullBtn.type = "button";

    const jsonLink = /** @type {HTMLAnchorElement} */ (
      makeEl(doc, "a", "network-status-json-link", ["Failures JSON"])
    );
    jsonLink.setAttribute("href", FAILURES_ROUTE);
    jsonLink.setAttribute("target", "_blank");
    jsonLink.setAttribute("rel", "noopener");

    const openCommand =
      deps.openCommand ??
      win.METABROWSER_SETTINGS?.EVENT_REPORTS?.open_command ??
      "metab --event-log";
    const cmdCode = makeEl(doc, "code", "", [openCommand]);
    const cmdCopyBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "icon-btn network-status-cmd-copy")
    );
    cmdCopyBtn.type = "button";
    cmdCopyBtn.dataset.mbCopy = "text";
    cmdCopyBtn.dataset.mbCopyText = openCommand;
    cmdCopyBtn.dataset.mbCopyLabel = "Copy command";
    cmdCopyBtn.dataset.tipText = "Copy command";
    cmdCopyBtn.setAttribute("aria-label", "Copy command");
    if (win.MetabrowserIcons?.copy) {
      cmdCopyBtn.innerHTML = win.MetabrowserIcons.copy;
    } else {
      cmdCopyBtn.textContent = "Copy";
    }
    mb?.ownDelegate?.(cmdCopyBtn);
    const cmdPill = makeEl(doc, "span", "event-log-details-open network-status-cmd-pill", [
      cmdCode,
      cmdCopyBtn,
    ]);

    footerActions.append(openFullBtn, jsonLink, cmdPill);
    footer.append(writerStatus, footerActions);

    panel.append(header, tabNav, body, footer);
    doc.body?.append(panel);

    /** @type {PopoverTab} */
    let activeTab = "timeline";
    /** @type {"network" | "all"} */
    let liveFilter = "network";
    /** @type {LiveMinibrowserHandle | null} */
    let minibrowser = null;
    /** @type {Promise<EventLogPluginExports> | null} */
    let eventLogLoadPromise = null;
    let mountingMinibrowser = false;
    /** @type {AbortController | null} */
    let githubAbort = null;
    let lastRenderedOffline = false;
    let offlineToggleInitialized = false;
    let disposed = false;
    /** @type {(() => void) | null} */
    let activeOverlayClose = null;

    /** Render the Work offline toggle through filterControls when available. */
    function paintOfflineToggle(/** @type {boolean} */ manualOffline) {
      if (offlineToggleInitialized && manualOffline === lastRenderedOffline) {
        return;
      }
      offlineToggleInitialized = true;
      lastRenderedOffline = manualOffline;
      const controls = mb?.filterControls;
      if (controls) {
        const restore = controls.keepFocus(offlineToggleHost);
        offlineToggleHost.innerHTML = controls.toggleHtml({
          key: "work-offline",
          label: "Work offline",
          pressed: manualOffline,
          className: "network-status-offline-toggle",
        });
        restore();
      } else {
        const fallback = /** @type {HTMLButtonElement} */ (
          makeEl(doc, "button", "btn network-status-offline-toggle", ["Work offline"])
        );
        fallback.type = "button";
        fallback.dataset.active = String(manualOffline);
        fallback.addEventListener("click", () => {
          void monitor.setManualOffline(!monitor.snapshot().manualOffline);
        });
        offlineToggleHost.replaceChildren(fallback);
      }
    }

    const unbindOfflineToggle = mb?.filterControls
      ? mb.filterControls.bind(offlineToggleHost, {
          onToggle(key, nextPressed) {
            if (key === "work-offline") {
              void monitor.setManualOffline(nextPressed);
            }
          },
        })
      : null;

    function loadEventLogExports() {
      if (deps.loadEventLogPlugin) {
        eventLogLoadPromise ??= deps.loadEventLogPlugin().catch((error) => {
          eventLogLoadPromise = null;
          throw error;
        });
        return eventLogLoadPromise;
      }
      const loader = mb?.plugins?.load;
      if (typeof loader !== "function") {
        return Promise.reject(new Error("Event-log plugin loader is unavailable"));
      }
      eventLogLoadPromise ??= /** @type {Promise<EventLogPluginExports>} */ (
        loader("event-log")
      ).catch((error) => {
        eventLogLoadPromise = null;
        throw error;
      });
      return eventLogLoadPromise;
    }

    /** @param {PopoverTab} tab */
    function syncTabSelection(tab) {
      activeTab = tab;
      for (const [id, tabBtn] of tabButtons.entries()) {
        const selected = id === tab;
        tabBtn.classList.toggle("active", selected);
        tabBtn.setAttribute("aria-selected", String(selected));
      }
      const showGithub = tab === "github";
      eventLogSlot.hidden = showGithub;
      githubSlot.hidden = !showGithub;
    }

    async function ensureMinibrowserMounted(
      /** @type {"errors" | "timeline" | "kinds" | "latency"} */ view,
    ) {
      if (minibrowser) {
        minibrowser.setView(view);
        return;
      }
      if (mountingMinibrowser) {
        return;
      }
      mountingMinibrowser = true;
      let loadingNode;
      if (typeof mb?.createLoadingProgress === "function") {
        loadingNode = mb.createLoadingProgress("missing", "Loading activity logs");
      } else {
        loadingNode = makeEl(doc, "div", "notice");
        loadingNode.setAttribute("role", "status");
        loadingNode.setAttribute("aria-label", "Loading activity logs");
      }
      eventLogSlot.replaceChildren(loadingNode);
      try {
        const mod = await loadEventLogExports();
        if (disposed || panel.hidden) {
          return;
        }
        if (typeof mod?.mountLiveMinibrowser !== "function") {
          throw new Error("event-log plugin did not export mountLiveMinibrowser");
        }
        minibrowser = mod.mountLiveMinibrowser(eventLogSlot, {
          view: activeTab === "github" ? view : activeTab,
          filter: liveFilter,
          limit: 40,
          showFilterToggle: true,
          onViewChange(nextView) {
            syncTabSelection(nextView);
          },
          onFilterChange(nextFilter) {
            liveFilter = nextFilter;
          },
        });
      } catch (error) {
        console.error("Could not load event-log minibrowser", error);
        if (!disposed) {
          const errNotice = makeEl(doc, "div", "notice", ["Activity logs are unavailable."]);
          errNotice.setAttribute("data-severity", "error");
          errNotice.setAttribute("role", "alert");
          eventLogSlot.replaceChildren(errNotice);
        }
      } finally {
        mountingMinibrowser = false;
      }
    }

    async function loadGithubRequests() {
      githubAbort?.abort();
      githubAbort = new AbortController();
      const signal = githubAbort.signal;
      if (!fetchImpl) {
        return;
      }
      let loadingNode;
      if (typeof mb?.createLoadingProgress === "function") {
        loadingNode = mb.createLoadingProgress("missing", "Loading GitHub API summary");
      } else {
        loadingNode = makeEl(doc, "div", "notice");
        loadingNode.setAttribute("role", "status");
        loadingNode.setAttribute("aria-label", "Loading GitHub API summary");
      }
      githubSlot.replaceChildren(loadingNode);
      try {
        const response = await fetchImpl(GH_REQUESTS_ROUTE, {
          headers: { accept: "application/json" },
          signal,
        });
        if (signal.aborted || disposed) {
          return;
        }
        if (!response.ok) {
          throw new Error(`gh-requests status ${response.status}`);
        }
        const payload = asRecord(await response.json());
        if (signal.aborted || disposed) {
          return;
        }
        renderGithubSummary(doc, githubSlot, payload);
      } catch (error) {
        if (signal.aborted || disposed) {
          return;
        }
        console.error("Could not load GitHub API summary", error);
        const errNotice = makeEl(doc, "div", "notice", ["GitHub API summary is unavailable."]);
        errNotice.setAttribute("data-severity", "error");
        errNotice.setAttribute("role", "alert");
        githubSlot.replaceChildren(errNotice);
      }
    }

    /** @param {PopoverTab} tab */
    function selectTab(tab) {
      const target = tabButtons.has(tab) ? tab : "timeline";
      syncTabSelection(target);
      if (target === "github") {
        void loadGithubRequests();
      } else {
        void ensureMinibrowserMounted(target);
      }
    }

    function positionPanel() {
      if (panel.hidden) {
        return;
      }
      const rect =
        typeof button.getBoundingClientRect === "function"
          ? button.getBoundingClientRect()
          : { top: 0, bottom: 32, left: 16, right: 96, width: 80, height: 24 };
      const vw = typeof win.innerWidth === "number" && win.innerWidth > 0 ? win.innerWidth : 1024;
      const vh = typeof win.innerHeight === "number" && win.innerHeight > 0 ? win.innerHeight : 768;
      const margin = 8;
      const width = Math.min(540, Math.max(280, vw - margin * 2));
      const top = Math.min(Math.max(margin, rect.bottom + 6), Math.max(margin, vh - 240));
      const preferredLeft = rect.right - width;
      const left = Math.min(Math.max(margin, preferredLeft), Math.max(margin, vw - width - margin));
      const maxHeight = Math.max(200, vh - top - 12);
      panel.style.top = `${Math.round(top)}px`;
      panel.style.left = `${Math.round(left)}px`;
      panel.style.width = `${Math.round(width)}px`;
      panel.style.maxHeight = `${Math.round(maxHeight)}px`;
    }

    /** Paint button, meters, and popover header/footer from *snap*. */
    function paint(/** @type {HealthMonitorSnapshot} */ snap) {
      button.dataset.health = snap.level;
      button.setAttribute("aria-label", snap.ariaLabel);
      paintBars(headerBars, scaleActivityBars(snap.buckets, HEADER_BAR_COUNT));

      badge.dataset.health = snap.level;
      badgeText.textContent = snap.label;
      summaryEl.textContent = snap.summary;
      paintOfflineToggle(snap.manualOffline);

      paintBars(wideBars, scaleActivityBars(snap.buckets, POPOVER_BAR_COUNT));
      const totalActive = snap.inFlight.upstream + snap.inFlight.local;
      if (totalActive > 0) {
        const parts = [];
        if (snap.inFlight.upstream > 0) {
          parts.push(`${snap.inFlight.upstream} remote`);
        }
        if (snap.inFlight.local > 0) {
          parts.push(`${snap.inFlight.local} local`);
        }
        inflightChip.textContent = `${parts.join(" · ")} active`;
        inflightChip.dataset.active = "true";
      } else if (snap.refreshing) {
        inflightChip.textContent = "Refreshing";
        inflightChip.dataset.active = "true";
      } else {
        inflightChip.textContent = "Idle";
        inflightChip.dataset.active = "false";
      }

      const noteworthy = snap.subsystems.filter((item) => item.level !== "online" && item.summary);
      if (noteworthy.length > 0) {
        subsystemsEl.hidden = false;
        subsystemsEl.replaceChildren(
          ...noteworthy.map((item) => {
            const row = makeEl(doc, "div", "network-status-subsystem", [
              makeEl(doc, "span", "network-status-subsystem-name", [item.id]),
              makeEl(doc, "span", "network-status-subsystem-note", [item.summary ?? ""]),
            ]);
            row.dataset.health = item.level;
            return row;
          }),
        );
      } else {
        subsystemsEl.hidden = true;
        subsystemsEl.replaceChildren();
      }

      writerStatus.textContent = snap.eventLog.summary;
    }

    function closePanel() {
      if (panel.hidden) {
        return;
      }
      panel.hidden = true;
      button.setAttribute("aria-expanded", "false");
      githubAbort?.abort();
      githubAbort = null;
      monitor.setPopoverOpen(false);
      dismissal?.closed();
    }

    /** @param {PopoverTab} [tab] */
    function openPanel(tab) {
      if (disposed) {
        return;
      }
      tooltip?.hide(button);
      const wasHidden = panel.hidden;
      if (wasHidden) {
        panel.hidden = false;
        button.setAttribute("aria-expanded", "true");
        positionPanel();
        monitor.setPopoverOpen(true);
        dismissal?.opened();
      }
      const initialTab = tab ?? monitor.snapshot().defaultTab;
      selectTab(initialTab);
    }

    /** Open the full-viewport event-log overlay and mount the full minibrowser inside it. */
    async function openFullLogsOverlay() {
      closePanel();
      activeOverlayClose?.();
      activeOverlayClose = null;

      const overlayApi = win.MetabrowserOverlay;
      const shell = overlayApi?.createDialogShell
        ? overlayApi.createDialogShell({
            document: doc,
            title: "Activity logs",
            className: "network-status-full-modal",
          })
        : null;

      const overlayEl = shell ? shell.element : makeEl(doc, "div", "modal-overlay");
      const dialogEl = shell
        ? shell.dialog
        : makeEl(doc, "section", "modal-dialog network-status-full-modal");
      const bodyEl = shell ? shell.body : makeEl(doc, "div", "modal-body");
      const closeButton = shell
        ? shell.closeButton
        : /** @type {HTMLButtonElement} */ (makeEl(doc, "button", "btn modal-close", ["Close"]));
      if (!shell) {
        closeButton.type = "button";
        const modalHeader = makeEl(doc, "header", "modal-header", [
          makeEl(doc, "h2", "modal-title", ["Activity logs"]),
          closeButton,
        ]);
        dialogEl.setAttribute("role", "dialog");
        dialogEl.setAttribute("aria-modal", "true");
        dialogEl.append(modalHeader, bodyEl);
        overlayEl.append(dialogEl);
      }
      overlayEl.hidden = false;
      doc.body?.append(overlayEl);
      const bgState = overlayApi?.captureBackgroundState
        ? overlayApi.captureBackgroundState(doc, overlayEl)
        : null;

      // Full-overlay tab bar using the shared `.tab-bar` / `.tab-btn` primitive.
      const fullNav = makeEl(doc, "div", "network-status-nav");
      const fullBar = makeEl(doc, "div", "tab-bar");
      fullBar.setAttribute("role", "tablist");
      fullBar.setAttribute("aria-label", "Full activity log views");
      const fullHost = makeEl(doc, "div", "network-status-full-host");
      /** @type {LiveMinibrowserHandle | null} */
      let fullMini = null;
      /** @type {Array<{ id: "errors" | "timeline" | "kinds" | "latency", label: string }>} */
      const fullTabs = [
        { id: "errors", label: "Errors" },
        { id: "timeline", label: "Timeline" },
        { id: "kinds", label: "By kind" },
        { id: "latency", label: "Latency" },
      ];
      /** @type {Map<string, HTMLButtonElement>} */
      const fullButtons = new Map();
      /** @param {"errors" | "timeline" | "kinds" | "latency"} chosen */
      const markFullTab = (chosen) => {
        for (const [id, btn] of fullButtons.entries()) {
          const on = id === chosen;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-selected", String(on));
        }
      };
      for (const spec of fullTabs) {
        const btn = /** @type {HTMLButtonElement} */ (
          makeEl(doc, "button", "tab-btn", [spec.label])
        );
        btn.type = "button";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", "false");
        btn.addEventListener("click", () => {
          markFullTab(spec.id);
          fullMini?.setView(spec.id);
        });
        fullBar.append(btn);
        fullButtons.set(spec.id, btn);
      }
      fullNav.append(fullBar);
      bodyEl.replaceChildren(fullNav, fullHost);

      let closed = false;
      /** @param {Event} rawEvent */
      const onKeydown = (rawEvent) => {
        const event = /** @type {KeyboardEvent} */ (rawEvent);
        if (event.altKey || event.ctrlKey || event.metaKey) {
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          cleanup();
        }
      };
      /** @param {Event} event */
      const onScrim = (event) => {
        if (event.target === overlayEl) {
          cleanup();
        }
      };
      function cleanup() {
        if (closed) {
          return;
        }
        closed = true;
        doc.removeEventListener("keydown", onKeydown);
        overlayEl.removeEventListener("pointerdown", onScrim);
        closeButton.removeEventListener("click", cleanup);
        fullMini?.dispose();
        fullMini = null;
        if (bgState && overlayApi?.restoreBackgroundState) {
          overlayApi.restoreBackgroundState(bgState);
        }
        overlayEl.remove();
        if (activeOverlayClose === cleanup) {
          activeOverlayClose = null;
        }
        button.focus?.();
      }
      activeOverlayClose = cleanup;
      doc.addEventListener("keydown", onKeydown);
      overlayEl.addEventListener("pointerdown", onScrim);
      closeButton.addEventListener("click", cleanup);
      closeButton.focus?.();

      const startView = activeTab === "github" ? monitor.snapshot().defaultTab : activeTab;
      markFullTab(startView);
      try {
        const mod = await loadEventLogExports();
        if (closed || disposed) {
          return;
        }
        if (typeof mod?.mountLiveMinibrowser !== "function") {
          throw new Error("event-log plugin did not export mountLiveMinibrowser");
        }
        fullMini = mod.mountLiveMinibrowser(fullHost, {
          view: startView,
          filter: liveFilter,
          limit: 200,
          showFilterToggle: true,
          onViewChange(nextView) {
            markFullTab(nextView);
          },
        });
      } catch (error) {
        console.error("Could not load full activity logs", error);
        if (!closed && !disposed) {
          const errNotice = makeEl(doc, "div", "notice", ["Activity logs are unavailable."]);
          errNotice.setAttribute("data-severity", "error");
          errNotice.setAttribute("role", "alert");
          fullHost.replaceChildren(errNotice);
        }
      }
    }

    const dismissal = mb?.menus?.dismissible({
      name: "network-status-panel",
      trigger: button,
      inside: (node) => panel.contains(node),
      isOpen: () => !panel.hidden,
      close: () => closePanel(),
    });

    // Pointer-only hover tooltip: never opens on focus, never updates while visible.
    const onMouseEnter = () => {
      if (panel.hidden) {
        tooltip?.show(renderHealthTooltipHtml(monitor.snapshot()), button);
      }
    };
    const onMouseLeave = () => {
      tooltip?.hide(button);
    };
    const onButtonClick = () => {
      if (panel.hidden) {
        openPanel();
      } else {
        closePanel();
      }
    };
    const onCheckClick = async () => {
      checkBtn.disabled = true;
      try {
        await monitor.checkNow();
        if (!panel.hidden) {
          if (activeTab === "github") {
            void loadGithubRequests();
          } else {
            minibrowser?.refresh();
          }
        }
      } finally {
        if (!disposed) {
          checkBtn.disabled = false;
        }
      }
    };
    const onOpenFullClick = () => {
      const nativeHost = /** @type {Window & {
       *   webkit?: {
       *     messageHandlers?: {
       *       metabrowserOpenEventLog?: { postMessage: (message: unknown) => void },
       *     },
       *   },
       * }} */ (win);
      const handler = nativeHost.webkit?.messageHandlers?.metabrowserOpenEventLog;
      if (typeof handler?.postMessage === "function") {
        closePanel();
        handler.postMessage({});
        return;
      }
      void openFullLogsOverlay();
    };
    /** @param {Event} rawEvent */
    const onTabBarKeydown = (rawEvent) => {
      const event = /** @type {KeyboardEvent} */ (rawEvent);
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      const visibleTabs = [...tabButtons.entries()];
      const index = visibleTabs.findIndex(([id]) => id === activeTab);
      if (index < 0) {
        return;
      }
      let nextIndex = -1;
      if (event.key === "ArrowRight") {
        nextIndex = (index + 1) % visibleTabs.length;
      } else if (event.key === "ArrowLeft") {
        nextIndex = (index - 1 + visibleTabs.length) % visibleTabs.length;
      } else if (event.key === "Home") {
        nextIndex = 0;
      } else if (event.key === "End") {
        nextIndex = visibleTabs.length - 1;
      }
      if (nextIndex >= 0) {
        event.preventDefault();
        const [nextId, nextBtn] = visibleTabs[nextIndex];
        selectTab(nextId);
        nextBtn.focus?.();
      }
    };
    const onResize = () => {
      positionPanel();
    };

    for (const [id, tabBtn] of tabButtons.entries()) {
      tabBtn.addEventListener("click", () => selectTab(id));
    }
    tabBar.addEventListener("keydown", onTabBarKeydown);
    button.addEventListener("mouseenter", onMouseEnter);
    button.addEventListener("mouseleave", onMouseLeave);
    button.addEventListener("click", onButtonClick);
    checkBtn.addEventListener("click", () => void onCheckClick());
    openFullBtn.addEventListener("click", onOpenFullClick);
    win.addEventListener?.("resize", onResize);

    const unsubscribe = monitor.subscribe(paint);
    paint(monitor.snapshot());
    if (ownedMonitor) {
      monitor.start();
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      closePanel();
      activeOverlayClose?.();
      activeOverlayClose = null;
      unsubscribe();
      unbindOfflineToggle?.();
      dismissal?.dispose();
      minibrowser?.dispose();
      minibrowser = null;
      button.removeEventListener("mouseenter", onMouseEnter);
      button.removeEventListener("mouseleave", onMouseLeave);
      button.removeEventListener("click", onButtonClick);
      tabBar.removeEventListener("keydown", onTabBarKeydown);
      win.removeEventListener?.("resize", onResize);
      panel.remove();
      if (ownedMonitor) {
        monitor.dispose();
      }
    }

    const controller = Object.freeze({
      open: openPanel,
      close: closePanel,
      checkNow: () => monitor.checkNow(),
      monitor,
      panel,
      dispose,
    });
    hostBag().MetabrowserNetworkStatus = controller;
    return controller;
  }

  hostBag().MetabrowserHealthStatus = Object.freeze({
    describeHealth,
    scaleActivityBars,
    renderHealthTooltipHtml,
    createHealthMonitor,
    mountNetworkStatusControl,
  });

  // Loaded in `shell-tools` after the first usable tree; mount automatically when
  // `#nav-network-btn` is present.
  if (typeof document !== "undefined") {
    mountNetworkStatusControl();
  }
})();
