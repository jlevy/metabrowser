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
// Pure functions (`describeHealth`, `scaleActivityBars`, `createActivityConveyor`,
// `formatActivitySummary`, `formatActivityBarTooltip`, `renderHealthTooltipHtml`,
// `createHealthMonitor`, `mountNetworkStatusControl`) are exposed on
// `window.MetabrowserHealthStatus` and exercised browserlessly in
// `tests/dom/health-status-session.js`.

(() => {
  const HEALTH_ROUTE = "/api/health";
  const CONNECTIVITY_ROUTE = "/api/source/connectivity";
  const GH_REQUESTS_ROUTE = "/api/plugin/github/gh-requests";

  // Refresh glyph inside `#network-status-panel` (beside Work offline): Lucide `rotate-cw`
  const REFRESH_ICON =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/>' +
    '<path d="M21 3v5h-5"/></svg>';

  // Centralized activity-meter timing and fixed-brick settings so bucket quantization,
  // live speed window, rolling totals window, and additive brick capacities stay in one
  // place. Track heights match CSS (`.nav-network-meter` 10 px track with 0 px slice gaps
  // -> 5 contiguous 2 px bricks = 10 px, aligned to CLOUD_SVG's painted bottom and the
  // root name's alphabetic baseline; `.network-status-meter-wide` starts at 58 px track +
  // 4 px padding = 62 px with 3 px bricks + 2 px gaps -> 12 full bricks = 58 px, stepping
  // up monotonically in 4-brick increments up to 24 bricks (118 px track) when larger
  // bursts arrive so slices are never cut off and short viewports still hold the sticky
  // header and footer cleanly with zero thin top slivers).
  const ACTIVITY_METER_CONFIG = Object.freeze({
    bucketSeconds: 10,
    rateWindowSeconds: 10,
    totalWindowSeconds: 240,
    barSliceMode: /** @type {ActivityBarSliceMode} */ ("fixed"),
    headerBarCount: 8,
    popoverBarCount: 24,
    headerMaxDiscreteTicks: 5,
    popoverMaxDiscreteTicks: 12,
    popoverMaxStackStep: 4,
    popoverHardMaxDiscreteTicks: 24,
    headerTrackHeightPx: 10,
    popoverTrackHeightPx: 58,
    headerBrickHeightPx: 2,
    brickHeightPx: 3,
    headerTickGapPx: 0,
    tickGapPx: 2,
    handoffDurationMs: 240,
  });

  // Every compact label `describeHealth` paints inside `.network-status-badge`.
  // Each label renders a zero-height `.file-header-badge-sizer` inside
  // `.file-header-badge-slot` so state toggles (e.g. clicking Work offline) never
  // change badge width or shift adjacent controls.
  const NETWORK_STATUS_BADGE_LABELS = Object.freeze([
    "Online",
    "Degraded",
    "GitHub slow",
    "Offline",
    "GitHub offline",
    "No server",
    "Reconnecting",
  ]);

  const RECENT_RECOVERY_WINDOW_MS = 15 * 60 * 1000;
  const COUNTDOWN_TICK_MS = 1000;

  const LIVE_POLL_MS = 250;
  const GLIDE_POLL_MS = 500;
  const LIVE_LOG_REFRESH_MIN_MS = 1000;
  const LIVE_TAIL_SCROLL_THRESHOLD_PX = 16;
  const IDLE_POLL_MS = 10000;
  const FOLDER_POLL_MS = 30000;
  const HEADER_BAR_COUNT = ACTIVITY_METER_CONFIG.headerBarCount;
  const POPOVER_BAR_COUNT = ACTIVITY_METER_CONFIG.popoverBarCount;
  const HEADER_MAX_DISCRETE_TICKS = ACTIVITY_METER_CONFIG.headerMaxDiscreteTicks;
  const POPOVER_MAX_DISCRETE_TICKS = ACTIVITY_METER_CONFIG.popoverMaxDiscreteTicks;
  const POPOVER_MAX_STACK_STEP = ACTIVITY_METER_CONFIG.popoverMaxStackStep;
  const POPOVER_HARD_MAX_DISCRETE_TICKS = ACTIVITY_METER_CONFIG.popoverHardMaxDiscreteTicks;
  const HEADER_TRACK_HEIGHT_PX = ACTIVITY_METER_CONFIG.headerTrackHeightPx;
  const POPOVER_TRACK_HEIGHT_PX = ACTIVITY_METER_CONFIG.popoverTrackHeightPx;
  const HEADER_BRICK_HEIGHT_PX = ACTIVITY_METER_CONFIG.headerBrickHeightPx;
  const METER_BRICK_HEIGHT_PX = ACTIVITY_METER_CONFIG.brickHeightPx;
  const HEADER_TICK_GAP_PX = ACTIVITY_METER_CONFIG.headerTickGapPx;
  const METER_TICK_GAP_PX = ACTIVITY_METER_CONFIG.tickGapPx;
  const DEFAULT_BUCKET_S = ACTIVITY_METER_CONFIG.bucketSeconds;
  const DEFAULT_BUCKET_MS = DEFAULT_BUCKET_S * 1000;
  const DEFAULT_RATE_WINDOW_S = ACTIVITY_METER_CONFIG.rateWindowSeconds;
  const DEFAULT_WINDOW_S = ACTIVITY_METER_CONFIG.totalWindowSeconds;
  const HANDOFF_DURATION_MS = ACTIVITY_METER_CONFIG.handoffDurationMs;
  const CONVEYOR_MAX_SLOTS = 64;
  const PENDING_PROVIDERS_KEY = Symbol.for("metabrowser.pendingHealthProviders");
  /** @type {ReadonlyArray<TrafficFilterCategory>} */
  const ALL_TRAFFIC_CATEGORIES = Object.freeze(["api", "git_sync", "tool", "local"]);
  /** @type {ReadonlyArray<TrafficFilterCategory>} */
  const REMOTE_TRAFFIC_CATEGORIES = Object.freeze(["api", "git_sync"]);
  /** @type {ReadonlyArray<TrafficFilterCategory>} */
  const HEADER_TRAFFIC_CATEGORIES = Object.freeze(["api", "git_sync", "tool"]);

  /**
   * @typedef {"online" | "degraded" | "offline" | "disconnected"} HealthLevel
   * @typedef {"ok" | "reconnecting" | "unreachable"} SseState
   * @typedef {"folder" | "checkout" | "mirror"} SourceMode
   * @typedef {"errors" | "timeline" | "kinds" | "latency" | "github"} PopoverTab
   * @typedef {"idle" | "local" | "tool" | "git_sync" | "api" | "error"} ActivityBarKind
   * @typedef {"local" | "tool" | "git_sync" | "api" | "error"} ActivityBrickCategory
   * @typedef {"fixed" | "bytes" | "latency"} ActivityBarSliceMode
   * @typedef {"api" | "git_sync" | "tool" | "local"} TrafficFilterCategory
   * @typedef {{
   *   id: string,
   *   level: HealthLevel | "unknown",
   *   summary?: string,
   *   detail?: string,
   *   last_ok_at?: string | null,
   *   refreshing?: boolean,
   *   reset_at?: string | null,
   *   consecutive_failures?: number,
   *   dependsOnRemote?: boolean,
   *   depends_on_remote?: boolean,
   * }} HealthSubsystem
   * @typedef {{
   *   target: string | null,
   *   verdict: string | null,
   *   reachable: boolean,
   *   latency_ms: number | null,
   *   probed_at: string | null,
   * }} ConnectivityProbeSummary
   * @typedef {{
   *   state?: string,
   *   cause?: string | null,
   *   consecutive_failures?: number,
   *   last_ok_at?: string | null,
   *   failing_since?: string | null,
   *   since?: string | null,
   *   next_probe_at?: string | number | null,
   *   probe?: ConnectivityProbeSummary | null,
   * }} ConnectivityHostSnapshot
   * @typedef {{
   *   at: string,
   *   host: string | null,
   *   from_state: string,
   *   to_state: string,
   *   cause: string | null,
   *   duration_s: number | null,
   *   probe: ConnectivityProbeSummary | null,
   *   detail: string | null,
   * }} ConnectivityTransition
   * @typedef {{
   *   host: string,
   *   state: string,
   *   cause: string | null,
   *   detail: string | null,
   *   consecutiveFailures: number,
   *   failingSince: string | null,
   *   lastOkAt: string | null,
   *   nextProbeAt: string | number | null,
   *   probe: ConnectivityProbeSummary | null,
   * }} DescribedConnectivityHost
   * @typedef {{
   *   at: string,
   *   host: string | null,
   *   fromState: string,
   *   durationS: number | null,
   *   cause: string | null,
   *   detail: string | null,
   *   summaryText: string,
   *   transitions: ReadonlyArray<ConnectivityTransition>,
   * }} DescribedRecentRecovery
   * @typedef {{
   *   state?: string,
   *   cause?: string | null,
   *   manual_offline?: boolean,
   *   constrained?: boolean,
   *   recovery_epoch?: number,
   *   hosts?: Record<string, ConnectivityHostSnapshot | unknown>,
   *   recent_transitions?: ReadonlyArray<unknown>,
   * }} ConnectivitySnapshot
   * @typedef {{
   *   ok?: number,
   *   errors?: number,
   *   bytes_in?: number,
   * }} ActivityToolStats
   * @typedef {{
   *   bucket_s?: number,
   *   rate_window_s?: number,
   *   window_s?: number,
   *   in_flight?: {
   *     api?: number,
   *     git_sync?: number,
   *     tool?: number,
   *     local?: number,
   *     by_tool?: Record<string, number>,
   *     names?: ReadonlyArray<string>,
   *   },
   *   tools?: Record<string, ActivityToolStats>,
   *   buckets?: ReadonlyArray<ReadonlyArray<number>>,
   * }} ActivitySnapshot
   * @typedef {{
   *   type?: "health.update",
   *   level?: string,
   *   state?: string,
   *   recovery_epoch?: number,
   *   host?: string | null,
   *   cause?: string | null,
   * }} HealthUpdateDelta
   * @typedef {{
   *   level?: string,
   *   mode?: SourceMode,
   *   connectivity?: ConnectivitySnapshot,
   *   subsystems?: ReadonlyArray<HealthSubsystem>,
   *   activity?: ActivitySnapshot,
   *   event_log?: { state?: string, summary?: string, directory?: string },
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
   *   inFlight: Readonly<{
   *     api: number,
   *     gitSync: number,
   *     tool: number,
   *     local: number,
   *     byTool: Readonly<Record<string, number>>,
   *     names: ReadonlyArray<string>,
   *   }>,
   *   subsystems: ReadonlyArray<HealthSubsystem>,
   *   connectivity: Readonly<{
   *     state: string,
   *     cause: string | null,
   *     manual_offline: boolean,
   *     constrained: boolean,
   *     recovery_epoch: number,
   *     hosts: ReadonlyArray<DescribedConnectivityHost>,
   *     recentTransitions: ReadonlyArray<ConnectivityTransition>,
   *   }>,
   *   eventLog: Readonly<{ state: string, summary: string, directory: string | null }>,
   * }} DescribedHealth
   * @typedef {{
   *   local: number,
   *   tool: number,
   *   gitSync: number,
   *   api: number,
   *   error: number,
   * }} ActivityBarShares
   * @typedef {{
   *   height: number,
   *   kind: ActivityBarKind,
   *   apiOk: number,
   *   gitSyncOk: number,
   *   toolOk: number,
   *   errorCount: number,
   *   localCount: number,
   *   bytes: number,
   *   bytesIn: number,
   *   bytesOut: number,
   *   shares: Readonly<ActivityBarShares>,
   * }} ScaledActivityBar
   * @typedef {{
   *   headSlot: number | null,
   *   slotOffsetMs: number | null,
   *   receivedAtMs: number,
   * }} ActivityClock
   * @typedef {{
   *   buckets: ReadonlyArray<ReadonlyArray<number>>,
   *   bucketS?: number,
   *   headSlot?: number | null,
   *   slotOffsetMs?: number | null,
   *   receivedAtMs?: number,
   *   inFlight?: { api?: number, gitSync?: number, git_sync?: number, tool?: number, local?: number },
   *   refreshing?: boolean,
   * }} ActivityConveyorIngest
   * @typedef {{
   *   history: ReadonlyArray<ScaledActivityBar>,
   *   live: ScaledActivityBar,
   *   historyCount: number,
   *   hasActive: boolean,
   * }} ActivityConveyorWindow
   * @typedef {{
   *   currentSlot: number,
   *   phase: number,
   *   rawPhase: number,
   *   bucketMs: number,
   *   active: boolean,
   *   reducedMotion: boolean,
   *   dataVersion: number,
   *   live: ScaledActivityBar,
   *   window(barCount: number): ActivityConveyorWindow,
   *   history(visibleCount: number): ReadonlyArray<ScaledActivityBar>,
   * }} ActivityConveyorFrame
   * @typedef {{
   *   now?: () => number,
   *   requestAnimationFrame?: (cb: (timestamp: number) => void) => number,
   *   cancelAnimationFrame?: (id: number) => void,
   *   prefersReducedMotion?: () => boolean,
   *   isHidden?: () => boolean,
   *   bucketMs?: number,
   *   maxSlots?: number,
   *   initialWindowCount?: number,
   *   includeLive?: boolean,
   *   activeCategories?: ReadonlyArray<TrafficFilterCategory> | null,
   *   onFrame?: (frame: ActivityConveyorFrame) => void,
   * }} ActivityConveyorDeps
   * @typedef {{
   *   bucketSeconds: number,
   *   rateWindowSeconds: number,
   *   totalWindowSeconds: number,
   * }} ActivityIntervalSettings
   * @typedef {{
   *   totalLocal: number,
   *   totalTool: number,
   *   totalGitSync: number,
   *   totalApi: number,
   *   totalErr: number,
   *   tools: Readonly<Record<string, Readonly<{ ok: number, errors: number, bytesIn: number }>>>,
   *   totalBytesIn: number,
   *   totalBytesOut: number,
   *   totalBytes: number,
   *   rateBytesInPerSec: number,
   *   rateBytesOutPerSec: number,
   *   bucketSeconds: number,
   *   rateWindowSeconds: number,
   *   windowSeconds: number,
   *   windowLabel: string,
   *   idle: boolean,
   *   hiddenLocal: boolean,
   *   offline: boolean,
   *   text: string,
   *   rateInLabel: string,
   *   rateOutLabel: string,
   *   totalsLabel: string,
   *   bytesInLabel: string,
   *   bytesOutLabel: string,
   *   bandwidthTip: string,
   * }} ActivitySummaryModel
   * @typedef {DescribedHealth & {
   *   serverHealth: ServerHealthSnapshot | null,
   *   buckets: ReadonlyArray<ReadonlyArray<number>>,
   *   activityClock: Readonly<ActivityClock> | null,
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
   *     onHealthUpdate?: (payload: ServerHealthSnapshot | HealthUpdateDelta) => void,
   *   }) => () => void) | null,
   *   idlePollMs?: number,
   *   glidePollMs?: number,
   *   livePollMs?: number,
   *   folderPollMs?: number,
   * }} HealthMonitorDeps
   * @typedef {{
   *   refresh(): void,
   *   setView(view: "errors" | "timeline" | "kinds" | "latency"): void,
   *   setCategories?(categories: ReadonlyArray<TrafficFilterCategory>): void,
   *   getCategories?(): ReadonlyArray<TrafficFilterCategory>,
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
   *       categories?: ReadonlyArray<TrafficFilterCategory>,
   *       filter?: "network" | "all",
   *       limit?: number,
   *       compact?: boolean,
   *       showFilterToggle?: boolean,
   *       onViewChange?: (view: "errors" | "timeline" | "kinds" | "latency") => void,
   *       onCategoriesChange?: (categories: ReadonlyArray<TrafficFilterCategory>) => void,
   *       onFilterChange?: (filter: "network" | "all") => void,
   *     },
   *   ) => LiveMinibrowserHandle,
   * }} EventLogPluginExports
   * @typedef {{
   *   doc?: Document,
   *   win?: Window,
   *   button?: HTMLElement | null,
   *   monitor?: ReturnType<typeof createHealthMonitor>,
   *   monitorDeps?: HealthMonitorDeps,
   *   fetch?: typeof fetch,
   *   now?: () => number,
   *   setTimeout?: (cb: () => void, ms: number) => unknown,
   *   clearTimeout?: (id: unknown) => void,
   *   setInterval?: (cb: () => void, ms: number) => unknown,
   *   clearInterval?: (id: unknown) => void,
   *   loadEventLogPlugin?: () => Promise<EventLogPluginExports>,
   *   githubEnabled?: boolean,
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

  /** @param {unknown} raw @returns {number | null} */
  function parseHeaderInt(raw) {
    if (typeof raw !== "string" || !/^\d+$/.test(raw.trim())) {
      return null;
    }
    const parsed = Number.parseInt(raw.trim(), 10);
    return Number.isSafeInteger(parsed) ? parsed : null;
  }

  /** @returns {number} */
  function defaultNowMs() {
    if (typeof performance !== "undefined" && typeof performance.now === "function") {
      return performance.now();
    }
    return Date.now();
  }

  /** @param {number} bytes @returns {string} */
  function defaultFormatBytes(bytes) {
    const value = nonNegative(bytes);
    if (value < 1024) {
      return `${Math.round(value)} B`;
    }
    const kb = value / 1024;
    if (kb < 1024) {
      return `${kb < 10 ? kb.toFixed(1) : Math.round(kb)} KB`;
    }
    const mb = kb / 1024;
    if (mb < 1024) {
      return `${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB`;
    }
    const gb = mb / 1024;
    return `${gb.toFixed(1)} GB`;
  }

  /**
   * Whether any of the trailing *count* buckets contain non-idle activity.
   *
   * @param {ReadonlyArray<ReadonlyArray<number>> | null | undefined} buckets
   * @param {number} count
   * @returns {boolean}
   */
  function hasRecentBucketActivity(buckets, count) {
    if (!Array.isArray(buckets) || buckets.length === 0 || count <= 0) {
      return false;
    }
    const recent = buckets.slice(-count);
    for (const bucket of recent) {
      if (!Array.isArray(bucket)) {
        continue;
      }
      for (let index = 0; index < bucket.length; index += 1) {
        if (nonNegative(bucket[index]) > 0) {
          return true;
        }
      }
    }
    return false;
  }

  /**
   * @typedef {"idle" | "discrete"} ActivityBarTickMode
   * @typedef {{
   *   mode: ActivityBarTickMode,
   *   sliceMode: ActivityBarSliceMode,
   *   totalOps: number,
   *   bricks: number,
   *   overflow: boolean,
   *   heightPx: number,
   *   local: number,
   *   tool: number,
   *   gitSync: number,
   *   api: number,
   *   error: number,
   * }} ActivityBarTickPlan
   * @typedef {{
   *   maxDiscreteTicks: number,
   *   trackHeightPx: number,
   *   brickHeightPx?: number,
   *   gapPx?: number,
   *   sliceMode?: ActivityBarSliceMode,
   * }} ActivityBarTickConfig
   */

  /** @type {Readonly<ActivityBarShares>} */
  const IDLE_SHARES = Object.freeze({ local: 0, tool: 0, gitSync: 0, api: 0, error: 0 });
  /** @type {Readonly<ActivityBarTickPlan>} */
  const IDLE_TICK_PLAN = Object.freeze({
    mode: /** @type {ActivityBarTickMode} */ ("idle"),
    sliceMode: ACTIVITY_METER_CONFIG.barSliceMode,
    totalOps: 0,
    bricks: 0,
    overflow: false,
    heightPx: 0,
    local: 0,
    tool: 0,
    gitSync: 0,
    api: 0,
    error: 0,
  });
  /** @type {Readonly<ScaledActivityBar>} */
  const IDLE_BAR = Object.freeze({
    height: 0,
    kind: /** @type {ActivityBarKind} */ ("idle"),
    apiOk: 0,
    gitSyncOk: 0,
    toolOk: 0,
    errorCount: 0,
    localCount: 0,
    bytes: 0,
    bytesIn: 0,
    bytesOut: 0,
    shares: IDLE_SHARES,
  });

  /**
   * @param {ScaledActivityBar | undefined} left
   * @param {ScaledActivityBar} right
   */
  function scaledBarsEqual(left, right) {
    return (
      left !== undefined &&
      left.kind === right.kind &&
      left.height === right.height &&
      left.apiOk === right.apiOk &&
      left.gitSyncOk === right.gitSyncOk &&
      left.toolOk === right.toolOk &&
      left.errorCount === right.errorCount &&
      left.localCount === right.localCount &&
      left.bytesIn === right.bytesIn &&
      left.bytesOut === right.bytesOut
    );
  }

  /**
   * Merge a minimal SSE `HealthUpdate` delta onto the last full `/api/health` snapshot
   * without clobbering `mode`, `subsystems`, `activity`, or `event_log`.
   *
   * @param {ServerHealthSnapshot | null} base
   * @param {HealthUpdateDelta} delta
   * @returns {ServerHealthSnapshot}
   */
  function mergeSseHealthDelta(base, delta) {
    const prev = base ?? {};
    const prevConn = prev.connectivity ?? {};
    const nextLevel =
      typeof delta.level === "string" && delta.level
        ? delta.level
        : typeof delta.state === "string" && delta.state
          ? delta.state
          : prev.level;
    const nextState =
      typeof delta.state === "string" && delta.state
        ? delta.state
        : typeof delta.level === "string" && delta.level
          ? delta.level
          : prevConn.state;
    const nextManualOffline =
      nextLevel === "manual_offline" || nextState === "manual_offline"
        ? true
        : nextLevel === "online" || nextState === "online"
          ? false
          : prevConn.manual_offline === true;
    const nextCause = Object.hasOwn(delta, "cause")
      ? typeof delta.cause === "string" && delta.cause
        ? delta.cause
        : null
      : (prevConn.cause ?? null);
    const nextEpoch =
      typeof delta.recovery_epoch === "number" &&
      Number.isFinite(delta.recovery_epoch) &&
      delta.recovery_epoch >= 0
        ? Math.floor(delta.recovery_epoch)
        : nonNegative(prevConn.recovery_epoch);
    return {
      ...prev,
      level: nextLevel,
      connectivity: {
        ...prevConn,
        state: nextState,
        cause: nextCause,
        manual_offline: nextManualOffline,
        recovery_epoch: nextEpoch,
      },
    };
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
    const rawDepends =
      rec.dependsOnRemote !== undefined ? rec.dependsOnRemote : rec.depends_on_remote;
    /** @type {HealthSubsystem} */
    const item = {
      id,
      level: normalizeSubsystemLevel(rec.level),
      summary: typeof rec.summary === "string" ? rec.summary : "",
      detail: typeof rec.detail === "string" ? rec.detail : "",
      last_ok_at: typeof rec.last_ok_at === "string" ? rec.last_ok_at : null,
      refreshing: rec.refreshing === true,
      reset_at: typeof rec.reset_at === "string" ? rec.reset_at : null,
      consecutive_failures: nonNegative(rec.consecutive_failures),
      dependsOnRemote: rawDepends === true ? true : rawDepends === false ? false : undefined,
    };
    return Object.freeze(item);
  }

  /** @type {Readonly<Record<string, string>>} */
  const CONNECTIVITY_CAUSE_LABELS = Object.freeze({
    dns_failed: "DNS lookup failed",
    connect_refused: "connection refused",
    connect_timeout: "connection timed out",
    network_unreachable: "network unreachable",
    connect_failed: "connection failed",
    connection_reset: "connection dropped",
    tls_failed: "TLS handshake failed",
    proxy_auth_required: "proxy authentication required",
    proxy_failed: "proxy connection failed",
    stalled: "request stalled",
    no_answer: "no response in time",
    auth_refused: "authentication refused",
    forbidden: "access refused",
    not_found: "not found",
    rate_limited: "rate limit reached",
    server_error: "remote server error",
    not_signed_in: "not signed in",
  });

  const TRANSPORT_SLOW_CAUSES = new Set([
    "connect_timeout",
    "stalled",
    "no_answer",
    "connection_reset",
    "tls_failed",
    "dns_failed",
    "connect_refused",
    "network_unreachable",
    "connect_failed",
    "proxy_failed",
    "proxy_auth_required",
  ]);

  /** @param {string} host @returns {boolean} */
  function isGithubHost(host) {
    const normalized = host.trim().toLowerCase().replace(/\.$/, "");
    return normalized === "github.com" || normalized.endsWith(".github.com");
  }

  /** @param {string | null | undefined} cause @returns {string} */
  function formatConnectivityCause(cause) {
    if (typeof cause !== "string" || !cause.trim()) {
      return "";
    }
    const key = cause.trim();
    return CONNECTIVITY_CAUSE_LABELS[key] ?? key.replace(/_/g, " ");
  }

  /** @param {unknown} value @returns {number | null} */
  function parseTimestampMs(value) {
    if (typeof value === "number" && Number.isFinite(value) && value > 0) {
      return value > 1e11 ? value : value * 1000;
    }
    if (typeof value === "string" && value.trim()) {
      const parsed = Date.parse(value.trim());
      return Number.isFinite(parsed) ? parsed : null;
    }
    return null;
  }

  /** @param {number} seconds @returns {string} */
  function formatDurationSeconds(seconds) {
    const safe = Math.max(0, seconds);
    if (safe < 1) {
      return "<1s";
    }
    if (safe < 60) {
      return `${Math.round(safe)}s`;
    }
    const totalSeconds = Math.round(safe);
    if (totalSeconds < 3600) {
      const mins = Math.floor(totalSeconds / 60);
      const secs = totalSeconds % 60;
      return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
    }
    const hours = Math.floor(totalSeconds / 3600);
    const mins = Math.round((totalSeconds % 3600) / 60);
    return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`;
  }

  /** @param {number} ageMs @returns {string} */
  function formatRelativeAge(ageMs) {
    const safeMs = Math.max(0, ageMs);
    if (safeMs < 5000) {
      return "just now";
    }
    if (safeMs < 60000) {
      return `${Math.round(safeMs / 1000)}s ago`;
    }
    if (safeMs < 3600000) {
      return `${Math.round(safeMs / 60000)}m ago`;
    }
    return `${Math.round(safeMs / 3600000)}h ago`;
  }

  /** @param {unknown} raw @returns {ConnectivityProbeSummary | null} */
  function normalizeProbeSummary(raw) {
    if (!raw || typeof raw !== "object") {
      return null;
    }
    const rec = asRecord(raw);
    if (typeof rec.reachable !== "boolean") {
      return null;
    }
    const latency =
      typeof rec.latency_ms === "number" && Number.isFinite(rec.latency_ms) && rec.latency_ms >= 0
        ? Math.round(rec.latency_ms * 10) / 10
        : null;
    return Object.freeze({
      target: typeof rec.target === "string" && rec.target ? rec.target : null,
      verdict: typeof rec.verdict === "string" && rec.verdict ? rec.verdict : null,
      reachable: rec.reachable,
      latency_ms: latency,
      probed_at: typeof rec.probed_at === "string" && rec.probed_at ? rec.probed_at : null,
    });
  }

  /** @param {ConnectivityProbeSummary | null | undefined} probe @returns {string} */
  function formatProbeSummary(probe) {
    if (!probe) {
      return "";
    }
    if (probe.reachable) {
      if (probe.latency_ms !== null) {
        const latencyText =
          probe.latency_ms < 1000
            ? `${Math.round(probe.latency_ms)} ms`
            : `${(probe.latency_ms / 1000).toFixed(1)} s`;
        return `Probe: reachable in ${latencyText}`;
      }
      return "Probe: reachable";
    }
    if (probe.verdict) {
      return `Probe: unreachable (${formatConnectivityCause(probe.verdict)})`;
    }
    return "Probe: unreachable";
  }

  /**
   * Format a human-readable countdown to `next_probe_at`, or `null` when absent/invalid.
   *
   * @param {string | number | null | undefined} nextProbeAt
   * @param {number} [nowMs]
   * @returns {string | null}
   */
  function formatNextProbeCountdown(nextProbeAt, nowMs = Date.now()) {
    const targetMs = parseTimestampMs(nextProbeAt);
    if (targetMs === null) {
      return null;
    }
    const remainingS = Math.ceil((targetMs - nowMs) / 1000);
    if (remainingS <= 0) {
      return "Check due now";
    }
    if (remainingS < 60) {
      return `Next check in ${remainingS}s`;
    }
    const mins = Math.floor(remainingS / 60);
    const secs = remainingS % 60;
    return secs > 0 ? `Next check in ${mins}m ${secs}s` : `Next check in ${mins}m`;
  }

  /** @param {unknown} raw @returns {ReadonlyArray<ConnectivityTransition>} */
  function normalizeConnectivityTransitions(raw) {
    if (!Array.isArray(raw) || raw.length === 0) {
      return Object.freeze([]);
    }
    /** @type {ConnectivityTransition[]} */
    const out = [];
    for (const item of raw) {
      const rec = asRecord(item);
      const fromState = typeof rec.from_state === "string" ? rec.from_state : "";
      const toState = typeof rec.to_state === "string" ? rec.to_state : "";
      if (!fromState || !toState) {
        continue;
      }
      const durationS =
        typeof rec.duration_s === "number" && Number.isFinite(rec.duration_s) && rec.duration_s >= 0
          ? rec.duration_s
          : null;
      out.push(
        Object.freeze({
          at: typeof rec.at === "string" ? rec.at : "",
          host: typeof rec.host === "string" && rec.host ? rec.host : null,
          from_state: fromState,
          to_state: toState,
          cause: typeof rec.cause === "string" && rec.cause ? rec.cause : null,
          duration_s: durationS,
          probe: normalizeProbeSummary(rec.probe),
          detail: typeof rec.detail === "string" && rec.detail.trim() ? rec.detail.trim() : null,
        }),
      );
    }
    return Object.freeze(out);
  }

  const INTERNAL_HINT_DETAILS = new Set([
    "user_check",
    "user_manual_online",
    "user_manual_offline",
    "browser_online",
    "browser_offline",
  ]);

  /**
   * Normalize per-host connectivity records, enriching each non-online host with the
   * latest sanitized transition `detail` for that host only when the most recent
   * transition matches the current state and cause (preventing stale details from
   * leaking across separate outage episodes).
   *
   * @param {unknown} rawHosts
   * @param {ReadonlyArray<ConnectivityTransition>} transitions
   * @returns {ReadonlyArray<DescribedConnectivityHost>}
   */
  function normalizeConnectivityHosts(rawHosts, transitions) {
    const rec = asRecord(rawHosts);
    const entries = Object.entries(rec);
    if (entries.length === 0) {
      return Object.freeze([]);
    }
    /** @type {Map<string, ConnectivityTransition>} */
    const latestByHost = new Map();
    for (const tr of transitions) {
      if (tr.host) {
        latestByHost.set(tr.host, tr);
      }
    }
    /** @type {Record<string, number>} */
    const stateRank = { offline: 0, degraded: 1, manual_offline: 2, online: 3 };
    /** @type {DescribedConnectivityHost[]} */
    const hosts = [];
    for (const [hostName, rawHost] of entries) {
      if (!hostName) {
        continue;
      }
      const info = asRecord(rawHost);
      const state = typeof info.state === "string" && info.state ? info.state : "online";
      const cause = typeof info.cause === "string" && info.cause ? info.cause : null;
      const latest = latestByHost.get(hostName);
      const detail =
        latest?.detail &&
        !INTERNAL_HINT_DETAILS.has(latest.detail) &&
        latest.to_state === state &&
        (!latest.cause || !cause || latest.cause === cause)
          ? latest.detail
          : null;
      const failingSince =
        typeof info.failing_since === "string" && info.failing_since
          ? info.failing_since
          : typeof info.since === "string" && info.since
            ? info.since
            : null;
      const nextProbeRaw = info.next_probe_at;
      const nextProbeAt =
        typeof nextProbeRaw === "string" && nextProbeRaw
          ? nextProbeRaw
          : typeof nextProbeRaw === "number" && Number.isFinite(nextProbeRaw)
            ? nextProbeRaw
            : null;
      hosts.push(
        Object.freeze({
          host: hostName,
          state,
          cause,
          detail,
          consecutiveFailures: nonNegative(info.consecutive_failures),
          failingSince,
          lastOkAt: typeof info.last_ok_at === "string" && info.last_ok_at ? info.last_ok_at : null,
          nextProbeAt,
          probe: normalizeProbeSummary(info.probe),
        }),
      );
    }
    hosts.sort((a, b) => {
      const rankDiff = (stateRank[a.state] ?? 9) - (stateRank[b.state] ?? 9);
      return rankDiff !== 0 ? rankDiff : a.host.localeCompare(b.host);
    });
    return Object.freeze(hosts);
  }

  /**
   * Build a subtle single-line recent-recovery summary when `recent_transitions` holds a
   * recovery back to `"online"` from `"degraded"` or `"offline"` within *windowMs*.
   *
   * @param {ReadonlyArray<ConnectivityTransition> | null | undefined} transitions
   * @param {number} [nowMs]
   * @param {number} [windowMs]
   * @returns {DescribedRecentRecovery | null}
   */
  function describeRecentRecovery(
    transitions,
    nowMs = Date.now(),
    windowMs = RECENT_RECOVERY_WINDOW_MS,
  ) {
    if (!Array.isArray(transitions) || transitions.length === 0) {
      return null;
    }
    let recoveryIndex = -1;
    for (let index = transitions.length - 1; index >= 0; index -= 1) {
      const entry = transitions[index];
      if (
        entry.to_state === "online" &&
        (entry.from_state === "degraded" || entry.from_state === "offline")
      ) {
        recoveryIndex = index;
        break;
      }
    }
    if (recoveryIndex < 0) {
      return null;
    }
    const recovery = transitions[recoveryIndex];
    const atMs = parseTimestampMs(recovery.at);
    if (atMs === null) {
      return null;
    }
    const ageMs = nowMs - atMs;
    if (ageMs > windowMs || ageMs < -60_000) {
      return null;
    }
    let cause = recovery.cause;
    let detail =
      recovery.detail && !INTERNAL_HINT_DETAILS.has(recovery.detail) ? recovery.detail : null;
    if (!cause && !detail) {
      for (let index = recoveryIndex - 1; index >= 0; index -= 1) {
        const prev = transitions[index];
        if (
          prev.host === recovery.host &&
          (prev.to_state === "degraded" || prev.to_state === "offline")
        ) {
          cause = prev.cause;
          detail = prev.detail && !INTERNAL_HINT_DETAILS.has(prev.detail) ? prev.detail : null;
          break;
        }
      }
    }
    const ageLabel = formatRelativeAge(ageMs);
    const durationPart =
      recovery.duration_s !== null
        ? ` after ${formatDurationSeconds(recovery.duration_s)} ${recovery.from_state}`
        : ` from ${recovery.from_state}`;
    const reasonText = detail || formatConnectivityCause(cause);
    /** @type {string[]} */
    const contextParts = [];
    if (recovery.host) {
      contextParts.push(recovery.host);
    }
    if (reasonText) {
      contextParts.push(reasonText);
    }
    const contextPart = contextParts.length > 0 ? ` (${contextParts.join(" · ")})` : "";
    const summaryText = `Recovered ${ageLabel}${durationPart}${contextPart}`;
    const recentSlice = transitions.slice(-5).reverse();
    return Object.freeze({
      at: recovery.at,
      host: recovery.host,
      fromState: recovery.from_state,
      durationS: recovery.duration_s,
      cause,
      detail,
      summaryText,
      transitions: Object.freeze(recentSlice),
    });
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
    const recentTransitions = normalizeConnectivityTransitions(connRaw.recent_transitions);
    const connectivityHosts = normalizeConnectivityHosts(connRaw.hosts, recentTransitions);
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
    const offlineHosts = connectivityHosts.filter((entry) => entry.state === "offline");
    const degradedHosts = connectivityHosts.filter((entry) => entry.state === "degraded");
    const anyRemoteSubsystemOffline = allSubsystems.some(
      (entry) =>
        entry.level === "offline" &&
        (entry.dependsOnRemote === true || (mode !== "folder" && entry.dependsOnRemote !== false)),
    );
    const degradedSubsystems = allSubsystems.filter(
      (entry) => entry.level === "degraded" || entry.level === "disconnected",
    );
    const anySubsystemDegraded = degradedSubsystems.length > 0;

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
    const inFlightApi = nonNegative(rawInFlight?.api);
    const inFlightGitSync = nonNegative(rawInFlight?.git_sync);
    const inFlightTool = nonNegative(rawInFlight?.tool);
    const inFlightLocal = nonNegative(rawInFlight?.local);
    /** @type {Record<string, number>} */
    const inFlightByTool = {};
    const rawByTool = asRecord(rawInFlight?.by_tool);
    for (const [toolId, countVal] of Object.entries(rawByTool)) {
      const n = nonNegative(countVal);
      if (toolId && n > 0) {
        inFlightByTool[toolId] = Math.round(n);
      }
    }
    const inFlightNames = Array.isArray(rawInFlight?.names)
      ? rawInFlight.names.filter((name) => typeof name === "string" && name.length > 0).slice(0, 6)
      : [];

    const eventLogRaw = serverHealth?.event_log;
    const eventLogState =
      typeof eventLogRaw?.state === "string" && eventLogRaw.state ? eventLogRaw.state : "ready";
    const eventLogSummary =
      typeof eventLogRaw?.summary === "string" && eventLogRaw.summary
        ? eventLogRaw.summary
        : eventLogState === "off" || eventLogState === "disabled"
          ? "Activity log is turned off."
          : eventLogState === "paused"
            ? "Activity log is paused."
            : eventLogState === "failed"
              ? "Activity log is unavailable."
              : "";
    const eventLogDirectory =
      typeof eventLogRaw?.directory === "string" && eventLogRaw.directory.trim()
        ? eventLogRaw.directory.trim()
        : null;

    let label = "Online";
    let ariaLabel = "Network and logs (online)";
    let summary =
      mode === "folder" ? "Connected to this local folder." : "Connected and up to date.";

    if (level === "disconnected") {
      label = "No server";
      ariaLabel = "Network and logs (server disconnected)";
      summary = "The local Metabrowser server is not responding.";
    } else if (level === "offline") {
      if (manualOffline) {
        label = "Offline";
        ariaLabel = "Network and logs (working offline)";
        summary = "Working offline. Local files stay available.";
      } else if (offlineHosts.length > 0) {
        const allGithub = offlineHosts.every((entry) => isGithubHost(entry.host));
        const primary = offlineHosts[0];
        const reasonText = primary.detail || formatConnectivityCause(primary.cause);
        const hostText =
          offlineHosts.length === 1
            ? primary.host
            : `${primary.host} and ${offlineHosts.length - 1} other ${offlineHosts.length - 1 === 1 ? "host" : "hosts"}`;
        label = allGithub ? "GitHub offline" : "Offline";
        ariaLabel = allGithub
          ? "Network and logs (GitHub offline)"
          : "Network and logs (remote host offline)";
        summary = reasonText
          ? `Cannot reach ${hostText} (${reasonText}). Local files stay available.`
          : `Cannot reach ${hostText}. Local files stay available.`;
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
      } else if (degradedHosts.length > 0) {
        const allGithub = degradedHosts.every((entry) => isGithubHost(entry.host));
        const primary = degradedHosts[0];
        const reasonText = primary.detail || formatConnectivityCause(primary.cause);
        const isSlowTransport = primary.cause !== null && TRANSPORT_SLOW_CAUSES.has(primary.cause);
        label = allGithub && isSlowTransport ? "GitHub slow" : "Degraded";
        ariaLabel =
          label === "GitHub slow"
            ? "Network and logs (GitHub slow)"
            : "Network and logs (degraded)";
        summary = reasonText
          ? `${primary.host} is degraded (${reasonText}). Local files stay available.`
          : `${primary.host} is degraded. Local files stay available.`;
      } else {
        label = "Degraded";
        ariaLabel = "Network and logs (degraded)";
        const hasRemoteDegraded =
          (usesRemote && serverDegraded) ||
          degradedSubsystems.some(
            (entry) =>
              entry.dependsOnRemote === true ||
              (mode !== "folder" && entry.dependsOnRemote !== false),
          );
        if (hasRemoteDegraded) {
          summary = "Some remote updates are slow or unavailable.";
        } else {
          const localDegraded = degradedSubsystems.find(
            (entry) => typeof entry.summary === "string" && entry.summary.length > 0,
          );
          summary = localDegraded?.summary || "A local tool reported errors.";
        }
      }
    }

    /** @type {string[]} */
    const detailLines = [];
    if (inFlightApi > 0 || inFlightGitSync > 0 || opts.refreshing === true) {
      detailLines.push("Remote updates in progress.");
    } else if (inFlightTool > 0) {
      const toolNames = Object.keys(inFlightByTool);
      detailLines.push(
        toolNames.length > 0
          ? `Running ${toolNames.join(", ")}.`
          : "External tool activity in progress.",
      );
    } else if (inFlightLocal > 0) {
      detailLines.push("Local project updates in progress.");
    }
    for (const subsystem of allSubsystems) {
      if (detailLines.length >= 2) {
        break;
      }
      if (subsystem.level !== "online" && subsystem.summary && subsystem.summary !== summary) {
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
        api: inFlightApi,
        gitSync: inFlightGitSync,
        tool: inFlightTool,
        local: inFlightLocal,
        byTool: Object.freeze(inFlightByTool),
        names: Object.freeze(inFlightNames),
      }),
      subsystems: Object.freeze(allSubsystems),
      connectivity: Object.freeze({
        state: serverState,
        cause: typeof connRaw.cause === "string" && connRaw.cause ? connRaw.cause : null,
        manual_offline: manualOffline,
        constrained: connRaw.constrained === true,
        recovery_epoch: nonNegative(connRaw.recovery_epoch),
        hosts: connectivityHosts,
        recentTransitions,
      }),
      eventLog: Object.freeze({
        state: eventLogState,
        summary: eventLogSummary,
        directory: eventLogDirectory,
      }),
    });
  }

  /**
   * Resolve the configured bar slice mode (`"fixed"` | `"bytes"` | `"latency"`),
   * honoring `METABROWSER_SETTINGS.ACTIVITY_METER.barSliceMode` (or `bar_slice_mode`)
   * and defaulting to `ACTIVITY_METER_CONFIG.barSliceMode` (`"fixed"`).
   *
   * `"fixed"` is the sole implemented brick-sizing mode today; `"bytes"` and `"latency"`
   * are reserved configuration values kept on the settings seam for future sizing modes
   * and currently plan fixed-height bricks.
   *
   * @param {Record<string, unknown> | null | undefined} [settingsOverride]
   * @returns {ActivityBarSliceMode}
   */
  function resolveActivityBarSliceMode(settingsOverride = null) {
    const raw = asRecord(settingsOverride);
    const candidate = raw.barSliceMode ?? raw.bar_slice_mode;
    if (candidate === "fixed" || candidate === "bytes" || candidate === "latency") {
      return candidate;
    }
    return ACTIVITY_METER_CONFIG.barSliceMode;
  }

  /**
   * Scale recent activity buckets into normalized MenuMeters stacked bars.
   *
   * Each bucket is `[api_ok, git_sync_ok, error_count, local_count, bytes_in, bytes_out, tool_ok]`
   * (legacy 6-element tuples degrade cleanly with `tool_ok = 0`).
   * Returns exactly `barCount` entries, left-padded with idle zeros when fewer buckets are
   * present. Completely idle buckets produce height `0` (rendered as a 1 px hairline).
   * Height grows linearly in fixed request bricks up to `POPOVER_MAX_DISCRETE_TICKS`
   * and byte-only buckets occupy 1 fixed `local` brick.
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
      result.push(IDLE_BAR);
    }
    for (const bucket of source) {
      const tuple = Array.isArray(bucket) ? bucket : [];
      const apiOk = nonNegative(tuple[0]);
      const gitSyncOk = nonNegative(tuple[1]);
      const errorCount = nonNegative(tuple[2]);
      const localCount = nonNegative(tuple[3]);
      const bytesIn = nonNegative(tuple[4]);
      const bytesOut = nonNegative(tuple[5]);
      const toolOk = nonNegative(Number(tuple[6] || 0));
      const totalOps = apiOk + gitSyncOk + toolOk + errorCount + localCount;
      const totalBytes = bytesIn + bytesOut;
      if (totalOps === 0 && totalBytes === 0) {
        result.push(IDLE_BAR);
        continue;
      }
      /** @type {ActivityBarKind} */
      const kind =
        errorCount > 0
          ? "error"
          : apiOk > 0
            ? "api"
            : gitSyncOk > 0
              ? "git_sync"
              : toolOk > 0
                ? "tool"
                : "local";
      const units = totalOps > 0 ? totalOps : 1;
      const height = Math.min(1, Number((units / POPOVER_MAX_DISCRETE_TICKS).toFixed(3)));
      /** @type {Readonly<ActivityBarShares>} */
      const shares =
        totalOps > 0
          ? Object.freeze({
              local: Number((localCount / totalOps).toFixed(4)),
              tool: Number((toolOk / totalOps).toFixed(4)),
              gitSync: Number((gitSyncOk / totalOps).toFixed(4)),
              api: Number((apiOk / totalOps).toFixed(4)),
              error: Number((errorCount / totalOps).toFixed(4)),
            })
          : Object.freeze({ local: 1, tool: 0, gitSync: 0, api: 0, error: 0 });
      result.push(
        Object.freeze({
          height,
          kind,
          apiOk,
          gitSyncOk,
          toolOk,
          errorCount,
          localCount,
          bytes: totalBytes,
          bytesIn,
          bytesOut,
          shares,
        }),
      );
    }
    return result;
  }

  /**
   * Normalize a list of traffic filter categories into canonical order, never empty.
   *
   * @param {ReadonlyArray<string> | null | undefined} categories
   * @param {ReadonlyArray<TrafficFilterCategory>} [fallback]
   * @returns {ReadonlyArray<TrafficFilterCategory>}
   */
  function normalizeMeterCategories(categories, fallback = HEADER_TRAFFIC_CATEGORIES) {
    if (!Array.isArray(categories)) {
      return [...fallback];
    }
    const set = new Set(categories);
    const ordered = ALL_TRAFFIC_CATEGORIES.filter((cat) => set.has(cat));
    return ordered.length > 0 ? ordered : [...fallback];
  }

  /**
   * Toggle one traffic category in *categories*, never allowing 0 active categories.
   *
   * @param {ReadonlyArray<TrafficFilterCategory>} categories
   * @param {TrafficFilterCategory} target
   * @returns {ReadonlyArray<TrafficFilterCategory>}
   */
  function toggleMeterCategory(categories, target) {
    const current = normalizeMeterCategories(categories);
    if (current.includes(target)) {
      if (current.length <= 1) {
        return current;
      }
      return current.filter((cat) => cat !== target);
    }
    return normalizeMeterCategories([...current, target], current);
  }

  /**
   * Filter one `ScaledActivityBar` to the enabled *categories*. Errors always remain
   * visible so failures are never hidden by category toggles; byte-only local buckets
   * render only when `"local"` is enabled.
   *
   * @param {ScaledActivityBar} entry
   * @param {ReadonlyArray<TrafficFilterCategory> | null | undefined} categories
   * @returns {ScaledActivityBar}
   */
  function filterActivityBar(entry, categories) {
    if (!Array.isArray(categories) || entry.kind === "idle") {
      return entry;
    }
    const allowApi = categories.includes("api");
    const allowGitSync = categories.includes("git_sync");
    const allowTool = categories.includes("tool");
    const allowLocal = categories.includes("local");
    if (allowApi && allowGitSync && allowTool && allowLocal) {
      return entry;
    }
    const entryTool = nonNegative(entry.toolOk);
    const originalOps =
      entry.apiOk + entry.gitSyncOk + entryTool + entry.localCount + entry.errorCount;
    const apiOk = allowApi ? entry.apiOk : 0;
    const gitSyncOk = allowGitSync ? entry.gitSyncOk : 0;
    const toolOk = allowTool ? entryTool : 0;
    const localCount = allowLocal ? entry.localCount : 0;
    const errorCount = entry.errorCount;
    const totalOps = apiOk + gitSyncOk + toolOk + localCount + errorCount;
    // Only synthesize a byte-only local brick when the raw bucket itself had zero ops
    // (never turn a filtered-out remote or tool bucket carrying bytes into a phantom local bar).
    const hasVisibleBytes = allowLocal && originalOps === 0 && entry.bytes > 0;
    if (totalOps === 0 && !hasVisibleBytes) {
      return IDLE_BAR;
    }
    /** @type {ActivityBarKind} */
    const kind =
      errorCount > 0
        ? "error"
        : apiOk > 0
          ? "api"
          : gitSyncOk > 0
            ? "git_sync"
            : toolOk > 0
              ? "tool"
              : "local";
    const shares = Object.freeze({
      local: totalOps > 0 ? Number((localCount / totalOps).toFixed(4)) : hasVisibleBytes ? 1 : 0,
      tool: totalOps > 0 ? Number((toolOk / totalOps).toFixed(4)) : 0,
      gitSync: totalOps > 0 ? Number((gitSyncOk / totalOps).toFixed(4)) : 0,
      api: totalOps > 0 ? Number((apiOk / totalOps).toFixed(4)) : 0,
      error: totalOps > 0 ? Number((errorCount / totalOps).toFixed(4)) : 0,
    });
    const units = totalOps > 0 ? totalOps : 1;
    return Object.freeze({
      ...entry,
      kind,
      height: Math.min(1, Number((units / POPOVER_MAX_DISCRETE_TICKS).toFixed(3))),
      localCount,
      toolOk,
      gitSyncOk,
      apiOk,
      errorCount,
      shares,
    });
  }

  /**
   * Plan additive fixed-height request bricks (`brickHeightPx`, separated by `gapPx`) for
   * one scaled activity bar.
   *
   * - Idle (`kind === "idle"` or no ops and no bytes): `mode: "idle"`, `bricks: 0`, `heightPx: 0`.
   * - Byte-only (`totalOps === 0 && bytes > 0`): 1 fixed `local` brick (`overflow: false`).
   * - Unsaturated (`1 <= totalOps <= cap`): 1 fixed brick per request in its exact category
   *   (`heightPx = totalOps * brickPx + (totalOps - 1) * gapPx`, `overflow: false`).
   * - Saturated (`totalOps > cap`): NEVER collapses into an unsubdivided solid slab — fills
   *   all `cap` fixed bricks (`overflow: true`), allocating across every present category via
   *   largest-remainder with a >= 1-brick guarantee per present category and tie-break
   *   priority `error -> api -> gitSync -> tool -> local`.
   *
   * @param {ScaledActivityBar | null | undefined} entry
   * @param {ActivityBarTickConfig | null | undefined} options
   * @returns {Readonly<ActivityBarTickPlan>}
   */
  function planActivityBarTicks(entry, options) {
    const sliceMode = resolveActivityBarSliceMode(
      options ? { barSliceMode: options.sliceMode } : null,
    );
    if (!entry || entry.kind === "idle" || (entry.height <= 0 && nonNegative(entry.bytes) <= 0)) {
      return sliceMode === IDLE_TICK_PLAN.sliceMode
        ? IDLE_TICK_PLAN
        : Object.freeze({ ...IDLE_TICK_PLAN, sliceMode });
    }
    const brickPx =
      typeof options?.brickHeightPx === "number" &&
      Number.isFinite(options.brickHeightPx) &&
      options.brickHeightPx > 0
        ? options.brickHeightPx
        : METER_BRICK_HEIGHT_PX;
    const gapPx =
      typeof options?.gapPx === "number" && Number.isFinite(options.gapPx) && options.gapPx >= 0
        ? options.gapPx
        : METER_TICK_GAP_PX;
    const trackPx = nonNegative(options?.trackHeightPx);
    const explicitCap = Math.floor(nonNegative(options?.maxDiscreteTicks));
    const trackCap = trackPx > 0 ? Math.floor((trackPx + gapPx) / (brickPx + gapPx)) : explicitCap;
    const cap = Math.max(
      1,
      explicitCap > 0 && trackCap > 0
        ? Math.min(explicitCap, trackCap)
        : explicitCap > 0
          ? explicitCap
          : trackCap > 0
            ? trackCap
            : POPOVER_MAX_DISCRETE_TICKS,
    );

    const local = Math.round(nonNegative(entry.localCount));
    const tool = Math.round(nonNegative(entry.toolOk));
    const gitSync = Math.round(nonNegative(entry.gitSyncOk));
    const api = Math.round(nonNegative(entry.apiOk));
    const error = Math.round(nonNegative(entry.errorCount));
    const totalOps = local + tool + gitSync + api + error;

    // Byte-only bucket renders 1 fixed local brick rather than stretching across the track.
    if (totalOps === 0) {
      if (nonNegative(entry.bytes) <= 0) {
        return sliceMode === IDLE_TICK_PLAN.sliceMode
          ? IDLE_TICK_PLAN
          : Object.freeze({ ...IDLE_TICK_PLAN, sliceMode });
      }
      return Object.freeze({
        mode: /** @type {ActivityBarTickMode} */ ("discrete"),
        sliceMode,
        totalOps: 0,
        bricks: 1,
        overflow: false,
        heightPx: brickPx,
        local: 1,
        tool: 0,
        gitSync: 0,
        api: 0,
        error: 0,
      });
    }

    if (totalOps <= cap) {
      const heightPx = totalOps * brickPx + (totalOps - 1) * gapPx;
      return Object.freeze({
        mode: /** @type {ActivityBarTickMode} */ ("discrete"),
        sliceMode,
        totalOps,
        bricks: totalOps,
        overflow: false,
        heightPx,
        local,
        tool,
        gitSync,
        api,
        error,
      });
    }

    // Saturated burst (`totalOps > cap`): allocate all `cap` fixed bricks across every present
    // category via largest-remainder with a >= 1-brick guarantee and tie-break priority
    // `error -> api -> gitSync -> tool -> local`.
    /** @type {ReadonlyArray<"error" | "api" | "gitSync" | "tool" | "local">} */
    const priority = ["error", "api", "gitSync", "tool", "local"];
    /** @type {Record<"error" | "api" | "gitSync" | "tool" | "local", number>} */
    const counts = { error, api, gitSync, tool, local };
    const present = priority.filter((key) => counts[key] > 0);
    /** @type {Record<"error" | "api" | "gitSync" | "tool" | "local", number>} */
    const alloc = { error: 0, api: 0, gitSync: 0, tool: 0, local: 0 };

    if (present.length >= cap) {
      for (let i = 0; i < cap; i += 1) {
        alloc[present[i]] = 1;
      }
    } else {
      /** @type {Record<"error" | "api" | "gitSync" | "tool" | "local", number>} */
      const quotas = { error: 0, api: 0, gitSync: 0, tool: 0, local: 0 };
      let sum = 0;
      for (const key of present) {
        quotas[key] = (counts[key] / totalOps) * cap;
        alloc[key] = Math.max(1, Math.floor(quotas[key]));
        sum += alloc[key];
      }
      const EPS = 1e-9;
      while (sum < cap) {
        let bestKey = present[0];
        let bestRem = -Infinity;
        for (const key of present) {
          const rem = quotas[key] - alloc[key];
          if (rem > bestRem + EPS) {
            bestRem = rem;
            bestKey = key;
          }
        }
        alloc[bestKey] += 1;
        sum += 1;
      }
      while (sum > cap) {
        let worstKey = present[present.length - 1];
        let worstExcess = -Infinity;
        for (let i = present.length - 1; i >= 0; i -= 1) {
          const key = present[i];
          if (alloc[key] <= 1) {
            continue;
          }
          const excess = alloc[key] - quotas[key];
          if (excess > worstExcess + EPS) {
            worstExcess = excess;
            worstKey = key;
          }
        }
        alloc[worstKey] -= 1;
        sum -= 1;
      }
    }

    const heightPx = cap * brickPx + (cap - 1) * gapPx;
    return Object.freeze({
      mode: /** @type {ActivityBarTickMode} */ ("discrete"),
      sliceMode,
      totalOps,
      bricks: cap,
      overflow: true,
      heightPx,
      local: alloc.local,
      tool: alloc.tool,
      gitSync: alloc.gitSync,
      api: alloc.api,
      error: alloc.error,
    });
  }

  /**
   * Compute the popover activity meter's monotonic high-water-mark max stack size:
   * starts at `POPOVER_MAX_DISCRETE_TICKS`, stays steady whenever `peakOps` fits, and
   * steps up in whole `POPOVER_MAX_STACK_STEP` increments (capped at
   * `POPOVER_HARD_MAX_DISCRETE_TICKS`) when a larger burst arrives so stacks are never
   * silently truncated and the scale remains consistent going forward.
   *
   * @param {number} currentMaxTicks
   * @param {number} peakOps
   * @returns {number}
   */
  function computePopoverStackCapacity(currentMaxTicks, peakOps) {
    const base = Math.max(POPOVER_MAX_DISCRETE_TICKS, Math.floor(nonNegative(currentMaxTicks)));
    const peak = Math.ceil(nonNegative(peakOps));
    if (peak <= base) {
      return Math.min(POPOVER_HARD_MAX_DISCRETE_TICKS, base);
    }
    const stepped = Math.ceil(peak / POPOVER_MAX_STACK_STEP) * POPOVER_MAX_STACK_STEP;
    return Math.min(POPOVER_HARD_MAX_DISCRETE_TICKS, Math.max(base, stepped));
  }

  /**
   * Reconcile the live accumulating bar's chronological brick order (bottom -> top) with
   * the latest `ActivityBarTickPlan`: existing bricks remain at their arrival positions
   * without reshuffling, newly arrived bricks stack on top, and saturated bursts drop only
   * excess occurrences from the end so final per-category counts always match `plan` 1:1.
   *
   * @param {ReadonlyArray<ActivityBrickCategory> | null | undefined} previousOrder
   * @param {Readonly<ActivityBarTickPlan> | null | undefined} plan
   * @returns {ActivityBrickCategory[]}
   */
  function reconcileLiveBrickOrder(previousOrder, plan) {
    if (plan?.mode !== "discrete" || plan.bricks <= 0) {
      return [];
    }
    /** @type {Record<ActivityBrickCategory, number>} */
    const target = {
      local: Math.max(0, Math.floor(plan.local)),
      tool: Math.max(0, Math.floor(plan.tool)),
      git_sync: Math.max(0, Math.floor(plan.gitSync)),
      api: Math.max(0, Math.floor(plan.api)),
      error: Math.max(0, Math.floor(plan.error)),
    };
    /** @type {Record<ActivityBrickCategory, number>} */
    const kept = { local: 0, tool: 0, git_sync: 0, api: 0, error: 0 };
    /** @type {ActivityBrickCategory[]} */
    const next = [];
    if (Array.isArray(previousOrder)) {
      for (const raw of previousOrder) {
        const cat = /** @type {unknown} */ (raw);
        if (
          (cat === "local" ||
            cat === "tool" ||
            cat === "git_sync" ||
            cat === "api" ||
            cat === "error") &&
          kept[cat] < target[cat]
        ) {
          next.push(cat);
          kept[cat] += 1;
        }
      }
    }
    /** @type {ReadonlyArray<ActivityBrickCategory>} */
    const appendOrder = ["git_sync", "api", "tool", "error", "local"];
    for (const cat of appendOrder) {
      while (kept[cat] < target[cat]) {
        next.push(cat);
        kept[cat] += 1;
      }
    }
    return next;
  }

  /**
   * Resolve active meter timing intervals from server `/api/health` metadata, optional
   * `METABROWSER_SETTINGS.ACTIVITY_METER` overrides, and `ACTIVITY_METER_CONFIG` defaults.
   *
   * @param {ActivitySnapshot | null | undefined} activity
   * @param {Record<string, unknown> | null | undefined} [settingsOverride]
   * @returns {Readonly<ActivityIntervalSettings>}
   */
  function resolveActivityIntervals(activity, settingsOverride = null) {
    const raw = asRecord(settingsOverride);
    const pickPositive = (/** @type {unknown[]} */ values, /** @type {number} */ fallback) => {
      for (const value of values) {
        if (typeof value === "number" && Number.isFinite(value) && value > 0) {
          return Math.round(value);
        }
      }
      return fallback;
    };
    const bucketSeconds = pickPositive(
      [activity?.bucket_s, raw.bucket_s, raw.bucketSeconds],
      DEFAULT_BUCKET_S,
    );
    const totalWindowSeconds = Math.max(
      bucketSeconds,
      pickPositive([activity?.window_s, raw.window_s, raw.totalWindowSeconds], DEFAULT_WINDOW_S),
    );
    const rateWindowSeconds = Math.min(
      totalWindowSeconds,
      Math.max(
        bucketSeconds,
        pickPositive(
          [activity?.rate_window_s, raw.rate_window_s, raw.rateWindowSeconds],
          DEFAULT_RATE_WINDOW_S,
        ),
      ),
    );
    return Object.freeze({
      bucketSeconds,
      rateWindowSeconds,
      totalWindowSeconds,
    });
  }

  /**
   * Format a rolling window duration concisely (`120` -> `"2m"`, `60` -> `"60s"`).
   *
   * @param {number} seconds
   * @returns {string}
   */
  function formatWindowLabel(seconds) {
    if (seconds >= 120 && seconds % 60 === 0) {
      return `${Math.round(seconds / 60)}m`;
    }
    return `${Math.round(seconds)}s`;
  }

  /**
   * Compact fingerprint of recent live activity for driving in-place event-log refreshes.
   *
   * Changes whenever an in-flight span starts/ends, any count/byte lands in the latest two
   * buckets, or connectivity/event-log state changes; stays constant while idle so old bars
   * gliding off the left edge trigger zero extra `/api/event-log/view/*` requests.
   *
   * @param {HealthMonitorSnapshot} snap
   * @returns {string}
   */
  function liveActivityFingerprint(snap) {
    const buckets = Array.isArray(snap.buckets) ? snap.buckets : [];
    const last = buckets.length > 0 ? buckets[buckets.length - 1] : null;
    const prev = buckets.length > 1 ? buckets[buckets.length - 2] : null;
    const isActiveBucket = (/** @type {ReadonlyArray<number> | null | undefined} */ b) =>
      Array.isArray(b) && b.some((v) => nonNegative(v) > 0);
    const tail =
      isActiveBucket(last) || isActiveBucket(prev)
        ? `${snap.activityClock?.headSlot ?? "n"}:${Array.isArray(last) ? last.join(",") : ""}|${Array.isArray(prev) ? prev.join(",") : ""}`
        : "idle";
    const inflight = `${snap.inFlight.api},${snap.inFlight.gitSync},${snap.inFlight.tool},${snap.inFlight.local},${snap.inFlight.names.join(",")}`;
    const lastTransitionAt =
      snap.connectivity.recentTransitions.length > 0
        ? (snap.connectivity.recentTransitions[snap.connectivity.recentTransitions.length - 1]
            ?.at ?? "")
        : "";
    return `${snap.level}|${snap.manualOffline ? 1 : 0}|${snap.connectivity.recovery_epoch}|${snap.connectivity.recentTransitions.length}:${lastTransitionAt}|${snap.eventLog.state}|${inflight}|${tail}`;
  }

  /**
   * Format the rolling Tools count, appending per-tool breakdown when available
   * (e.g. `"3 tools (fdu: 3)"` or `"3 tools"`).
   *
   * @param {number} totalTool
   * @param {Readonly<Record<string, Readonly<{ ok: number, errors: number, bytesIn: number }>>> | null | undefined} tools
   * @returns {string}
   */
  function formatToolSummaryPart(totalTool, tools) {
    const base = `${totalTool} ${totalTool === 1 ? "tool" : "tools"}`;
    if (!tools || typeof tools !== "object") {
      return base;
    }
    const entries = Object.entries(tools)
      .filter(([, stats]) => nonNegative(stats?.ok) > 0)
      .sort(([idA, a], [idB, b]) => b.ok - a.ok || (idA < idB ? -1 : idA > idB ? 1 : 0))
      .map(([toolId, stats]) => `${toolId}: ${stats.ok}`);
    return entries.length > 0 ? `${base} (${entries.join(", ")})` : base;
  }

  /**
   * Summarize rolling activity buckets into:
   * - live sent (`↑`) / received (`↓`) transfer speed over `rateWindowSeconds` (default 10 s),
   * - muted rolling totals over `windowSeconds` (default 240 s / 4m), and
   * - a hover tooltip spelling out both live speeds and rolling totals.
   *
   * @param {ReadonlyArray<ReadonlyArray<number>> | null | undefined} buckets
   * @param {{
   *   offline?: boolean,
   *   bucketSeconds?: number,
   *   rateWindowSeconds?: number,
   *   windowSeconds?: number,
   *   formatSize?: (bytes: number) => string,
   *   categories?: ReadonlyArray<TrafficFilterCategory> | null,
   *   tools?: Record<string, ActivityToolStats> | null,
   * }} [options]
   * @returns {ActivitySummaryModel}
   */
  function formatActivitySummary(buckets, options = {}) {
    const offline = options.offline === true;
    const formatSize = options.formatSize ?? defaultFormatBytes;
    const categories = Array.isArray(options.categories) ? options.categories : null;
    const allowApi = categories === null || categories.includes("api");
    const allowGitSync = categories === null || categories.includes("git_sync");
    const allowTool = categories === null || categories.includes("tool");
    const allowLocal = categories === null || categories.includes("local");
    const intervals = resolveActivityIntervals({
      bucket_s: options.bucketSeconds,
      rate_window_s: options.rateWindowSeconds,
      window_s: options.windowSeconds,
    });
    const { bucketSeconds, rateWindowSeconds, totalWindowSeconds: windowSeconds } = intervals;
    const windowLabel = formatWindowLabel(windowSeconds);
    let totalApi = 0;
    let totalGitSync = 0;
    let totalTool = 0;
    let totalErr = 0;
    let totalLocal = 0;
    let rawLocal = 0;
    let totalBytesIn = 0;
    let totalBytesOut = 0;
    const list = Array.isArray(buckets) ? buckets : [];
    for (const bucket of list) {
      if (!Array.isArray(bucket)) {
        continue;
      }
      if (allowApi) {
        totalApi += nonNegative(bucket[0]);
      }
      if (allowGitSync) {
        totalGitSync += nonNegative(bucket[1]);
      }
      totalErr += nonNegative(bucket[2]);
      const localOps = nonNegative(bucket[3]);
      rawLocal += localOps;
      if (allowLocal) {
        totalLocal += localOps;
      }
      totalBytesIn += nonNegative(bucket[4]);
      totalBytesOut += nonNegative(bucket[5]);
      if (allowTool) {
        totalTool += nonNegative(Number(bucket[6] || 0));
      }
    }
    /** @type {Record<string, Readonly<{ ok: number, errors: number, bytesIn: number }>>} */
    const normalizedTools = {};
    if (allowTool && options.tools && typeof options.tools === "object") {
      for (const [toolId, rawStats] of Object.entries(options.tools)) {
        if (!toolId) {
          continue;
        }
        const stats = asRecord(rawStats);
        const ok = Math.round(nonNegative(stats.ok));
        const errors = Math.round(nonNegative(stats.errors));
        const bytesIn = nonNegative(stats.bytes_in);
        if (ok > 0 || errors > 0 || bytesIn > 0) {
          normalizedTools[toolId] = Object.freeze({ ok, errors, bytesIn });
        }
      }
    }
    const frozenTools = Object.freeze(normalizedTools);
    const rateBucketCount = Math.max(1, Math.round(rateWindowSeconds / bucketSeconds));
    const effectiveRateSeconds = rateBucketCount * bucketSeconds;
    const recentBuckets = list.slice(-rateBucketCount);
    let recentBytesIn = 0;
    let recentBytesOut = 0;
    for (const bucket of recentBuckets) {
      if (!Array.isArray(bucket)) {
        continue;
      }
      recentBytesIn += nonNegative(bucket[4]);
      recentBytesOut += nonNegative(bucket[5]);
    }
    const rateBytesInPerSec = recentBytesIn / effectiveRateSeconds;
    const rateBytesOutPerSec = recentBytesOut / effectiveRateSeconds;
    const totalBytes = totalBytesIn + totalBytesOut;
    const idle =
      totalLocal === 0 &&
      totalTool === 0 &&
      totalGitSync === 0 &&
      totalApi === 0 &&
      totalErr === 0 &&
      totalBytes === 0;
    const rateInLabel = `↓ ${formatSize(rateBytesInPerSec)}/s`;
    const rateOutLabel = `↑ ${formatSize(rateBytesOutPerSec)}/s`;
    const bytesInLabel = `↓ ${formatSize(totalBytesIn)}`;
    const bytesOutLabel = `↑ ${formatSize(totalBytesOut)}`;
    const totalsLabel = `${windowLabel} ${bytesOutLabel} ${bytesInLabel}`;
    const bandwidthTip =
      `Live speed (${effectiveRateSeconds}s): ${rateOutLabel} sent · ${rateInLabel} received` +
      ` — ${windowLabel} total: ${formatSize(totalBytesOut)} sent · ${formatSize(totalBytesIn)} received`;
    /** @type {string[]} */
    const parts = [];
    if (totalApi > 0) {
      parts.push(`${totalApi} API`);
    }
    if (totalGitSync > 0) {
      parts.push(`${totalGitSync} git sync`);
    }
    if (totalTool > 0) {
      parts.push(formatToolSummaryPart(totalTool, frozenTools));
    }
    if (totalLocal > 0) {
      parts.push(`${totalLocal} local`);
    }
    if (totalErr > 0) {
      parts.push(`${totalErr} ${totalErr === 1 ? "error" : "errors"}`);
    }
    const hiddenLocal =
      offline && !allowLocal && parts.length === 0 && (rawLocal > 0 || totalBytes > 0);
    const body = hiddenLocal
      ? `${windowLabel}: Local hidden`
      : idle || parts.length === 0
        ? `${windowLabel}: Idle`
        : `${windowLabel}: ${parts.join(" · ")}`;
    const text = offline ? `Local only · ${body}` : body;
    return Object.freeze({
      totalLocal,
      totalTool,
      totalGitSync,
      totalApi,
      totalErr,
      tools: frozenTools,
      totalBytesIn,
      totalBytesOut,
      totalBytes,
      rateBytesInPerSec,
      rateBytesOutPerSec,
      bucketSeconds,
      rateWindowSeconds: effectiveRateSeconds,
      windowSeconds,
      windowLabel,
      idle,
      hiddenLocal,
      offline,
      text,
      rateInLabel,
      rateOutLabel,
      totalsLabel,
      bytesInLabel,
      bytesOutLabel,
      bandwidthTip,
    });
  }

  /**
   * Build concise hover tooltip copy for one wide popover bar, separating sent (`↑`)
   * and received (`↓`) bytes inside that bucket.
   *
   * @param {ScaledActivityBar} entry
   * @param {{
   *   isLive?: boolean,
   *   ageSeconds?: number,
   *   bucketSeconds?: number,
   *   formatSize?: (bytes: number) => string,
   * }} [options]
   * @returns {string}
   */
  function formatActivityBarTooltip(entry, options = {}) {
    const formatSize = options.formatSize ?? defaultFormatBytes;
    const bucketSeconds =
      typeof options.bucketSeconds === "number" &&
      Number.isFinite(options.bucketSeconds) &&
      options.bucketSeconds > 0
        ? Math.round(options.bucketSeconds)
        : DEFAULT_BUCKET_S;
    const prefix = options.isLive
      ? `Now (live ${bucketSeconds}s)`
      : `${Math.max(1, options.ageSeconds ?? bucketSeconds)}s ago`;
    if (entry.kind === "idle") {
      return `${prefix}: Idle`;
    }
    /** @type {string[]} */
    const parts = [];
    if (entry.apiOk > 0) {
      parts.push(`${entry.apiOk} API`);
    }
    if (entry.gitSyncOk > 0) {
      parts.push(`${entry.gitSyncOk} git sync`);
    }
    if (nonNegative(entry.toolOk) > 0) {
      parts.push(`${entry.toolOk} ${entry.toolOk === 1 ? "tool" : "tools"}`);
    }
    if (entry.localCount > 0) {
      parts.push(`${entry.localCount} local`);
    }
    if (entry.errorCount > 0) {
      parts.push(`${entry.errorCount} ${entry.errorCount === 1 ? "error" : "errors"}`);
    }
    if (entry.bytesOut > 0) {
      parts.push(`↑ ${formatSize(entry.bytesOut)}`);
    }
    if (entry.bytesIn > 0) {
      parts.push(`↓ ${formatSize(entry.bytesIn)}`);
    }
    return `${prefix}: ${parts.join(" · ")}`;
  }

  /**
   * Pure, injectable conveyor controller that phase-locks to `X-Activity-Slot` /
   * `X-Activity-Slot-Offset-Ms` headers, keeps a bounded `Map<slot, ScaledActivityBar>`,
   * drives constant-velocity leftward `phase` (0 -> 1 across `bucket_s`), and pauses
   * `requestAnimationFrame` automatically (0% idle CPU) when all visible bars are idle,
   * the document is hidden, or `prefers-reduced-motion: reduce` is active.
   *
   * @param {ActivityConveyorDeps} [deps]
   */
  function createActivityConveyor(deps = {}) {
    const nowFn = deps.now ?? defaultNowMs;
    const rafImpl =
      deps.requestAnimationFrame ??
      (typeof globalThis.requestAnimationFrame === "function"
        ? globalThis.requestAnimationFrame.bind(globalThis)
        : null);
    const cafImpl =
      deps.cancelAnimationFrame ??
      (typeof globalThis.cancelAnimationFrame === "function"
        ? globalThis.cancelAnimationFrame.bind(globalThis)
        : null);
    const prefersReducedMotion =
      deps.prefersReducedMotion ??
      (() => {
        try {
          return (
            typeof window !== "undefined" &&
            typeof window.matchMedia === "function" &&
            window.matchMedia("(prefers-reduced-motion: reduce)").matches === true
          );
        } catch {
          return false;
        }
      });
    const isHiddenFn =
      deps.isHidden ?? (() => (typeof document !== "undefined" ? document.hidden === true : false));
    const maxSlots =
      typeof deps.maxSlots === "number" && Number.isFinite(deps.maxSlots) && deps.maxSlots >= 24
        ? Math.floor(deps.maxSlots)
        : CONVEYOR_MAX_SLOTS;
    const onFrame = deps.onFrame ?? null;

    /** @type {Map<number, ScaledActivityBar>} */
    const slotMap = new Map();
    let bucketMs =
      typeof deps.bucketMs === "number" && Number.isFinite(deps.bucketMs) && deps.bucketMs > 0
        ? deps.bucketMs
        : DEFAULT_BUCKET_MS;
    /** @type {number | null} */
    let anchorSlot = null;
    let anchorOffsetMs = 0;
    let anchorTimeMs = 0;
    /** @type {number | null} */
    let lastPosMs = null;
    let inFlightActive = false;
    let refreshingActive = false;
    let activeWindowCount =
      typeof deps.initialWindowCount === "number" && deps.initialWindowCount > 0
        ? Math.floor(deps.initialWindowCount)
        : HEADER_BAR_COUNT;
    let includeLive = deps.includeLive !== false;
    /** @type {ReadonlyArray<TrafficFilterCategory> | null} */
    let activeCategories = Array.isArray(deps.activeCategories) ? [...deps.activeCategories] : null;
    let hidden = isHiddenFn();
    let dataVersion = 0;
    /** @type {number | null} */
    let rafId = null;
    let disposed = false;

    /** @param {number} atMs */
    function estimatedPosMs(atMs) {
      if (anchorSlot === null) {
        return 0;
      }
      return anchorSlot * bucketMs + anchorOffsetMs + Math.max(0, atMs - anchorTimeMs);
    }

    /** @param {number} latestSlot */
    function pruneSlots(latestSlot) {
      if (slotMap.size <= maxSlots) {
        return;
      }
      const cutoff = latestSlot - maxSlots + 1;
      for (const slot of slotMap.keys()) {
        if (slot < cutoff) {
          slotMap.delete(slot);
        }
      }
    }

    /**
     * @param {number} currentSlot
     * @param {number} barCount
     * @param {boolean} withLive
     * @returns {boolean}
     */
    function hasActiveInWindow(currentSlot, barCount, withLive) {
      const count = Math.max(1, Math.floor(barCount));
      const startSlot = currentSlot - count;
      const endSlot = withLive ? currentSlot : currentSlot - 1;
      for (let slot = startSlot; slot <= endSlot; slot += 1) {
        const entry = slotMap.get(slot);
        if (entry && filterActivityBar(entry, activeCategories).kind !== "idle") {
          return true;
        }
      }
      return false;
    }

    /**
     * @param {number} [atMs]
     * @returns {ActivityConveyorFrame}
     */
    function sample(atMs = nowFn()) {
      const reducedMotion = prefersReducedMotion();
      let currentSlot = 0;
      let rawPhase = 0;
      if (anchorSlot !== null) {
        const rawPos = estimatedPosMs(atMs);
        const pos = lastPosMs === null ? rawPos : Math.max(lastPosMs, rawPos);
        lastPosMs = pos;
        currentSlot = Math.floor(pos / bucketMs);
        rawPhase = Math.max(0, Math.min(0.999999, (pos - currentSlot * bucketMs) / bucketMs));
      }
      const active =
        (includeLive && (inFlightActive || refreshingActive)) ||
        hasActiveInWindow(currentSlot, activeWindowCount, includeLive);
      const phase = !active || reducedMotion ? 0 : rawPhase;
      const liveEntry = slotMap.get(currentSlot) ?? IDLE_BAR;

      /** @param {number} barCount @returns {ActivityConveyorWindow} */
      const readWindow = (barCount) => {
        const total = Math.max(2, Math.floor(barCount));
        const historyCount = total - 1;
        /** @type {ScaledActivityBar[]} */
        const history = [];
        let windowActive = false;
        for (let index = 0; index < historyCount; index += 1) {
          const slot = currentSlot - historyCount + index;
          const entry = slotMap.get(slot) ?? IDLE_BAR;
          if (entry.kind !== "idle") {
            windowActive = true;
          }
          history.push(entry);
        }
        if (liveEntry.kind !== "idle") {
          windowActive = true;
        }
        return Object.freeze({
          history: Object.freeze(history),
          live: liveEntry,
          historyCount,
          hasActive: windowActive,
        });
      };

      /**
       * Return exactly `visibleCount` completed history bars (`[currentSlot - visibleCount .. currentSlot - 1]`).
       * No partial/sliced `currentSlot` bar ever enters the clipped tape: as completed bars
       * glide left, an open 1-bar gap forms on the right; at rollover, the just-finished bar
       * either glides across from the popover's live slot or fades in whole in the header.
       *
       * @param {number} visibleCount
       * @returns {ReadonlyArray<ScaledActivityBar>}
       */
      const readHistory = (visibleCount) => {
        const visible = Math.max(1, Math.floor(visibleCount));
        /** @type {ScaledActivityBar[]} */
        const bars = [];
        for (let index = 0; index < visible; index += 1) {
          const slot = currentSlot - visible + index;
          bars.push(slotMap.get(slot) ?? IDLE_BAR);
        }
        return Object.freeze(bars);
      };

      return Object.freeze({
        currentSlot,
        phase,
        rawPhase,
        bucketMs,
        active,
        reducedMotion,
        dataVersion,
        live: liveEntry,
        window: readWindow,
        history: readHistory,
      });
    }

    function cancelLoop() {
      if (rafId !== null) {
        cafImpl?.(rafId);
        rafId = null;
      }
    }

    /** @param {ActivityConveyorFrame} frame */
    function shouldAnimate(frame) {
      return !disposed && !hidden && !isHiddenFn() && !frame.reducedMotion && frame.active;
    }

    function scheduleTick() {
      if (rafId !== null || disposed || !rafImpl) {
        return;
      }
      rafId = rafImpl(() => {
        rafId = null;
        if (disposed) {
          return;
        }
        const frame = sample(nowFn());
        onFrame?.(frame);
        if (shouldAnimate(frame)) {
          scheduleTick();
        }
      });
    }

    /** @param {number} [atMs] */
    function syncLoop(atMs = nowFn()) {
      if (disposed) {
        cancelLoop();
        return;
      }
      const frame = sample(atMs);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    /** @param {ActivityConveyorIngest} input */
    function ingest(input) {
      if (disposed) {
        return sample();
      }
      const atMs =
        typeof input.receivedAtMs === "number" && Number.isFinite(input.receivedAtMs)
          ? input.receivedAtMs
          : nowFn();
      let dataChanged = false;
      if (
        typeof input.bucketS === "number" &&
        Number.isFinite(input.bucketS) &&
        input.bucketS > 0
      ) {
        const nextBucketMs = input.bucketS * 1000;
        if (nextBucketMs !== bucketMs) {
          bucketMs = nextBucketMs;
          dataChanged = true;
        }
      }
      const rawInFlight = input.inFlight;
      inFlightActive =
        nonNegative(rawInFlight?.api) +
          nonNegative(rawInFlight?.gitSync ?? rawInFlight?.git_sync) +
          nonNegative(rawInFlight?.tool) +
          nonNegative(rawInFlight?.local) >
        0;
      refreshingActive = input.refreshing === true;

      const hasServerSlot = typeof input.headSlot === "number" && Number.isInteger(input.headSlot);
      let headSlot = 0;

      if (hasServerSlot) {
        headSlot = /** @type {number} */ (input.headSlot);
        const offset = Math.max(
          0,
          Math.min(
            bucketMs - 1,
            typeof input.slotOffsetMs === "number" && Number.isFinite(input.slotOffsetMs)
              ? Math.floor(input.slotOffsetMs)
              : 0,
          ),
        );
        const targetPosMs = headSlot * bucketMs + offset;
        if (anchorSlot === null) {
          anchorSlot = headSlot;
          anchorOffsetMs = offset;
          anchorTimeMs = atMs;
          lastPosMs = targetPosMs;
        } else {
          const currentEst = estimatedPosMs(atMs);
          const driftMs = targetPosMs - currentEst;
          if (Math.abs(driftMs) >= bucketMs * 0.5) {
            anchorSlot = headSlot;
            anchorOffsetMs = offset;
            anchorTimeMs = atMs;
            lastPosMs = targetPosMs;
          } else {
            // Smoothly converge small network latency jitter without reversing phase.
            const adjustedPos = currentEst + driftMs * 0.35;
            const adjustedSlot = Math.floor(adjustedPos / bucketMs);
            anchorSlot = adjustedSlot;
            anchorOffsetMs = adjustedPos - adjustedSlot * bucketMs;
            anchorTimeMs = atMs;
          }
        }
      } else if (anchorSlot !== null) {
        headSlot = Math.floor(estimatedPosMs(atMs) / bucketMs);
      } else {
        headSlot = Math.floor(atMs / bucketMs);
        anchorSlot = headSlot;
        anchorOffsetMs = Math.max(0, atMs - headSlot * bucketMs);
        anchorTimeMs = atMs;
        lastPosMs = atMs;
      }

      const rawBuckets = Array.isArray(input.buckets) ? input.buckets : [];
      if (rawBuckets.length > 0) {
        const scaled = scaleActivityBars(rawBuckets, rawBuckets.length);
        for (let index = 0; index < scaled.length; index += 1) {
          const slot = headSlot - (scaled.length - 1 - index);
          const nextBar = scaled[index];
          if (!scaledBarsEqual(slotMap.get(slot), nextBar)) {
            slotMap.set(slot, nextBar);
            dataChanged = true;
          }
        }
        pruneSlots(headSlot);
      }

      if (dataChanged) {
        dataVersion += 1;
      }
      const frame = sample(atMs);
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
      return frame;
    }

    /** @param {number} count */
    function setWindowCount(count) {
      if (disposed || !Number.isFinite(count) || count < 2) {
        return;
      }
      const next = Math.floor(count);
      if (next === activeWindowCount) {
        return;
      }
      activeWindowCount = next;
      const frame = sample(nowFn());
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    /** @param {boolean} nextIncludeLive */
    function setIncludeLive(nextIncludeLive) {
      if (disposed) {
        return;
      }
      const next = Boolean(nextIncludeLive);
      if (next === includeLive) {
        return;
      }
      includeLive = next;
      const frame = sample(nowFn());
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    /** @param {ReadonlyArray<TrafficFilterCategory> | null} nextCategories */
    function setActiveCategories(nextCategories) {
      if (disposed) {
        return;
      }
      const next = Array.isArray(nextCategories) ? [...nextCategories] : null;
      const same =
        next === activeCategories ||
        (Array.isArray(next) &&
          Array.isArray(activeCategories) &&
          next.length === activeCategories.length &&
          next.every((value, idx) => value === activeCategories?.[idx]));
      if (same) {
        return;
      }
      activeCategories = next;
      const frame = sample(nowFn());
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    /** @param {boolean} nextHidden */
    function setHidden(nextHidden) {
      if (disposed) {
        return;
      }
      hidden = Boolean(nextHidden);
      if (hidden) {
        cancelLoop();
        return;
      }
      const frame = sample(nowFn());
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      }
    }

    /** @param {number} [atMs] */
    function step(atMs = nowFn()) {
      if (disposed) {
        return sample(atMs);
      }
      const frame = sample(atMs);
      onFrame?.(frame);
      if (shouldAnimate(frame)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
      return frame;
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      cancelLoop();
      slotMap.clear();
    }

    return Object.freeze({
      ingest,
      sample,
      step,
      setWindowCount,
      setIncludeLive,
      setActiveCategories,
      setHidden,
      syncLoop,
      isRunning: () => rafId !== null,
      slotCount: () => slotMap.size,
      dispose,
    });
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
      (typeof globalThis.fetch === "function"
        ? (/** @type {RequestInfo | URL} */ input, /** @type {RequestInit | undefined} */ init) =>
            globalThis.fetch(input, init)
        : null);
    const setTimer = deps.setTimeout ?? globalThis.setTimeout.bind(globalThis);
    const clearTimer = deps.clearTimeout ?? globalThis.clearTimeout.bind(globalThis);
    const isHidden =
      deps.isHidden ?? (() => (typeof document !== "undefined" ? document.hidden === true : false));
    const isNavigatorOnline =
      deps.isNavigatorOnline ??
      (() => (typeof navigator !== "undefined" ? navigator.onLine !== false : true));
    const nowFn = deps.now ?? defaultNowMs;
    const idlePollMs = deps.idlePollMs ?? IDLE_POLL_MS;
    const glidePollMs = deps.glidePollMs ?? GLIDE_POLL_MS;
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
    /** @type {Readonly<ActivityClock> | null} */
    let activityClock = null;
    /** @type {string | null} */
    let lastEtag = null;
    let popoverOpen = false;
    let refreshing = false;
    let started = false;
    let disposed = false;
    let pollInFlight = false;
    let pendingPoll = false;
    let stopEpoch = 0;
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
        activityClock,
        refreshing,
        popoverOpen,
      });
    }

    /** @type {HealthMonitorSnapshot} */
    let current = computeSnapshot();
    let broadcastManualOffline = false;

    function syncManualOfflineSignal(/** @type {boolean} */ nextManualOffline) {
      if (nextManualOffline === broadcastManualOffline) {
        return;
      }
      broadcastManualOffline = nextManualOffline;
      if (typeof window === "undefined") {
        return;
      }
      hostBag().__mbManualOffline = nextManualOffline;
      if (typeof window.dispatchEvent === "function") {
        const detail = {
          manualOffline: nextManualOffline,
          online: isNavigatorOnline() && !nextManualOffline,
        };
        const evt =
          typeof CustomEvent === "function"
            ? new CustomEvent("metabrowser:connectivity", { detail })
            : { type: "metabrowser:connectivity", detail };
        try {
          window.dispatchEvent(/** @type {Event} */ (evt));
        } catch {
          // Minimal test realms may expose a stub dispatchEvent that rejects non-native events.
        }
      }
    }

    function emit() {
      current = computeSnapshot();
      syncManualOfflineSignal(current.manualOffline);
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
      const inFlight = serverHealth?.activity?.in_flight;
      const activeInFlight =
        nonNegative(inFlight?.api) +
          nonNegative(inFlight?.git_sync) +
          nonNegative(inFlight?.tool) +
          nonNegative(inFlight?.local) >
        0;
      if (popoverOpen || activeInFlight || refreshing) {
        return livePollMs;
      }
      if (hasRecentBucketActivity(serverHealth?.activity?.buckets, HEADER_BAR_COUNT)) {
        return glidePollMs;
      }
      return normalizeMode(serverHealth?.mode) === "folder" ? folderPollMs : idlePollMs;
    }

    /** @param {Response} response @returns {Readonly<ActivityClock> | null} */
    function readActivityClock(response) {
      const headSlot = parseHeaderInt(response.headers?.get?.("x-activity-slot"));
      if (headSlot === null) {
        return null;
      }
      const slotOffsetMs = parseHeaderInt(response.headers?.get?.("x-activity-slot-offset-ms"));
      return Object.freeze({
        headSlot,
        slotOffsetMs,
        receivedAtMs: nowFn(),
      });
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
      const epoch = stopEpoch;
      cancelTimer();
      try {
        /** @type {Record<string, string>} */
        const headers = { accept: "application/json" };
        if (lastEtag) {
          headers["if-none-match"] = lastEtag;
        }
        const response = await fetchImpl(HEALTH_ROUTE, { headers });
        if (disposed || epoch !== stopEpoch) {
          return current;
        }
        const clock = readActivityClock(response);
        if (response.status === 304) {
          const etag = response.headers?.get?.("etag");
          if (etag) {
            lastEtag = etag;
          }
          const wasUnreachable = !localServerReachable;
          localServerReachable = true;
          const prevHeadSlot = activityClock?.headSlot ?? null;
          if (clock) {
            activityClock = clock;
          }
          const slotChanged = clock !== null && clock.headSlot !== prevHeadSlot;
          if (
            wasUnreachable ||
            (slotChanged &&
              hasRecentBucketActivity(serverHealth?.activity?.buckets, POPOVER_BAR_COUNT))
          ) {
            emit();
          } else if (clock) {
            current = computeSnapshot();
          }
        } else if (response.ok) {
          const etag = response.headers?.get?.("etag");
          if (etag) {
            lastEtag = etag;
          }
          const payload = /** @type {ServerHealthSnapshot} */ (await response.json());
          if (!disposed && epoch === stopEpoch) {
            serverHealth = payload;
            activityClock = clock;
            localServerReachable = true;
            emit();
          }
        } else if (response.status >= 500) {
          localServerReachable = false;
          emit();
        }
      } catch (error) {
        if (!disposed && epoch === stopEpoch) {
          console.error("Health status poll failed", error);
          localServerReachable = false;
          emit();
        }
      } finally {
        pollInFlight = false;
        if (!disposed && epoch === stopEpoch) {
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
      if (disposed || !started || nextState === sseState) {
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

    /** @param {ServerHealthSnapshot | HealthUpdateDelta} payload */
    function applySseHealthUpdate(payload) {
      if (disposed || !started || !payload || typeof payload !== "object") {
        return;
      }
      const maybeDelta = /** @type {HealthUpdateDelta & ServerHealthSnapshot} */ (payload);
      const isDelta = maybeDelta.type === "health.update" || maybeDelta.mode === undefined;
      if (isDelta) {
        serverHealth = mergeSseHealthDelta(serverHealth, maybeDelta);
        lastEtag = null;
        localServerReachable = true;
        emit();
        if (started && !isHidden()) {
          void pollNow();
        } else {
          scheduleNextPoll();
        }
        return;
      }
      serverHealth = /** @type {ServerHealthSnapshot} */ (payload);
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
        if (disposed || !started) {
          return;
        }
        emit();
        if (!isHidden()) {
          void pollNow();
        }
      };
      const onOffline = () => {
        if (disposed || !started) {
          return;
        }
        emit();
        if (!isHidden()) {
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
          const detail = /** @type {CustomEvent<ServerHealthSnapshot | HealthUpdateDelta>} */ (
            event
          ).detail;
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

    function unbindSources() {
      for (const teardown of teardowns.splice(0, teardowns.length)) {
        teardown();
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
      stopEpoch += 1;
      pendingPoll = false;
      cancelTimer();
      unbindSources();
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      started = false;
      stopEpoch += 1;
      pendingPoll = false;
      cancelTimer();
      unbindSources();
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
        if (current.manualOffline || (current.mode === "folder" && current.level === "online")) {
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
   * @param {{ latencyClass?: ((ms: number | null | undefined) => string) | null }} [options]
   */
  function renderGithubSummary(doc, host, payload, options = {}) {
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

    const viewWin = doc.defaultView ?? (typeof window !== "undefined" ? window : null);
    const latencyClass =
      typeof options.latencyClass === "function"
        ? options.latencyClass
        : typeof viewWin?.metabrowser?.latencyClass === "function"
          ? viewWin.metabrowser.latencyClass
          : null;
    const strip = makeEl(doc, "div", "network-status-gh-strip");
    /**
     * @param {string} label
     * @param {string} value
     * @param {{ tip?: string, valueClass?: string }} [opts]
     */
    const addStat = (label, value, opts = {}) => {
      const valClass = opts.valueClass
        ? `network-status-gh-value ${opts.valueClass}`
        : "network-status-gh-value";
      const stat = makeEl(doc, "div", "network-status-gh-stat", [
        makeEl(doc, "span", "network-status-gh-label", [label]),
        makeEl(doc, "span", valClass, [value]),
      ]);
      if (opts.tip) {
        stat.dataset.tipText = opts.tip;
      }
      strip.append(stat);
    };
    addStat("Requests", String(totalCount));
    addStat("REST calls", String(coreCost));
    addStat("GraphQL points", String(graphqlPoints));
    addStat("Unchanged (304)", formatPercent(share304));
    addStat("Median", formatMs(p50), { valueClass: latencyClass?.(p50) || undefined });
    addStat("95th", formatMs(p95), { valueClass: latencyClass?.(p95) || undefined });
    addStat("Peak", String(peakInFlight), { tip: "Peak concurrent requests" });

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
      const laneP50 = typeof rowLatency.p50_ms === "number" ? rowLatency.p50_ms : null;
      const laneLatencyClass = latencyClass?.(laneP50) || "";
      const priorityCell = makeEl(doc, "td", "network-status-gh-cell", [label]);
      priorityCell.dataset.tipText = label;
      const tr = makeEl(doc, "tr", "", [
        priorityCell,
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [String(count)]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [
          String(nonNegative(row.core)),
        ]),
        makeEl(doc, "td", "network-status-gh-cell network-status-gh-num", [
          formatPercent(typeof row.share_304 === "number" ? row.share_304 : null),
        ]),
        makeEl(
          doc,
          "td",
          laneLatencyClass
            ? `network-status-gh-cell network-status-gh-num ${laneLatencyClass}`
            : "network-status-gh-cell network-status-gh-num",
          [formatMs(laneP50)],
        ),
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
   * Build one stacked `.nav-network-bar` with Git Sync (bottom) -> API -> Tools -> Errors ->
   * Local (top), anchoring heavier/darker remote, tool, and error slices at the bottom and
   * lighter gray Local on top.
   *
   * @param {Document} doc
   * @param {string} [extraClass]
   */
  function makeStackedBar(doc, extraClass = "") {
    const segGitSync = makeEl(doc, "span", "nav-network-seg nav-network-seg-git-sync");
    const segApi = makeEl(doc, "span", "nav-network-seg nav-network-seg-api");
    const segTool = makeEl(doc, "span", "nav-network-seg nav-network-seg-tool");
    const segError = makeEl(doc, "span", "nav-network-seg nav-network-seg-error");
    const segLocal = makeEl(doc, "span", "nav-network-seg nav-network-seg-local");
    const bar = makeEl(
      doc,
      "span",
      extraClass ? `nav-network-bar ${extraClass}` : "nav-network-bar",
      [segGitSync, segApi, segTool, segError, segLocal],
    );
    bar.dataset.kind = "idle";
    bar.dataset.ticks = "idle";
    bar.dataset.overflow = "false";
    bar.style.setProperty("--nav-network-bar-level", "0");
    bar.style.setProperty("--nav-network-bar-height", "0px");
    return { bar, segLocal, segTool, segGitSync, segApi, segError };
  }

  /**
   * Sync exact child `.nav-network-tick` count inside one category segment without
   * replacing unchanged DOM nodes.
   *
   * @param {Document} doc
   * @param {HTMLElement} seg
   * @param {number} tickCount
   */
  function syncSegmentTicks(doc, seg, tickCount) {
    const target = Math.max(0, Math.floor(tickCount));
    let current = seg.childNodes.length;
    if (current === target) {
      return;
    }
    while (current > target) {
      seg.lastChild?.remove();
      current -= 1;
    }
    while (current < target) {
      seg.append(makeEl(doc, "span", "nav-network-tick"));
      current += 1;
    }
  }

  /**
   * Build the popover's live accumulating `.nav-network-bar-live`, which stacks direct
   * `.nav-network-tick` bricks in chronological arrival order during the active slot and
   * resets on rollover when the completed bar canonicalizes into history.
   *
   * @param {Document} doc
   * @returns {HTMLElement}
   */
  function makeLiveChronologicalBar(doc) {
    const bar = makeEl(doc, "span", "nav-network-bar nav-network-bar-live");
    bar.dataset.kind = "idle";
    bar.dataset.ticks = "idle";
    bar.dataset.overflow = "false";
    bar.dataset.order = "chronological";
    bar.style.setProperty("--nav-network-bar-level", "0");
    bar.style.setProperty("--nav-network-bar-height", "0px");
    return bar;
  }

  /**
   * @param {ActivityBrickCategory} category
   * @returns {string}
   */
  function liveTickClassName(category) {
    switch (category) {
      case "git_sync":
        return "nav-network-tick nav-network-tick-git-sync";
      case "api":
        return "nav-network-tick nav-network-tick-api";
      case "tool":
        return "nav-network-tick nav-network-tick-tool";
      case "error":
        return "nav-network-tick nav-network-tick-error";
      default:
        return "nav-network-tick nav-network-tick-local";
    }
  }

  /**
   * Paint the live accumulating bar in chronological arrival order (bottom -> top),
   * reusing existing `.nav-network-tick` DOM nodes in place so earlier bricks stay steady
   * as new operations stack on top.
   *
   * @param {Document} doc
   * @param {HTMLElement} bar
   * @param {ScaledActivityBar} entry
   * @param {string | null} tipText
   * @param {Readonly<ActivityBarTickConfig>} tickConfig
   * @param {ReadonlyArray<ActivityBrickCategory>} previousOrder
   * @param {Readonly<ActivityBarTickPlan> | null} [precomputedPlan]
   * @returns {{ plan: Readonly<ActivityBarTickPlan>, order: ActivityBrickCategory[] }}
   */
  function paintLiveChronologicalBar(
    doc,
    bar,
    entry,
    tipText,
    tickConfig,
    previousOrder,
    precomputedPlan = null,
  ) {
    const plan = precomputedPlan ?? planActivityBarTicks(entry, tickConfig);
    const order = reconcileLiveBrickOrder(previousOrder, plan);
    bar.dataset.kind = entry.kind;
    bar.dataset.ticks = plan.mode;
    bar.dataset.overflow = plan.overflow ? "true" : "false";
    bar.dataset.sliceMode = plan.sliceMode;
    bar.style.setProperty("--nav-network-bar-level", String(entry.height));
    bar.style.setProperty("--nav-network-bar-height", `${plan.heightPx}px`);

    while (bar.childNodes.length > order.length) {
      bar.lastChild?.remove();
    }
    for (let index = 0; index < order.length; index += 1) {
      const cat = order[index];
      const expectedClass = liveTickClassName(cat);
      let tick = /** @type {HTMLElement | undefined} */ (bar.childNodes[index]);
      if (!tick) {
        tick = makeEl(doc, "span", expectedClass);
        tick.dataset.cat = cat;
        bar.append(tick);
      } else {
        if (tick.className !== expectedClass) {
          tick.className = expectedClass;
        }
        if (tick.dataset.cat !== cat) {
          tick.dataset.cat = cat;
        }
      }
    }

    if (tipText !== null) {
      bar.dataset.tipText = tipText;
    }
    return { plan, order };
  }

  /**
   * @typedef {{
   *   bar: HTMLElement,
   *   segLocal: HTMLElement,
   *   segTool: HTMLElement,
   *   segGitSync: HTMLElement,
   *   segApi: HTMLElement,
   *   segError: HTMLElement,
   * }} StackedBarView
   * @typedef {{
   *   doc: Document,
   *   container: HTMLElement,
   *   viewport: HTMLElement,
   *   tape: HTMLElement,
   *   historyBars: StackedBarView[],
   *   liveSlot: HTMLElement | null,
   *   liveBar: HTMLElement | null,
   *   liveBrickOrder: ActivityBrickCategory[],
   *   handoffBar: StackedBarView | null,
   *   handoffAnim: Animation | null,
   *   enterAnim: Animation | null,
   *   visibleHistoryCount: number,
   *   showLiveSlot: boolean,
   *   gapPx: number,
   *   minLiveGapPx: number,
   *   barWidthPx: number,
   *   lastContainerWidth: number,
   *   fallbackPitchPx: number,
   *   withTips: boolean,
   *   adaptiveMaxTicks: boolean,
   *   categories: ReadonlyArray<TrafficFilterCategory> | null,
   *   tickConfig: Readonly<ActivityBarTickConfig>,
   *   lastTransform: string,
   *   lastPaintedSlot: number | null,
   *   lastDataVersion: number,
   * }} MeterConveyorView
   */

  /**
   * Upgrade or construct a conveyor meter inside *container*:
   * - Compact header thumbnail (`showLiveSlot: false`): exactly `visibleHistoryCount` (12)
   *   completed bars with NO live slot, NO divider, and whole-bar fade-in on slot rollover.
   * - Wide popover chart (`showLiveSlot: true`): exactly `visibleHistoryCount` (23) gliding
   *   completed bars + clean separation + 1 unboxed regular live bar (all sharing one exact
   *   integer `--meter-bar-width`) + a GPU handoff bar that glides whole into the newly
   *   opened history slot at rollover.
   *
   * @param {Document} doc
   * @param {HTMLElement} container
   * @param {number} visibleHistoryCount
   * @param {{
   *   gapPx: number,
   *   brickHeightPx?: number,
   *   tickGapPx?: number,
   *   minLiveGapPx?: number,
   *   fallbackPitchPx: number,
   *   withTips: boolean,
   *   showLiveSlot: boolean,
   *   adaptiveMaxTicks?: boolean,
   *   categories?: ReadonlyArray<TrafficFilterCategory> | null,
   *   maxDiscreteTicks: number,
   *   trackHeightPx: number,
   *   sliceMode?: ActivityBarSliceMode,
   * }} config
   * @returns {MeterConveyorView}
   */
  function buildMeterConveyorView(doc, container, visibleHistoryCount, config) {
    const visible = Math.max(1, Math.floor(visibleHistoryCount));
    const viewport = makeEl(doc, "span", "nav-network-tape-viewport");
    const tape = makeEl(doc, "span", "nav-network-tape");
    /** @type {StackedBarView[]} */
    const historyBars = [];
    for (let index = 0; index < visible; index += 1) {
      const view = makeStackedBar(doc);
      tape.append(view.bar);
      historyBars.push(view);
    }
    viewport.append(tape);

    /** @type {HTMLElement | null} */
    let liveSlot = null;
    /** @type {HTMLElement | null} */
    let liveBar = null;
    /** @type {StackedBarView | null} */
    let handoffBar = null;
    container.dataset.conveyor = "true";
    if (config.showLiveSlot) {
      liveBar = makeLiveChronologicalBar(doc);
      liveSlot = makeEl(doc, "span", "nav-network-bar-live-slot", [liveBar]);
      handoffBar = makeStackedBar(doc, "nav-network-bar-handoff");
      const handoffLayer = makeEl(doc, "span", "nav-network-bar-handoff-layer", [handoffBar.bar]);
      handoffLayer.setAttribute("aria-hidden", "true");
      container.replaceChildren(viewport, liveSlot, handoffLayer);
    } else {
      container.replaceChildren(viewport);
    }

    const adaptiveMaxTicks = config.adaptiveMaxTicks === true;
    if (adaptiveMaxTicks) {
      container.dataset.maxTicks = String(config.maxDiscreteTicks);
      container.style.setProperty("--meter-track-height", `${config.trackHeightPx}px`);
    }

    return {
      doc,
      container,
      viewport,
      tape,
      historyBars,
      liveSlot,
      liveBar,
      liveBrickOrder: [],
      handoffBar,
      handoffAnim: null,
      enterAnim: null,
      visibleHistoryCount: visible,
      showLiveSlot: config.showLiveSlot,
      gapPx: config.gapPx,
      minLiveGapPx: config.minLiveGapPx ?? 8,
      barWidthPx: 0,
      lastContainerWidth: 0,
      fallbackPitchPx: config.fallbackPitchPx,
      withTips: config.withTips,
      adaptiveMaxTicks,
      categories: config.categories ?? null,
      tickConfig: Object.freeze({
        maxDiscreteTicks: config.maxDiscreteTicks,
        trackHeightPx: config.trackHeightPx,
        brickHeightPx: config.brickHeightPx ?? METER_BRICK_HEIGHT_PX,
        gapPx: config.tickGapPx ?? METER_TICK_GAP_PX,
        sliceMode: config.sliceMode ?? ACTIVITY_METER_CONFIG.barSliceMode,
      }),
      lastTransform: "",
      lastPaintedSlot: null,
      lastDataVersion: -1,
    };
  }

  /**
   * Cancel any in-flight GPU rollover handoff or fade-in animation on *meter* cleanly.
   *
   * @param {MeterConveyorView} meter
   */
  function resetMeterHandoff(meter) {
    if (meter.handoffAnim !== null) {
      try {
        meter.handoffAnim.cancel();
      } catch {
        // Ignore already-finished animation cancellation errors.
      }
      meter.handoffAnim = null;
    }
    if (meter.enterAnim !== null) {
      try {
        meter.enterAnim.cancel();
      } catch {
        // Ignore already-finished animation cancellation errors.
      }
      meter.enterAnim = null;
    }
    const lastBar = meter.historyBars[meter.historyBars.length - 1];
    if (lastBar) {
      lastBar.bar.style.opacity = "";
    }
    if (meter.handoffBar) {
      meter.handoffBar.bar.style.visibility = "hidden";
    }
  }

  /**
   * Paint one stacked bar and its Git Sync -> API -> Errors -> Local fixed-height request
   * bricks (`brickHeightPx`, separated by `gapPx`). Saturated bursts fill all `cap` bricks
   * proportionally with `data-overflow="true"` rather than collapsing into a solid slab.
   *
   * @param {Document} doc
   * @param {StackedBarView} view
   * @param {ScaledActivityBar} entry
   * @param {string | null} tipText
   * @param {Readonly<ActivityBarTickConfig>} tickConfig
   * @returns {Readonly<ActivityBarTickPlan>}
   */
  function paintStackedBar(doc, view, entry, tipText, tickConfig) {
    const plan = planActivityBarTicks(entry, tickConfig);
    view.bar.dataset.kind = entry.kind;
    view.bar.dataset.ticks = plan.mode;
    view.bar.dataset.overflow = plan.overflow ? "true" : "false";
    view.bar.dataset.sliceMode = plan.sliceMode;
    view.bar.style.setProperty("--nav-network-bar-level", String(entry.height));
    view.bar.style.setProperty("--nav-network-bar-height", `${plan.heightPx}px`);

    view.segLocal.dataset.active = plan.local > 0 ? "true" : "false";
    syncSegmentTicks(doc, view.segLocal, plan.local);

    view.segTool.dataset.active = plan.tool > 0 ? "true" : "false";
    syncSegmentTicks(doc, view.segTool, plan.tool);

    view.segGitSync.dataset.active = plan.gitSync > 0 ? "true" : "false";
    syncSegmentTicks(doc, view.segGitSync, plan.gitSync);

    view.segApi.dataset.active = plan.api > 0 ? "true" : "false";
    syncSegmentTicks(doc, view.segApi, plan.api);

    view.segError.dataset.active = plan.error > 0 ? "true" : "false";
    syncSegmentTicks(doc, view.segError, plan.error);

    if (tipText !== null) {
      view.bar.dataset.tipText = tipText;
    }
    return plan;
  }

  /**
   * Compute and apply an exact integer `--meter-bar-width` on a wide conveyor meter so
   * every one of the `visibleHistoryCount` history bars and the 1 live bar shares the
   * exact same integer pixel width (`0.0 px` variance) and exact integer conveyor pitch.
   *
   * @param {MeterConveyorView} meter
   * @param {number} [fallbackContainerWidth]
   * @returns {number}
   */
  function syncWideMeterBarWidth(meter, fallbackContainerWidth = 0) {
    if (!meter.showLiveSlot) {
      return 0;
    }
    const measured =
      typeof meter.container.clientWidth === "number" && meter.container.clientWidth > 0
        ? meter.container.clientWidth
        : typeof meter.container.getBoundingClientRect === "function"
          ? meter.container.getBoundingClientRect().width
          : 0;
    const containerWidth = Math.floor(measured > 0 ? measured : fallbackContainerWidth);
    if (containerWidth <= 0) {
      return meter.barWidthPx;
    }
    if (containerWidth === meter.lastContainerWidth && meter.barWidthPx > 0) {
      return meter.barWidthPx;
    }
    const totalBars = meter.visibleHistoryCount + 1;
    const internalGaps = (meter.visibleHistoryCount - 1) * meter.gapPx;
    const barWidth = Math.max(
      2,
      Math.floor((containerWidth - internalGaps - meter.minLiveGapPx) / totalBars),
    );
    meter.lastContainerWidth = containerWidth;
    meter.barWidthPx = barWidth;
    meter.container.style.setProperty("--meter-bar-width", `${barWidth}px`);
    return barWidth;
  }

  /**
   * Measure one bar pitch (`barWidth + gapPx` when locked to an integer column width, else
   * `(viewportWidth + gap) / visibleHistoryCount`) with a deterministic fallback for
   * browserless DOM tests where layout width is zero.
   *
   * @param {MeterConveyorView} meter
   * @returns {number}
   */
  function measureMeterPitch(meter) {
    if (meter.showLiveSlot && meter.barWidthPx > 0) {
      return meter.barWidthPx + meter.gapPx;
    }
    const clientWidth =
      typeof meter.viewport.clientWidth === "number" && meter.viewport.clientWidth > 0
        ? meter.viewport.clientWidth
        : 0;
    const width =
      clientWidth > 0
        ? clientWidth
        : typeof meter.viewport.getBoundingClientRect === "function"
          ? meter.viewport.getBoundingClientRect().width
          : 0;
    if (width > 0) {
      return (width + meter.gapPx) / meter.visibleHistoryCount;
    }
    return meter.fallbackPitchPx;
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
    const customButton = deps.button ?? null;
    const rawButton = customButton ?? rawDoc.getElementById("nav-network-btn");
    if (!rawButton) {
      return null;
    }
    const doc = rawDoc;
    const win = rawWin;
    const button = rawButton;
    const isolatedInstance = customButton !== null;

    // Remove delegated data-tip-text so app.js does not double-fire alongside our
    // pointer-only rich tooltip.
    button.removeAttribute("data-tip-text");

    const mb = win.metabrowser;
    const tooltip = win.MetabrowserTooltip;
    const formatSize =
      typeof mb?.formatSize === "function"
        ? (/** @type {number} */ bytes) => mb.formatSize(bytes)
        : defaultFormatBytes;
    const fetchImpl =
      deps.fetch ??
      (typeof globalThis.fetch === "function"
        ? (/** @type {RequestInfo | URL} */ input, /** @type {RequestInit | undefined} */ init) =>
            globalThis.fetch(input, init)
        : null);
    const monitor =
      deps.monitor ?? createHealthMonitor(deps.monitorDeps ?? { fetch: fetchImpl ?? undefined });
    const ownedMonitor = deps.monitor === undefined;

    // Upgrade the calm 8-bar history thumbnail (completed buckets only — no live bar,
    // divider, or pulsing chrome) on the LEFT and keep the sculpted status-colored Cloud
    // icon on the RIGHT inside #nav-network-btn.
    let headerMeter = /** @type {HTMLElement | null} */ (
      button.querySelector(".nav-network-meter")
    );
    if (!headerMeter) {
      headerMeter = makeEl(doc, "span", "nav-network-meter");
      headerMeter.setAttribute("aria-hidden", "true");
      const existingIcon = button.querySelector(".nav-network-icon");
      if (existingIcon) {
        button.insertBefore(headerMeter, existingIcon);
      } else {
        button.append(headerMeter);
      }
    }
    const headerMeterView = buildMeterConveyorView(doc, headerMeter, HEADER_BAR_COUNT, {
      gapPx: 1,
      brickHeightPx: HEADER_BRICK_HEIGHT_PX,
      tickGapPx: HEADER_TICK_GAP_PX,
      fallbackPitchPx: 3,
      withTips: false,
      showLiveSlot: false,
      categories: HEADER_TRAFFIC_CATEGORIES,
      maxDiscreteTicks: HEADER_MAX_DISCRETE_TICKS,
      trackHeightPx: HEADER_TRACK_HEIGHT_PX,
    });

    // Build body-portaled popover `#network-status-panel`.
    const panel = doc.createElement("div");
    panel.className = "menu network-status-panel";
    if (!isolatedInstance) {
      panel.id = "network-status-panel";
    }
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Network and logs");
    panel.hidden = true;

    // ── Sticky Header ────────────────────────────────────────────────────────────
    const header = makeEl(doc, "div", "network-status-header");
    const headerTop = makeEl(doc, "div", "network-status-header-top");
    const badgeIcon = makeEl(doc, "span", "nav-network-icon");
    badgeIcon.setAttribute("aria-hidden", "true");
    const headerCloudSvg = button.querySelector(".nav-network-icon > svg");
    if (headerCloudSvg && typeof headerCloudSvg.cloneNode === "function") {
      badgeIcon.append(headerCloudSvg.cloneNode(true));
    }
    const badgeText = makeEl(doc, "span", "network-status-badge-text", ["Online"]);
    const badge = makeEl(doc, "span", "file-header-badge network-status-badge", [
      badgeIcon,
      badgeText,
    ]);
    const badgeSlot = makeEl(doc, "span", "file-header-badge-slot network-status-badge-slot", [
      badge,
      ...NETWORK_STATUS_BADGE_LABELS.map((labelText) => {
        const sizerIcon = makeEl(doc, "span", "nav-network-icon");
        const sizer = makeEl(
          doc,
          "span",
          "file-header-badge network-status-badge file-header-badge-sizer",
          [sizerIcon, makeEl(doc, "span", "", [labelText])],
        );
        sizer.setAttribute("aria-hidden", "true");
        return sizer;
      }),
    ]);
    const summaryEl = makeEl(doc, "p", "network-status-summary");
    summaryEl.hidden = true;
    const diagnosticsEl = makeEl(doc, "div", "network-status-diagnostics");
    diagnosticsEl.hidden = true;

    const offlineToggleHost = makeEl(doc, "span", "network-status-offline-host");
    const refreshIconWrap = makeEl(doc, "span", "nav-refresh-icon");
    refreshIconWrap.setAttribute("aria-hidden", "true");
    refreshIconWrap.innerHTML = `${REFRESH_ICON}<span class="spinner spinner-sm nav-refresh-spinner" aria-hidden="true"></span>`;
    const refreshBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "btn nav-refresh network-status-refresh-btn", [
        refreshIconWrap,
        makeEl(doc, "span", "nav-refresh-label", ["Refresh"]),
      ])
    );
    refreshBtn.type = "button";
    if (!isolatedInstance) {
      refreshBtn.id = "nav-refresh";
    }
    refreshBtn.setAttribute("aria-label", "Refresh");
    refreshBtn.dataset.tipText = "Refresh";
    const statusGroup = makeEl(doc, "div", "network-status-status-group", [
      badgeSlot,
      offlineToggleHost,
      refreshBtn,
    ]);
    const inflightChip = makeEl(doc, "span", "network-status-inflight", ["Idle"]);
    inflightChip.dataset.active = "false";
    headerTop.append(statusGroup, inflightChip);

    const meterRow = makeEl(doc, "div", "network-status-meter-row");
    const wideMeter = makeEl(doc, "span", "network-status-meter-wide");
    wideMeter.setAttribute("role", "img");
    wideMeter.setAttribute(
      "aria-label",
      `Recent ${POPOVER_BAR_COUNT * DEFAULT_BUCKET_S}-second activity meter`,
    );
    const wideMeterView = buildMeterConveyorView(doc, wideMeter, POPOVER_BAR_COUNT - 1, {
      gapPx: 2,
      brickHeightPx: METER_BRICK_HEIGHT_PX,
      tickGapPx: METER_TICK_GAP_PX,
      fallbackPitchPx: 10,
      withTips: true,
      showLiveSlot: true,
      adaptiveMaxTicks: true,
      categories: HEADER_TRAFFIC_CATEGORIES,
      maxDiscreteTicks: POPOVER_MAX_DISCRETE_TICKS,
      trackHeightPx: POPOVER_TRACK_HEIGHT_PX,
    });
    meterRow.append(wideMeter);

    // Unified interactive top category chooser rendered through metabrowser.filterControls
    // (API, Git Sync, Local — toggling both the popover activity chart and every Event Log
    // tab immediately) + passive Errors indicator.
    const legendEl = makeEl(doc, "div", "network-status-meter-legend");
    const legendChipsHost = makeEl(doc, "span", "network-status-legend-chips-host");
    const errorSwatch = makeEl(doc, "span", "network-status-swatch network-status-swatch-error");
    errorSwatch.setAttribute("aria-hidden", "true");
    const errorLabel = makeEl(doc, "span", "network-status-legend-label", ["Errors"]);
    const errorLegendItem = makeEl(doc, "span", "network-status-legend-item", [
      errorSwatch,
      errorLabel,
    ]);
    errorLegendItem.dataset.legend = "error";
    errorLegendItem.dataset.tipText = "Failed or timed-out operations (always shown)";
    const legendItems = makeEl(doc, "div", "network-status-legend-items", [
      legendChipsHost,
      errorLegendItem,
    ]);
    legendEl.append(legendItems);

    // Live speed (ACTIVITY_RATE_WINDOW_S, colored) + muted rolling totals (ACTIVITY_WINDOW_S)
    // + hover details — each numeric cell reserves a fixed inline width with tabular numerals
    // so live updates never shift.
    const totalsEl = makeEl(doc, "div", "network-status-meter-totals");
    const legendSummaryEl = makeEl(doc, "span", "network-status-legend-summary", [
      `${DEFAULT_WINDOW_S}s: Idle`,
    ]);
    const bwUpEl = makeEl(doc, "span", "network-status-bw-up", ["↑ 0 B/s"]);
    bwUpEl.dataset.zero = "true";
    const bwDownEl = makeEl(doc, "span", "network-status-bw-down", ["↓ 0 B/s"]);
    bwDownEl.dataset.zero = "true";
    const bwTotalsLabelEl = makeEl(doc, "span", "network-status-bw-totals-window", [
      `${DEFAULT_WINDOW_S}s`,
    ]);
    const bwTotalUpEl = makeEl(doc, "span", "network-status-bw-total-up", ["↑ 0 B"]);
    const bwTotalDownEl = makeEl(doc, "span", "network-status-bw-total-down", ["↓ 0 B"]);
    const bwTotalsEl = makeEl(doc, "span", "network-status-bw-totals", [
      bwTotalsLabelEl,
      bwTotalUpEl,
      bwTotalDownEl,
    ]);
    // Order left -> right from slower rolling totals to fastest live 10 s speed,
    // with upload (↑) consistently before download (↓) across totals and live rates.
    const bandwidthEl = makeEl(doc, "span", "network-status-bandwidth", [
      bwTotalsEl,
      bwUpEl,
      bwDownEl,
    ]);
    totalsEl.append(legendSummaryEl, bandwidthEl);

    const subsystemsEl = makeEl(doc, "div", "network-status-subsystems");
    subsystemsEl.hidden = true;

    header.append(headerTop, summaryEl, diagnosticsEl, legendEl, meterRow, totalsEl, subsystemsEl);

    // ── Sticky Sub-Tab Bar ───────────────────────────────────────────────────────
    const githubActive =
      deps.githubEnabled === true ||
      Boolean(win.METABROWSER_REPOSITORY_CONTEXT) ||
      Boolean(win.METABROWSER_SOURCE_PIN) ||
      Boolean(doc.querySelector('[data-tab="pulls"]'));

    /** @type {Array<{ id: PopoverTab, label: string }>} */
    const tabSpecs = [
      { id: "timeline", label: "Timeline" },
      { id: "errors", label: "Errors" },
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
    const footerMeta = makeEl(doc, "div", "network-status-footer-meta");
    const writerStatus = makeEl(doc, "span", "network-status-writer-status");
    writerStatus.hidden = true;

    const logPathCode = makeEl(doc, "span", "network-status-log-path-text");
    const pathCopyBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "icon-btn network-status-path-copy")
    );
    pathCopyBtn.type = "button";
    pathCopyBtn.dataset.mbCopy = "text";
    pathCopyBtn.dataset.mbCopyText = "";
    pathCopyBtn.dataset.mbCopyLabel = "Copy log folder path";
    pathCopyBtn.dataset.tipText = "Copy log folder path";
    pathCopyBtn.setAttribute("aria-label", "Copy log folder path");
    if (win.MetabrowserIcons?.copy) {
      pathCopyBtn.innerHTML = win.MetabrowserIcons.copy;
    } else {
      pathCopyBtn.textContent = "Copy";
    }
    mb?.ownDelegate?.(pathCopyBtn);
    const logPathWrap = makeEl(doc, "span", "network-status-log-path", [logPathCode, pathCopyBtn]);
    logPathWrap.hidden = true;
    footerMeta.append(writerStatus, logPathWrap);

    const footerActions = makeEl(doc, "div", "network-status-footer-actions");
    const openFullBtn = /** @type {HTMLButtonElement} */ (
      makeEl(doc, "button", "btn network-status-full-btn", ["Open full logs"])
    );
    openFullBtn.type = "button";
    footerActions.append(openFullBtn);
    footer.append(footerMeta, footerActions);

    panel.append(header, tabNav, body, footer);
    doc.body?.append(panel);
    if (!isolatedInstance && typeof doc.dispatchEvent === "function") {
      try {
        doc.dispatchEvent(new CustomEvent("metabrowser:nav-refresh-mounted"));
      } catch {
        // Minimal test DOMs without CustomEvent do not need the shell-keymap hook.
      }
    }

    /** @type {PopoverTab} */
    let activeTab = "timeline";
    /** @type {ReadonlyArray<TrafficFilterCategory>} */
    let liveCategories = [...HEADER_TRAFFIC_CATEGORIES];
    /** @type {"network" | "all"} */
    let liveFilter = "network";
    let lastLegendOffline = false;
    let lastLegendStateKey = "";

    /**
     * Render the unified top category chooser through `metabrowser.filterControls` so it
     * belongs to the shell's single toggle-chip family (focus preservation, ARIA, styling).
     *
     * @param {boolean} offline
     * @param {boolean} [force]
     */
    function paintLegendChips(offline, force = false) {
      const stateKey = `${offline ? "1" : "0"}:${liveCategories.join(",")}`;
      if (!force && stateKey === lastLegendStateKey) {
        return;
      }
      lastLegendOffline = offline;
      lastLegendStateKey = stateKey;
      const chipOptions = [
        {
          value: "api",
          label: "API",
          className: "event-log-traffic-chip event-log-traffic-chip-api",
          tip: offline
            ? "Remote API calls (paused while offline)"
            : "Remote forge and service API calls",
        },
        {
          value: "git_sync",
          label: "Git Sync",
          className: "event-log-traffic-chip event-log-traffic-chip-git-sync",
          tip: offline
            ? "Remote Git sync (paused while offline)"
            : "Remote Git fetch, clone, ls-remote, and push",
        },
        {
          value: "tool",
          label: "Tools",
          className: "event-log-traffic-chip event-log-traffic-chip-tool",
          tip: offline
            ? "External CLI tools run by plugins (active while offline)"
            : "External CLI tools run by plugins",
        },
        {
          value: "local",
          label: "Local",
          className: "event-log-traffic-chip event-log-traffic-chip-local",
          tip: offline
            ? "Local server requests and on-machine work (active while offline)"
            : "Local server requests and on-machine work",
        },
      ];
      const controls = mb?.filterControls;
      if (controls && typeof controls.groupHtml === "function") {
        const restore = controls.keepFocus(legendChipsHost);
        legendChipsHost.innerHTML = controls.groupHtml({
          key: "meter-traffic",
          select: "many",
          layout: "wrap",
          label: "Activity categories",
          className: "network-status-legend-chips event-log-traffic-chips",
          showCheck: false,
          options: chipOptions,
          value: [...liveCategories],
        });
        for (const node of legendChipsHost.querySelectorAll(".chip")) {
          const chipEl = /** @type {HTMLElement} */ (node);
          const val = chipEl.dataset?.chipValue ?? chipEl.getAttribute?.("data-chip-value") ?? "";
          if (val) {
            chipEl.dataset.legend = val;
            chipEl.dataset.traffic = val;
            if (REMOTE_TRAFFIC_CATEGORIES.includes(/** @type {TrafficFilterCategory} */ (val))) {
              chipEl.dataset.paused = offline ? "true" : "false";
            }
          }
        }
        restore();
      } else {
        // Test-only fallback when filterControls is not injected; uses data-active rather
        // than duplicating filterControls's toggle ARIA contract.
        const fallbackNodes = chipOptions.map((opt) => {
          const btn = /** @type {HTMLButtonElement} */ (
            makeEl(doc, "button", `chip ${opt.className}`, [opt.label])
          );
          btn.type = "button";
          btn.dataset.chipKey = "meter-traffic";
          btn.dataset.chipValue = opt.value;
          btn.dataset.legend = opt.value;
          btn.dataset.traffic = opt.value;
          btn.dataset.tipText = opt.tip;
          btn.dataset.active = liveCategories.includes(
            /** @type {TrafficFilterCategory} */ (opt.value),
          )
            ? "true"
            : "false";
          if (
            REMOTE_TRAFFIC_CATEGORIES.includes(/** @type {TrafficFilterCategory} */ (opt.value))
          ) {
            btn.dataset.paused = offline ? "true" : "false";
          }
          btn.addEventListener("click", () => {
            applyLiveCategories(
              toggleMeterCategory(liveCategories, /** @type {TrafficFilterCategory} */ (opt.value)),
            );
          });
          return btn;
        });
        legendChipsHost.replaceChildren(...fallbackNodes);
      }
    }

    /**
     * Keep conveyor rAF gating aligned with what is actually visible on screen:
     * remote + external CLI tools while the popover is closed (so local-only loopback
     * browsing incurs zero idle header-glide frames) and including Local whenever the
     * popover is open with Local on.
     */
    function syncConveyorCategories() {
      conveyor.setActiveCategories(
        !panel.hidden && liveCategories.includes("local")
          ? ALL_TRAFFIC_CATEGORIES
          : HEADER_TRAFFIC_CATEGORIES,
      );
    }

    /**
     * Update the unified category selection across the popover top chooser, activity chart,
     * rolling summary line, and mounted Event Log minibrowser simultaneously.
     *
     * @param {ReadonlyArray<TrafficFilterCategory>} nextCategories
     */
    function applyLiveCategories(nextCategories) {
      const normalized = normalizeMeterCategories(nextCategories, liveCategories);
      const changed =
        normalized.length !== liveCategories.length ||
        normalized.some((value, idx) => value !== liveCategories[idx]);
      if (!changed) {
        return;
      }
      liveCategories = normalized;
      liveFilter = liveCategories.length === ALL_TRAFFIC_CATEGORIES.length ? "all" : "network";
      wideMeterView.categories = liveCategories;
      paintLegendChips(lastLegendOffline, true);
      syncConveyorCategories();
      const snap = monitor.snapshot();
      const isOffline =
        snap.manualOffline || snap.level === "offline" || snap.level === "disconnected";
      const settingsMeter = asRecord(win.METABROWSER_SETTINGS).ACTIVITY_METER;
      const settingsMeterObj =
        settingsMeter && typeof settingsMeter === "object"
          ? /** @type {Record<string, unknown>} */ (settingsMeter)
          : null;
      const intervals = resolveActivityIntervals(snap.serverHealth?.activity, settingsMeterObj);
      paintLegendSummary(
        formatActivitySummary(snap.buckets, {
          offline: isOffline,
          bucketSeconds: intervals.bucketSeconds,
          rateWindowSeconds: intervals.rateWindowSeconds,
          windowSeconds: intervals.totalWindowSeconds,
          formatSize,
          categories: liveCategories,
          tools: snap.serverHealth?.activity?.tools,
        }),
      );
      if (!panel.hidden) {
        renderConveyorMeter(wideMeterView, conveyor.sample(), true);
        if (activeTab !== "github") {
          minibrowser?.setCategories?.(liveCategories);
        }
      }
    }

    const unbindLegendChips = mb?.filterControls
      ? mb.filterControls.bind(legendChipsHost, {
          onChange(key, value) {
            if (
              key === "meter-traffic" &&
              (value === "api" || value === "git_sync" || value === "tool" || value === "local")
            ) {
              applyLiveCategories(toggleMeterCategory(liveCategories, value));
            }
          },
        })
      : null;
    paintLegendChips(false, true);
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
    /** @type {LiveMinibrowserHandle | null} */
    let activeFullMini = null;
    /** @type {HTMLElement | null} */
    let activeFullScrollEl = null;

    // Live in-place streaming state for both the popover minibrowser and full-logs overlay.
    const nowClock = deps.now ?? (() => Date.now());
    const setLiveTimer =
      deps.setTimeout ??
      ((/** @type {() => void} */ cb, /** @type {number} */ ms) => globalThis.setTimeout(cb, ms));
    const clearLiveTimer =
      deps.clearTimeout ??
      ((/** @type {unknown} */ id) =>
        globalThis.clearTimeout(/** @type {ReturnType<typeof setTimeout>} */ (id)));
    /** @type {string | null} */
    let lastLiveFingerprint = null;
    let lastLiveRefreshAt = Number.NEGATIVE_INFINITY;
    /** @type {unknown} */
    let liveRefreshTimer = null;
    let deferredPopoverRefresh = false;
    let deferredOverlayRefresh = false;
    let checkNowBusy = false;
    /** @type {HTMLButtonElement | null} */
    let activeCheckNowBtn = null;
    let recoveryDetailsOpen = false;
    let lastDiagnosticsKey = "";
    /** @type {Array<{ el: HTMLElement, nextProbeAt: string | number }>} */
    let countdownTargets = [];
    /** @type {unknown} */
    let countdownInterval = null;
    const setIntervalFn =
      deps.setInterval ??
      (typeof win.setInterval === "function"
        ? (/** @type {() => void} */ cb, /** @type {number} */ ms) => win.setInterval(cb, ms)
        : typeof globalThis.setInterval === "function"
          ? (/** @type {() => void} */ cb, /** @type {number} */ ms) =>
              globalThis.setInterval(cb, ms)
          : null);
    const clearIntervalFn =
      deps.clearInterval ??
      (typeof win.clearInterval === "function"
        ? (/** @type {unknown} */ id) =>
            win.clearInterval(/** @type {ReturnType<typeof setInterval>} */ (id))
        : typeof globalThis.clearInterval === "function"
          ? (/** @type {unknown} */ id) =>
              globalThis.clearInterval(/** @type {ReturnType<typeof setInterval>} */ (id))
          : null);

    function syncCheckNowButton() {
      if (!activeCheckNowBtn) {
        return;
      }
      activeCheckNowBtn.disabled = checkNowBusy;
      activeCheckNowBtn.setAttribute("aria-busy", String(checkNowBusy));
      activeCheckNowBtn.classList.toggle("mb-refreshing", checkNowBusy);
    }

    function stopCountdownTimer() {
      if (countdownInterval !== null) {
        clearIntervalFn?.(countdownInterval);
        countdownInterval = null;
      }
    }

    /** @returns {boolean} True while at least one countdown target is still in the future. */
    function updateCountdownLabels() {
      const nowMs = nowClock();
      let anyFuture = false;
      for (const target of countdownTargets) {
        const label = formatNextProbeCountdown(target.nextProbeAt, nowMs);
        if (label) {
          target.el.textContent = label;
          if (label !== "Check due now") {
            anyFuture = true;
          }
        }
      }
      if (!anyFuture) {
        stopCountdownTimer();
      }
      return anyFuture;
    }

    function syncCountdownTimer() {
      if (disposed || panel.hidden || countdownTargets.length === 0) {
        stopCountdownTimer();
        return;
      }
      const anyFuture = updateCountdownLabels();
      if (!anyFuture || !setIntervalFn) {
        stopCountdownTimer();
        return;
      }
      if (countdownInterval === null) {
        countdownInterval = setIntervalFn(updateCountdownLabels, COUNTDOWN_TICK_MS);
      }
    }

    /**
     * Format one recent transition line for the expandable recovery disclosure.
     *
     * @param {ConnectivityTransition} tr
     * @returns {string}
     */
    function formatTransitionLine(tr) {
      const parts = [];
      if (tr.at.length >= 19) {
        parts.push(`${tr.at.slice(11, 19)} UTC`);
      }
      const stateChange = `${tr.from_state.replace(/_/g, " ")} -> ${tr.to_state.replace(/_/g, " ")}`;
      parts.push(tr.host ? `${tr.host}: ${stateChange}` : stateChange);
      const reasonText = tr.detail || formatConnectivityCause(tr.cause);
      if (reasonText) {
        parts.push(reasonText);
      }
      if (tr.duration_s !== null) {
        parts.push(`after ${formatDurationSeconds(tr.duration_s)}`);
      }
      const probeText = formatProbeSummary(tr.probe);
      if (probeText) {
        parts.push(probeText);
      }
      return parts.join(" · ");
    }

    /**
     * Paint the compact diagnostics strip when degraded/offline/disconnected, or a subtle
     * single-line recent-recovery disclosure when online with a recent recovery transition.
     * Keeps the healthy state with empty `recent_transitions` completely empty and hidden.
     *
     * @param {HealthMonitorSnapshot} snap
     */
    function paintDiagnostics(snap) {
      const nowMs = nowClock();
      if (snap.level !== "online") {
        const isDisconnected = snap.level === "disconnected";
        const nonOnlineHosts = isDisconnected
          ? []
          : snap.connectivity.hosts.filter((entry) => entry.state !== "online");
        const showCheckNow = isDisconnected || !snap.manualOffline;
        const diagKey = JSON.stringify({
          mode: "active",
          level: snap.level,
          manualOffline: snap.manualOffline,
          hosts: nonOnlineHosts.map((h) => ({
            host: h.host,
            state: h.state,
            cause: h.cause,
            detail: h.detail,
            nextProbeAt: h.nextProbeAt,
            probe: h.probe,
          })),
        });
        if (diagKey === lastDiagnosticsKey) {
          syncCheckNowButton();
          syncCountdownTimer();
          return;
        }
        lastDiagnosticsKey = diagKey;
        countdownTargets = [];
        activeCheckNowBtn = null;
        diagnosticsEl.hidden = false;
        diagnosticsEl.dataset.mode = "active";
        diagnosticsEl.dataset.health = snap.level;

        /** @type {HTMLElement[]} */
        const children = [];
        if (nonOnlineHosts.length > 0) {
          const hostsList = makeEl(doc, "div", "network-status-diag-hosts");
          for (const entry of nonOnlineHosts) {
            const reasonText = entry.detail || formatConnectivityCause(entry.cause);
            const stateLabel = entry.state.replace(/_/g, " ");
            const primaryText = reasonText ? `${stateLabel} · ${reasonText}` : stateLabel;
            const hostHead = makeEl(doc, "div", "network-status-diag-host-head", [
              makeEl(doc, "span", "network-status-diag-host-name", [`${entry.host}:`]),
              makeEl(doc, "span", "network-status-diag-host-state", [primaryText]),
            ]);

            /** @type {Array<Node | string>} */
            const metaNodes = [];
            const probeText = formatProbeSummary(entry.probe);
            if (probeText) {
              const probeSpan = makeEl(doc, "span", "network-status-diag-probe", [probeText]);
              probeSpan.dataset.reachable = entry.probe?.reachable === true ? "true" : "false";
              metaNodes.push(probeSpan);
            }
            if (!snap.manualOffline && entry.nextProbeAt !== null) {
              const countdownText = formatNextProbeCountdown(entry.nextProbeAt, nowMs);
              if (countdownText) {
                const countdownSpan = makeEl(doc, "span", "network-status-diag-countdown", [
                  countdownText,
                ]);
                metaNodes.push(countdownSpan);
                countdownTargets.push({ el: countdownSpan, nextProbeAt: entry.nextProbeAt });
              }
            }

            const hostRow = makeEl(doc, "div", "network-status-diag-host", [
              hostHead,
              ...(metaNodes.length > 0
                ? [makeEl(doc, "div", "network-status-diag-meta", metaNodes)]
                : []),
            ]);
            hostRow.dataset.health = entry.state;
            hostsList.append(hostRow);
          }
          children.push(hostsList);
        }

        if (showCheckNow) {
          const checkBtn = /** @type {HTMLButtonElement} */ (
            makeEl(doc, "button", "btn network-status-check", ["Check now"])
          );
          checkBtn.type = "button";
          activeCheckNowBtn = checkBtn;
          syncCheckNowButton();
          checkBtn.addEventListener("click", () => {
            if (checkNowBusy || disposed) {
              return;
            }
            checkNowBusy = true;
            syncCheckNowButton();
            void Promise.resolve(monitor.checkNow())
              .catch(() => {})
              .finally(() => {
                checkNowBusy = false;
                if (!disposed) {
                  syncCheckNowButton();
                  paintDiagnostics(monitor.snapshot());
                }
              });
          });
          children.push(makeEl(doc, "div", "network-status-diag-actions", [checkBtn]));
        }

        if (children.length === 0) {
          diagnosticsEl.hidden = true;
          diagnosticsEl.replaceChildren();
          stopCountdownTimer();
        } else {
          diagnosticsEl.replaceChildren(...children);
          syncCountdownTimer();
        }
        return;
      }

      // Healthy online state: only show a subtle recovery summary when a recent recovery
      // occurred within RECENT_RECOVERY_WINDOW_MS; otherwise keep diagnostics completely clean.
      countdownTargets = [];
      activeCheckNowBtn = null;
      stopCountdownTimer();
      const recovery = describeRecentRecovery(snap.connectivity.recentTransitions, nowMs);
      if (!recovery) {
        if (lastDiagnosticsKey !== "empty") {
          lastDiagnosticsKey = "empty";
          diagnosticsEl.hidden = true;
          delete diagnosticsEl.dataset.mode;
          delete diagnosticsEl.dataset.health;
          diagnosticsEl.replaceChildren();
        }
        return;
      }

      const recKey = JSON.stringify({
        mode: "recovered",
        summaryText: recovery.summaryText,
        transitions: recovery.transitions.map((t) => `${t.at}|${t.host}|${t.to_state}`),
      });
      if (recKey === lastDiagnosticsKey) {
        return;
      }
      lastDiagnosticsKey = recKey;
      diagnosticsEl.hidden = false;
      diagnosticsEl.dataset.mode = "recovered";
      diagnosticsEl.dataset.health = "online";

      const details = /** @type {HTMLDetailsElement} */ (
        makeEl(doc, "details", "network-status-recovery")
      );
      if (recoveryDetailsOpen) {
        details.open = true;
        details.setAttribute("open", "");
      }
      details.addEventListener("toggle", () => {
        recoveryDetailsOpen = details.open === true;
      });
      const summaryNode = makeEl(doc, "summary", "network-status-recovery-summary", [
        recovery.summaryText,
      ]);
      const listNode = makeEl(
        doc,
        "ul",
        "network-status-transitions",
        recovery.transitions.map((tr) =>
          makeEl(doc, "li", "network-status-transition", [formatTransitionLine(tr)]),
        ),
      );
      details.append(summaryNode, listNode);
      diagnosticsEl.replaceChildren(details);
    }

    function cancelLiveRefreshTimer() {
      if (liveRefreshTimer !== null) {
        clearLiveTimer(liveRefreshTimer);
        liveRefreshTimer = null;
      }
    }

    function syncMonitorActive() {
      monitor.setPopoverOpen(!panel.hidden || activeOverlayClose !== null);
    }

    function isAtScrollTop(/** @type {HTMLElement | null} */ el) {
      return (
        !el ||
        (typeof el.scrollTop === "number" ? el.scrollTop : 0) <= LIVE_TAIL_SCROLL_THRESHOLD_PX
      );
    }

    function flushLiveLogRefresh() {
      if (disposed) {
        return;
      }
      lastLiveRefreshAt = nowClock();
      if (!panel.hidden) {
        if (isAtScrollTop(body)) {
          deferredPopoverRefresh = false;
          if (activeTab === "github") {
            void loadGithubRequests({ silent: true });
          } else {
            minibrowser?.refresh();
          }
        } else {
          deferredPopoverRefresh = true;
        }
      }
      if (activeFullMini !== null) {
        if (isAtScrollTop(activeFullScrollEl)) {
          deferredOverlayRefresh = false;
          activeFullMini.refresh();
        } else {
          deferredOverlayRefresh = true;
        }
      }
    }

    function scheduleLiveLogRefresh() {
      if (disposed || (panel.hidden && activeFullMini === null)) {
        return;
      }
      const elapsed = nowClock() - lastLiveRefreshAt;
      if (elapsed >= LIVE_LOG_REFRESH_MIN_MS) {
        cancelLiveRefreshTimer();
        flushLiveLogRefresh();
        return;
      }
      if (liveRefreshTimer === null) {
        const waitMs = Math.max(50, LIVE_LOG_REFRESH_MIN_MS - elapsed);
        liveRefreshTimer = setLiveTimer(() => {
          liveRefreshTimer = null;
          flushLiveLogRefresh();
        }, waitMs);
      }
    }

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
      /** @type {{ forceRefresh?: boolean }} */ options = {},
    ) {
      if (minibrowser) {
        const beforeCats = minibrowser.getCategories?.() ?? null;
        const categoriesChanged =
          beforeCats !== null &&
          (beforeCats.length !== liveCategories.length ||
            beforeCats.some((value, idx) => value !== liveCategories[idx]));
        if (categoriesChanged) {
          minibrowser.setCategories?.(liveCategories);
        }
        if (minibrowser.getView() !== view) {
          minibrowser.setView(view);
        } else if (!categoriesChanged && options.forceRefresh) {
          minibrowser.refresh();
        }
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
          categories: liveCategories,
          filter: liveFilter,
          limit: 40,
          compact: true,
          showFilterToggle: false,
          onViewChange(nextView) {
            syncTabSelection(nextView);
          },
          onCategoriesChange(nextCategories) {
            applyLiveCategories(nextCategories);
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

    async function loadGithubRequests(/** @type {{ silent?: boolean }} */ options = {}) {
      const silent = options.silent === true;
      githubAbort?.abort();
      githubAbort = new AbortController();
      const signal = githubAbort.signal;
      if (!fetchImpl) {
        return;
      }
      if (!silent) {
        let loadingNode;
        if (typeof mb?.createLoadingProgress === "function") {
          loadingNode = mb.createLoadingProgress("missing", "Loading GitHub API summary");
        } else {
          loadingNode = makeEl(doc, "div", "notice");
          loadingNode.setAttribute("role", "status");
          loadingNode.setAttribute("aria-label", "Loading GitHub API summary");
        }
        githubSlot.replaceChildren(loadingNode);
      }
      try {
        const sdkReady =
          typeof win.metabrowser?.latencyClass === "function"
            ? Promise.resolve()
            : (win.MetabrowserAssets?.ensureAsset?.("sdk-views")?.catch(() => undefined) ??
              Promise.resolve());
        const [response] = await Promise.all([
          fetchImpl(GH_REQUESTS_ROUTE, {
            headers: { accept: "application/json" },
            signal,
          }),
          sdkReady,
        ]);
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
        renderGithubSummary(doc, githubSlot, payload, {
          latencyClass: win.metabrowser?.latencyClass ?? null,
        });
      } catch (error) {
        if (signal.aborted || disposed || silent) {
          return;
        }
        console.error("Could not load GitHub API summary", error);
        const errNotice = makeEl(doc, "div", "notice", ["GitHub API summary is unavailable."]);
        errNotice.setAttribute("data-severity", "error");
        errNotice.setAttribute("role", "alert");
        githubSlot.replaceChildren(errNotice);
      }
    }

    /**
     * @param {PopoverTab} tab
     * @param {{ forceRefresh?: boolean }} [options]
     */
    function selectTab(tab, options = {}) {
      const target = tabButtons.has(tab) ? tab : "timeline";
      syncTabSelection(target);
      if (target === "github") {
        void loadGithubRequests({
          silent: options.forceRefresh === true && githubSlot.childNodes.length > 0,
        });
      } else {
        void ensureMinibrowserMounted(target, options);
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
      const availableWidth = Math.max(0, vw - margin * 2);
      const width = Math.min(540, availableWidth);
      const top = Math.min(Math.max(margin, rect.bottom + 6), Math.max(margin, vh - 240));
      const preferredLeft = rect.right - width;
      const left = Math.min(Math.max(margin, preferredLeft), Math.max(margin, vw - width - margin));
      const maxHeight = Math.max(200, vh - top - 16);
      panel.style.top = `${Math.round(top)}px`;
      panel.style.left = `${Math.round(left)}px`;
      panel.style.width = `${Math.round(width)}px`;
      panel.style.height = `${Math.round(maxHeight)}px`;
      panel.style.maxHeight = `${Math.round(maxHeight)}px`;
      syncWideMeterBarWidth(wideMeterView, Math.round(width) - 26);
    }

    const rafFn =
      typeof win.requestAnimationFrame === "function"
        ? win.requestAnimationFrame.bind(win)
        : typeof globalThis.requestAnimationFrame === "function"
          ? globalThis.requestAnimationFrame.bind(globalThis)
          : null;
    const cafFn =
      typeof win.cancelAnimationFrame === "function"
        ? win.cancelAnimationFrame.bind(win)
        : typeof globalThis.cancelAnimationFrame === "function"
          ? globalThis.cancelAnimationFrame.bind(globalThis)
          : null;

    /**
     * Render one conveyor frame onto *meter*, updating only GPU `translate3d` on pure
     * sub-second phase ticks and repainting bar shapes only when the slot or data changes.
     *
     * @param {MeterConveyorView} meter
     * @param {ActivityConveyorFrame} frame
     * @param {boolean} forceBars
     */
    function renderConveyorMeter(meter, frame, forceBars = false) {
      if (meter.showLiveSlot && (forceBars || meter.barWidthPx === 0)) {
        syncWideMeterBarWidth(meter);
      }
      const pitch = measureMeterPitch(meter);
      const rawOffsetPx = frame.phase * pitch;
      // Snap horizontal conveyor glide to whole CSS pixels on the wide popover chart (so
      // 3 px bricks and 2 px gaps never resample across subpixel GPU transforms) and to
      // physical device pixels on the compact 2 px header thumbnail.
      let offsetPx = rawOffsetPx;
      if (meter.showLiveSlot) {
        offsetPx = Math.round(rawOffsetPx);
      } else {
        const dpr =
          typeof win.devicePixelRatio === "number" && win.devicePixelRatio > 0
            ? win.devicePixelRatio
            : 0;
        offsetPx = dpr > 0 ? Math.round(rawOffsetPx * dpr) / dpr : rawOffsetPx;
      }
      const nextTransform =
        offsetPx > 0 ? `translate3d(-${offsetPx.toFixed(3)}px, 0, 0)` : "translate3d(0px, 0, 0)";
      if (nextTransform !== meter.lastTransform) {
        meter.tape.style.transform = nextTransform;
        meter.lastTransform = nextTransform;
      }

      const prevSlot = meter.lastPaintedSlot;
      const slotChanged = prevSlot !== frame.currentSlot;
      const dataChanged = meter.lastDataVersion !== frame.dataVersion;
      if (!forceBars && !slotChanged && !dataChanged) {
        return;
      }

      const historyEntries = frame
        .history(meter.visibleHistoryCount)
        .map((entry) => filterActivityBar(entry, meter.categories));
      const liveEntry = filterActivityBar(frame.live, meter.categories);
      if (meter.adaptiveMaxTicks) {
        let peakOps = 0;
        const consider = (/** @type {ScaledActivityBar | undefined} */ item) => {
          if (!item) {
            return;
          }
          const ops =
            Math.round(nonNegative(item.localCount)) +
            Math.round(nonNegative(item.toolOk)) +
            Math.round(nonNegative(item.gitSyncOk)) +
            Math.round(nonNegative(item.apiOk)) +
            Math.round(nonNegative(item.errorCount));
          if (ops > peakOps) {
            peakOps = ops;
          }
        };
        for (const entry of historyEntries) {
          consider(entry);
        }
        if (meter.showLiveSlot) {
          consider(liveEntry);
        }
        const currentCap = meter.tickConfig.maxDiscreteTicks ?? POPOVER_MAX_DISCRETE_TICKS;
        const nextCap = computePopoverStackCapacity(currentCap, peakOps);
        if (nextCap > currentCap) {
          const brickPx = meter.tickConfig.brickHeightPx ?? METER_BRICK_HEIGHT_PX;
          const tickGap = meter.tickConfig.gapPx ?? METER_TICK_GAP_PX;
          const nextTrackPx = nextCap * brickPx + (nextCap - 1) * tickGap;
          meter.tickConfig = Object.freeze({
            ...meter.tickConfig,
            maxDiscreteTicks: nextCap,
            trackHeightPx: nextTrackPx,
          });
          meter.container.dataset.maxTicks = String(nextCap);
          meter.container.style.setProperty("--meter-track-height", `${nextTrackPx}px`);
        }
      }
      const barCount = meter.historyBars.length;
      const bucketSeconds = Math.max(1, Math.round(frame.bucketMs / 1000));
      for (let index = 0; index < barCount; index += 1) {
        const entry = historyEntries[index] ?? IDLE_BAR;
        const slotsAgo = Math.max(1, barCount - index);
        const tip = meter.withTips
          ? formatActivityBarTooltip(entry, {
              isLive: false,
              ageSeconds: slotsAgo * bucketSeconds,
              bucketSeconds,
              formatSize,
            })
          : null;
        paintStackedBar(meter.doc, meter.historyBars[index], entry, tip, meter.tickConfig);
      }

      // On sequential slot rollover (S -> S + 1), animate the just-finished bar whole into
      // the newly opened right slot: glide across the 8 px gap from the popover's live slot,
      // or fade in whole in the header thumbnail (zero sliced/clipped slivers).
      const steppedOneSlot = slotChanged && prevSlot !== null && frame.currentSlot === prevSlot + 1;
      const newestEntry = historyEntries[barCount - 1] ?? IDLE_BAR;
      const newestView = meter.historyBars[barCount - 1] ?? null;
      if (steppedOneSlot && !frame.reducedMotion && newestEntry.kind !== "idle" && newestView) {
        resetMeterHandoff(meter);
        if (
          meter.showLiveSlot &&
          meter.handoffBar &&
          meter.liveSlot &&
          typeof meter.liveSlot.getBoundingClientRect === "function" &&
          typeof newestView.bar.getBoundingClientRect === "function" &&
          typeof meter.handoffBar.bar.animate === "function"
        ) {
          const liveRect = meter.liveSlot.getBoundingClientRect();
          const targetRect = newestView.bar.getBoundingClientRect();
          const driftPx = (HANDOFF_DURATION_MS / Math.max(250, frame.bucketMs)) * pitch;
          const deltaX = Math.round(liveRect.left - targetRect.left + driftPx);
          if (liveRect.width > 0 && deltaX > 1) {
            const flying = meter.handoffBar;
            paintStackedBar(meter.doc, flying, newestEntry, null, meter.tickConfig);
            flying.bar.style.width = `${Math.round(liveRect.width)}px`;
            flying.bar.style.visibility = "visible";
            newestView.bar.style.opacity = "0";
            const anim = flying.bar.animate(
              [
                { transform: "translate3d(0px, 0, 0)" },
                { transform: `translate3d(-${deltaX}px, 0, 0)` },
              ],
              {
                duration: HANDOFF_DURATION_MS,
                easing: "cubic-bezier(0.22, 1, 0.36, 1)",
              },
            );
            meter.handoffAnim = anim;
            const finish = () => {
              if (meter.handoffAnim === anim) {
                meter.handoffAnim = null;
              }
              newestView.bar.style.opacity = "";
              flying.bar.style.visibility = "hidden";
            };
            anim.onfinish = finish;
            anim.oncancel = finish;
          }
        } else if (!meter.showLiveSlot && typeof newestView.bar.animate === "function") {
          const anim = newestView.bar.animate([{ opacity: 0 }, { opacity: 1 }], {
            duration: HANDOFF_DURATION_MS,
            easing: "ease-out",
          });
          meter.enterAnim = anim;
          const finish = () => {
            if (meter.enterAnim === anim) {
              meter.enterAnim = null;
            }
          };
          anim.onfinish = finish;
          anim.oncancel = finish;
        }
      } else if (slotChanged) {
        resetMeterHandoff(meter);
      }

      if (meter.showLiveSlot && meter.liveBar) {
        const nextLivePlan = planActivityBarTicks(liveEntry, meter.tickConfig);
        if (slotChanged) {
          meter.liveBrickOrder = [];
        }

        const liveTip = meter.withTips
          ? formatActivityBarTooltip(liveEntry, {
              isLive: true,
              bucketSeconds,
              formatSize,
            })
          : null;
        const painted = paintLiveChronologicalBar(
          meter.doc,
          meter.liveBar,
          liveEntry,
          liveTip,
          meter.tickConfig,
          meter.liveBrickOrder,
          nextLivePlan,
        );
        meter.liveBrickOrder = painted.order;
      }

      meter.lastPaintedSlot = frame.currentSlot;
      meter.lastDataVersion = frame.dataVersion;
    }

    const conveyor = createActivityConveyor({
      requestAnimationFrame: rafFn ?? undefined,
      cancelAnimationFrame: cafFn ?? undefined,
      isHidden: () => doc.hidden === true,
      initialWindowCount: HEADER_BAR_COUNT,
      includeLive: false,
      activeCategories: HEADER_TRAFFIC_CATEGORIES,
      onFrame(frame) {
        renderConveyorMeter(headerMeterView, frame, false);
        if (!panel.hidden) {
          renderConveyorMeter(wideMeterView, frame, false);
        }
      },
    });

    let lastLegendSummaryKey = "";

    /**
     * Render the popover's rolling request counts, colored live transfer speed (`rateWindowSeconds`),
     * muted rolling totals (`windowSeconds`), and hover tooltip with both.
     *
     * @param {ActivitySummaryModel} model
     */
    function paintLegendSummary(model) {
      const toolText =
        model.totalTool > 0 ? formatToolSummaryPart(model.totalTool, model.tools) : "";
      const summaryKey = [
        model.offline ? "1" : "0",
        model.idle ? "1" : "0",
        model.hiddenLocal ? "1" : "0",
        model.windowLabel,
        model.totalApi,
        model.totalGitSync,
        model.totalTool,
        toolText,
        model.totalLocal,
        model.totalErr,
        model.rateInLabel,
        model.rateOutLabel,
        model.bytesInLabel,
        model.bytesOutLabel,
        model.bandwidthTip,
      ].join("|");
      if (summaryKey === lastLegendSummaryKey) {
        return;
      }
      lastLegendSummaryKey = summaryKey;

      /** @type {Array<Node | string>} */
      const nodes = [];
      if (model.offline) {
        nodes.push(makeEl(doc, "span", "network-status-summary-offline", ["Local only"]), " · ");
      }
      const hasCounts =
        model.totalApi > 0 ||
        model.totalGitSync > 0 ||
        model.totalTool > 0 ||
        model.totalLocal > 0 ||
        model.totalErr > 0;
      if (model.hiddenLocal) {
        nodes.push(`${model.windowLabel}: Local hidden`);
      } else if (model.idle || !hasCounts) {
        nodes.push(`${model.windowLabel}: Idle`);
      } else {
        nodes.push(`${model.windowLabel}: `);
        let needSep = false;
        const appendPart = (/** @type {Node | string} */ part) => {
          if (needSep) {
            nodes.push(" · ");
          }
          nodes.push(part);
          needSep = true;
        };
        if (model.totalApi > 0) {
          appendPart(`${model.totalApi} API`);
        }
        if (model.totalGitSync > 0) {
          appendPart(`${model.totalGitSync} git sync`);
        }
        if (model.totalTool > 0) {
          appendPart(toolText);
        }
        if (model.totalLocal > 0) {
          appendPart(`${model.totalLocal} local`);
        }
        if (model.totalErr > 0) {
          const errLabel = `${model.totalErr} ${model.totalErr === 1 ? "error" : "errors"}`;
          appendPart(makeEl(doc, "span", "network-status-summary-error", [errLabel]));
        }
      }
      legendSummaryEl.replaceChildren(...nodes);
      legendSummaryEl.dataset.tipText = model.text;

      bwDownEl.textContent = model.rateInLabel;
      bwDownEl.dataset.zero = model.rateBytesInPerSec > 0 ? "false" : "true";
      bwUpEl.textContent = model.rateOutLabel;
      bwUpEl.dataset.zero = model.rateBytesOutPerSec > 0 ? "false" : "true";
      bwTotalsLabelEl.textContent = model.windowLabel;
      bwTotalDownEl.textContent = model.bytesInLabel;
      bwTotalUpEl.textContent = model.bytesOutLabel;
      bandwidthEl.dataset.tipText = model.bandwidthTip;
      bandwidthEl.setAttribute("aria-label", model.bandwidthTip);
    }

    /** Paint button, meters, legend, and popover header/footer from *snap*. */
    function paint(/** @type {HealthMonitorSnapshot} */ snap) {
      const isOffline =
        snap.manualOffline || snap.level === "offline" || snap.level === "disconnected";
      const offlineFlag = isOffline ? "true" : "false";
      const manualFlag = snap.manualOffline ? "true" : "false";

      button.dataset.health = snap.level;
      button.dataset.manualOffline = manualFlag;
      button.setAttribute("aria-label", snap.ariaLabel);

      panel.dataset.offline = offlineFlag;
      headerMeterView.container.dataset.offline = offlineFlag;
      headerMeterView.container.dataset.manualOffline = manualFlag;
      wideMeter.dataset.offline = offlineFlag;
      wideMeter.dataset.manualOffline = manualFlag;
      legendEl.dataset.offline = offlineFlag;
      legendEl.dataset.manualOffline = manualFlag;

      const settingsMeter = asRecord(win.METABROWSER_SETTINGS).ACTIVITY_METER;
      const settingsMeterObj =
        settingsMeter && typeof settingsMeter === "object"
          ? /** @type {Record<string, unknown>} */ (settingsMeter)
          : null;
      const intervals = resolveActivityIntervals(snap.serverHealth?.activity, settingsMeterObj);
      wideMeter.setAttribute(
        "aria-label",
        `Recent ${POPOVER_BAR_COUNT * intervals.bucketSeconds}-second activity meter`,
      );

      conveyor.ingest({
        buckets: snap.buckets,
        bucketS: intervals.bucketSeconds,
        headSlot: snap.activityClock?.headSlot ?? null,
        slotOffsetMs: snap.activityClock?.slotOffsetMs ?? null,
        receivedAtMs: snap.activityClock?.receivedAtMs,
        inFlight: snap.inFlight,
        refreshing: snap.refreshing,
      });

      paintLegendChips(isOffline);
      paintLegendSummary(
        formatActivitySummary(snap.buckets, {
          offline: isOffline,
          bucketSeconds: intervals.bucketSeconds,
          rateWindowSeconds: intervals.rateWindowSeconds,
          windowSeconds: intervals.totalWindowSeconds,
          formatSize,
          categories: liveCategories,
          tools: snap.serverHealth?.activity?.tools,
        }),
      );

      badge.dataset.health = snap.level;
      badge.dataset.manualOffline = manualFlag;
      badgeText.textContent = snap.label;
      summaryEl.textContent = snap.summary;
      summaryEl.hidden = snap.level === "online";
      paintDiagnostics(snap);
      paintOfflineToggle(snap.manualOffline);

      const totalActive =
        snap.inFlight.api + snap.inFlight.gitSync + snap.inFlight.tool + snap.inFlight.local;
      if (totalActive > 0) {
        const parts = [];
        if (snap.inFlight.api > 0) {
          parts.push(`${snap.inFlight.api} API`);
        }
        if (snap.inFlight.gitSync > 0) {
          parts.push(`${snap.inFlight.gitSync} git sync`);
        }
        if (snap.inFlight.tool > 0) {
          const byToolEntries = Object.entries(snap.inFlight.byTool ?? {});
          const toolBreakdown =
            byToolEntries.length > 0
              ? ` (${byToolEntries.map(([id, n]) => `${id}: ${n}`).join(", ")})`
              : "";
          parts.push(
            `${snap.inFlight.tool} ${snap.inFlight.tool === 1 ? "tool" : "tools"}${toolBreakdown}`,
          );
        }
        if (snap.inFlight.local > 0) {
          parts.push(`${snap.inFlight.local} local`);
        }
        const detail = `${parts.join(" · ")} active`;
        inflightChip.textContent = `${totalActive} active`;
        inflightChip.dataset.active = "true";
        inflightChip.dataset.tipText = detail;
        inflightChip.setAttribute("aria-label", detail);
      } else if (snap.refreshing) {
        inflightChip.textContent = "Active";
        inflightChip.dataset.active = "true";
        inflightChip.dataset.tipText = "Refreshing view";
        inflightChip.setAttribute("aria-label", "Refreshing view");
      } else {
        inflightChip.textContent = "Idle";
        inflightChip.dataset.active = "false";
        inflightChip.dataset.tipText = "No active tasks";
        inflightChip.setAttribute("aria-label", "No active tasks");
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

      const writerUnhealthy =
        snap.eventLog.state !== "recording" && snap.eventLog.state !== "ready";
      if (writerUnhealthy && snap.eventLog.summary) {
        writerStatus.textContent = snap.eventLog.summary;
        writerStatus.hidden = false;
      } else {
        writerStatus.textContent = "";
        writerStatus.hidden = true;
      }
      if (snap.eventLog.directory) {
        logPathCode.textContent = snap.eventLog.directory;
        logPathCode.dataset.tipText = `Activity logs folder: ${snap.eventLog.directory}`;
        pathCopyBtn.dataset.mbCopyText = snap.eventLog.directory;
        logPathWrap.hidden = false;
      } else {
        logPathCode.textContent = "";
        delete logPathCode.dataset.tipText;
        pathCopyBtn.dataset.mbCopyText = "";
        logPathWrap.hidden = true;
      }

      // Stream live events in place while the popover or Full Logs modal is open,
      // firing only when recent activity or connectivity state actually changed.
      const nextFingerprint = liveActivityFingerprint(snap);
      if (!panel.hidden || activeFullMini !== null) {
        if (lastLiveFingerprint !== null && nextFingerprint !== lastLiveFingerprint) {
          lastLiveFingerprint = nextFingerprint;
          scheduleLiveLogRefresh();
        } else {
          lastLiveFingerprint = nextFingerprint;
        }
      } else {
        lastLiveFingerprint = nextFingerprint;
      }
    }

    function closePanel() {
      if (panel.hidden) {
        return;
      }
      panel.hidden = true;
      stopCountdownTimer();
      button.setAttribute("aria-expanded", "false");
      githubAbort?.abort();
      githubAbort = null;
      deferredPopoverRefresh = false;
      if (activeFullMini === null) {
        cancelLiveRefreshTimer();
      }
      conveyor.setIncludeLive(false);
      conveyor.setWindowCount(HEADER_BAR_COUNT);
      syncConveyorCategories();
      syncMonitorActive();
      dismissal?.closed();
    }

    /** @param {PopoverTab} [tab] */
    function openPanel(tab) {
      if (disposed) {
        return;
      }
      tooltip?.hide(button);
      const wasHidden = panel.hidden === true;
      if (wasHidden) {
        panel.hidden = false;
        button.setAttribute("aria-expanded", "true");
        positionPanel();
        conveyor.setIncludeLive(true);
        conveyor.setWindowCount(POPOVER_BAR_COUNT);
        syncConveyorCategories();
        renderConveyorMeter(wideMeterView, conveyor.sample(), true);
        lastLiveFingerprint = liveActivityFingerprint(monitor.snapshot());
        lastLiveRefreshAt = nowClock();
        deferredPopoverRefresh = false;
        syncMonitorActive();
        paintDiagnostics(monitor.snapshot());
        dismissal?.opened();
      }
      const initialTab = tab ?? monitor.snapshot().defaultTab;
      selectTab(initialTab, { forceRefresh: wasHidden });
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
      /** @type {Array<{ id: "timeline" | "errors" | "kinds" | "latency", label: string }>} */
      const fullTabs = [
        { id: "timeline", label: "Timeline" },
        { id: "errors", label: "Errors" },
        { id: "kinds", label: "By kind" },
        { id: "latency", label: "Latency" },
      ];
      /** @type {Map<"timeline" | "errors" | "kinds" | "latency", HTMLButtonElement>} */
      const fullButtons = new Map();
      /** @type {"errors" | "timeline" | "kinds" | "latency"} */
      let selectedFullView = activeTab === "github" ? monitor.snapshot().defaultTab : activeTab;
      /** @param {"errors" | "timeline" | "kinds" | "latency"} chosen */
      const markFullTab = (chosen) => {
        for (const [id, btn] of fullButtons.entries()) {
          const on = id === chosen;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-selected", String(on));
        }
      };
      /** @param {"errors" | "timeline" | "kinds" | "latency"} chosen */
      const selectFullTab = (chosen) => {
        selectedFullView = chosen;
        markFullTab(chosen);
        fullMini?.setView(chosen);
      };
      for (const spec of fullTabs) {
        const btn = /** @type {HTMLButtonElement} */ (
          makeEl(doc, "button", "tab-btn", [spec.label])
        );
        btn.type = "button";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", "false");
        btn.addEventListener("click", () => {
          selectFullTab(spec.id);
        });
        fullBar.append(btn);
        fullButtons.set(spec.id, btn);
      }
      /** @param {Event} rawEvent */
      const onFullBarKeydown = (rawEvent) => {
        handleTabBarKeydown(rawEvent, fullButtons, () => selectedFullView, selectFullTab);
      };
      fullBar.addEventListener("keydown", onFullBarKeydown);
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
      const onOverlayScroll = () => {
        if (deferredOverlayRefresh && isAtScrollTop(bodyEl) && activeFullMini !== null) {
          deferredOverlayRefresh = false;
          lastLiveRefreshAt = nowClock();
          activeFullMini.refresh();
        }
      };
      function cleanup() {
        if (closed) {
          return;
        }
        closed = true;
        doc.removeEventListener("keydown", onKeydown);
        fullBar.removeEventListener("keydown", onFullBarKeydown);
        overlayEl.removeEventListener("pointerdown", onScrim);
        closeButton.removeEventListener("click", cleanup);
        bodyEl.removeEventListener("scroll", onOverlayScroll);
        fullMini?.dispose();
        if (activeFullMini === fullMini) {
          activeFullMini = null;
          activeFullScrollEl = null;
        }
        fullMini = null;
        deferredOverlayRefresh = false;
        if (panel.hidden) {
          cancelLiveRefreshTimer();
        }
        if (bgState && overlayApi?.restoreBackgroundState) {
          overlayApi.restoreBackgroundState(bgState);
        }
        overlayEl.remove();
        if (activeOverlayClose === cleanup) {
          activeOverlayClose = null;
        }
        syncMonitorActive();
        button.focus?.();
      }
      activeOverlayClose = cleanup;
      activeFullScrollEl = bodyEl;
      lastLiveFingerprint = liveActivityFingerprint(monitor.snapshot());
      lastLiveRefreshAt = nowClock();
      deferredOverlayRefresh = false;
      syncMonitorActive();
      doc.addEventListener("keydown", onKeydown);
      overlayEl.addEventListener("pointerdown", onScrim);
      closeButton.addEventListener("click", cleanup);
      bodyEl.addEventListener("scroll", onOverlayScroll, { passive: true });
      closeButton.focus?.();

      markFullTab(selectedFullView);
      try {
        const mod = await loadEventLogExports();
        if (closed || disposed) {
          return;
        }
        if (typeof mod?.mountLiveMinibrowser !== "function") {
          throw new Error("event-log plugin did not export mountLiveMinibrowser");
        }
        fullMini = mod.mountLiveMinibrowser(fullHost, {
          view: selectedFullView,
          categories: liveCategories,
          filter: liveFilter,
          limit: 200,
          compact: false,
          showFilterToggle: true,
          onViewChange(nextView) {
            selectedFullView = nextView;
            markFullTab(nextView);
          },
          onCategoriesChange(nextCategories) {
            applyLiveCategories(nextCategories);
          },
          onFilterChange(nextFilter) {
            liveFilter = nextFilter;
          },
        });
        activeFullMini = fullMini;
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
    /**
     * Shared ArrowLeft/ArrowRight/Home/End keyboard navigation handler for a `role="tablist"`.
     *
     * @template {string} T
     * @param {Event} rawEvent
     * @param {Map<T, HTMLButtonElement>} buttons
     * @param {() => T} getActive
     * @param {(nextId: T) => void} onSelect
     */
    function handleTabBarKeydown(rawEvent, buttons, getActive, onSelect) {
      const event = /** @type {KeyboardEvent} */ (rawEvent);
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      const visibleTabs = [...buttons.entries()];
      const index = visibleTabs.findIndex(([id]) => id === getActive());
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
        onSelect(nextId);
        nextBtn.focus?.();
      }
    }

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
      handleTabBarKeydown(rawEvent, tabButtons, () => activeTab, selectTab);
    };
    const onResize = () => {
      positionPanel();
      if (!panel.hidden) {
        renderConveyorMeter(wideMeterView, conveyor.sample(), false);
      }
    };
    const onVisibilityChange = () => {
      conveyor.setHidden(doc.hidden === true);
    };
    const onBodyScroll = () => {
      if (deferredPopoverRefresh && !panel.hidden && isAtScrollTop(body)) {
        deferredPopoverRefresh = false;
        lastLiveRefreshAt = nowClock();
        if (activeTab === "github") {
          void loadGithubRequests({ silent: true });
        } else {
          minibrowser?.refresh();
        }
      }
    };

    for (const [id, tabBtn] of tabButtons.entries()) {
      tabBtn.addEventListener("click", () => selectTab(id));
    }
    tabBar.addEventListener("keydown", onTabBarKeydown);
    button.addEventListener("mouseenter", onMouseEnter);
    button.addEventListener("mouseleave", onMouseLeave);
    button.addEventListener("click", onButtonClick);
    openFullBtn.addEventListener("click", onOpenFullClick);
    body.addEventListener("scroll", onBodyScroll, { passive: true });
    win.addEventListener?.("resize", onResize);
    doc.addEventListener?.("visibilitychange", onVisibilityChange);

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
      stopCountdownTimer();
      cancelLiveRefreshTimer();
      closePanel();
      activeOverlayClose?.();
      activeOverlayClose = null;
      resetMeterHandoff(headerMeterView);
      resetMeterHandoff(wideMeterView);
      conveyor.dispose();
      unsubscribe();
      unbindLegendChips?.();
      unbindOfflineToggle?.();
      dismissal?.dispose();
      minibrowser?.dispose();
      minibrowser = null;
      button.removeEventListener("mouseenter", onMouseEnter);
      button.removeEventListener("mouseleave", onMouseLeave);
      button.removeEventListener("click", onButtonClick);
      body.removeEventListener("scroll", onBodyScroll);
      tabBar.removeEventListener("keydown", onTabBarKeydown);
      win.removeEventListener?.("resize", onResize);
      doc.removeEventListener?.("visibilitychange", onVisibilityChange);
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
      conveyor,
      panel,
      dispose,
    });
    if (!isolatedInstance) {
      hostBag().MetabrowserNetworkStatus = controller;
    }
    return controller;
  }

  hostBag().MetabrowserHealthStatus = Object.freeze({
    ACTIVITY_METER_CONFIG,
    NETWORK_STATUS_BADGE_LABELS,
    RECENT_RECOVERY_WINDOW_MS,
    resolveActivityIntervals,
    resolveActivityBarSliceMode,
    formatConnectivityCause,
    formatProbeSummary,
    formatNextProbeCountdown,
    describeRecentRecovery,
    describeHealth,
    scaleActivityBars,
    filterActivityBar,
    planActivityBarTicks,
    computePopoverStackCapacity,
    reconcileLiveBrickOrder,
    createActivityConveyor,
    formatActivitySummary,
    formatActivityBarTooltip,
    renderHealthTooltipHtml,
    renderGithubSummary,
    createHealthMonitor,
    mountNetworkStatusControl,
  });

  // Loaded in `shell-tools` after the first usable tree; mount automatically when
  // `#nav-network-btn` is present.
  if (typeof document !== "undefined") {
    mountNetworkStatusControl();
  }
})();
