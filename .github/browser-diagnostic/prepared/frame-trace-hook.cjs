// Disposable diagnostic extension, never loaded by the product.
const fs = require("node:fs");
const path = require("node:path");

const CANDIDATE = "9a462dbf8d2407302185bd78c51c0beaaee5361c";
const CONTROL = "86902f246ac4d6b2ca93155d17d38fd1f3d42bb6";
// Administrative evidence caps; reaching one invalidates attribution, not product speed.
const LIMITS = { rawBytes: 64 * 1024 * 1024, rawEvents: 250000, browserKb: 32768, pageEvents: 16384, stopMs: 10000, clockDriftUs: 1000 };
const CATEGORIES = ["devtools.timeline", "blink.user_timing", "latency", "cc"];

function readContext(options, filename = process.env.FRAME_TRACE_CONTEXT) {
  if (options.scenario) throw new Error("Frame diagnostic supports the unchanged startup capture only");
  if (!filename) throw new Error("FRAME_TRACE_CONTEXT must name the reviewed capture context JSON");
  const context = JSON.parse(fs.readFileSync(filename, "utf8"));
  const conditions = context.mode === "aa" ? ["candidate-a", "candidate-b"] : context.mode === "ab" ? ["control", "candidate"] : [];
  if (!conditions.includes(context.condition) || !Number.isInteger(context.pair) || context.pair < 1 || ![1, 2].includes(context.slot)) throw new Error("Invalid A/A or A/B condition, pair, or slot");
  const pending = JSON.parse(fs.readFileSync(context.pending, "utf8"));
  const label = `frame-trace-${CANDIDATE.slice(0, 12)}-${context.mode}-${context.condition}`;
  const product = context.mode === "ab" && context.condition === "control" ? CONTROL : CANDIDATE;
  const url = new URL(options.url);
  if (pending.commit !== product || pending.label !== label) throw new Error("Pending build or exact diagnostic label differs");
  if (!/^[a-f0-9]{64}$/.test(pending.artifact_sha256 || "") || pending.build_identity !== `wheel:sha256:${pending.artifact_sha256}`) throw new Error("Pending wheel identity is missing");
  if (!/^[a-f0-9]{64}$/.test(context.corpus_fingerprint || "") || pending.corpus_fingerprint_baseline !== context.corpus_fingerprint) throw new Error("Frozen corpus baseline differs");
  if (!/^[a-f0-9]{32}$/.test(pending.measurement_run_id || "") || url.searchParams.get("measurement_run_id") !== pending.measurement_run_id || url.origin !== pending.measurement_origin) throw new Error("URL does not match the pending measurement");
  for (const suffix of [".trace.jsonl", ".frame-trace.json"]) if (fs.existsSync(options.output + suffix)) throw new Error("Use a fresh output path; diagnostic evidence already exists");
  return { mode: context.mode, condition: context.condition, pair: context.pair, slot: context.slot, label, product_sha: product, wheel_sha256: pending.artifact_sha256, corpus_fingerprint: context.corpus_fingerprint, measurement_run_id: pending.measurement_run_id, attestation: "Diagnostic context only; wheel-byte and dependency attestation must be retained by launcher. Not a stock serve/record receipt" };
}

function observerSource(prefix, sentinel, cap) {
  return `(() => {
    if (window !== window.top) return;
    const entries = [];
    const receipts = [];
    let receiptsSeen = 0;
    const receipt = event => {
      if (!event.isTrusted || event.target?.id !== "metabrowser-performance-input-sentinel") return;
      receiptsSeen += 1;
      if (receipts.length < ${cap}) receipts.push({
        ordinal: receiptsSeen, name: event.type, timestamp_ms: event.timeStamp,
        received_ms: performance.now(), trusted: event.isTrusted,
        target_is_sentinel: true,
      });
    };
    document.addEventListener("click", receipt, true);
    let seen = 0;
    const retain = (batch, source) => {
      const observedAt = performance.now();
      for (const entry of batch) {
        seen += 1;
        if (entries.length < ${cap}) entries.push({
          name: entry.name, interactionId: entry.interactionId,
          startTime: entry.startTime, processingStart: entry.processingStart,
          processingEnd: entry.processingEnd, duration: entry.duration,
          target_is_sentinel: entry.target?.id === ${JSON.stringify(sentinel)},
          observed_at_ms: observedAt, observation_source: source,
        });
      }
    };
    const observer = new PerformanceObserver((list) => retain(list.getEntries(), "callback"));
    observer.observe({type: "event", buffered: true, durationThreshold: 16});
    const start = performance.mark(${JSON.stringify(prefix + "-start")}).startTime;
    window.__metabrowserFrameTrace = { collect() {
      retain(observer.takeRecords(), "drain");
      observer.disconnect();
      document.removeEventListener("click", receipt, true);
      const end = performance.mark(${JSON.stringify(prefix + "-end")}).startTime;
      const root = document.querySelector(".folder-overview-host");
      const tocs = Array.from(document.querySelectorAll(".kpress-toc"));
      const bounds = node => {
        if (!node) return null;
        const rect = node.getBoundingClientRect();
        return { width: rect.width, height: rect.height };
      };
      const container = toc => {
        for (let node = toc.parentElement; node; node = node.parentElement) {
          const style = getComputedStyle(node);
          if (style.containerName.split(" ").includes("kpress-doc")) {
            return { border_box: bounds(node), content_width: node.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight), font_px: parseFloat(style.fontSize) };
          }
        }
        return null;
      };
      const settled = {
        overview: bounds(root), root_font_px: parseFloat(getComputedStyle(document.documentElement).fontSize),
        overview_links: root?.querySelectorAll("a").length ?? 0,
        overview_file_marks: root?.querySelectorAll(".link-destination-icon.file-identity-icon").length ?? 0,
        overview_wrapped_marks: root?.querySelectorAll(".link-icon-and-label").length ?? 0,
        tocs: tocs.map(toc => ({ bounds: bounds(toc), container: container(toc), display: getComputedStyle(toc).display }))
      };
      return {settled, time_origin_ms: performance.timeOrigin, start_mark_ms: start, end_mark_ms: end,
        entries_seen: seen, entries_dropped: seen - entries.length, entries,
        receipts_seen: receiptsSeen, receipts_dropped: receiptsSeen - receipts.length, receipts};
    }};
  })();`;
}

function alignClock(markers, page, prefix, toleranceUs) {
  const selected = ["start", "end"].map((end) => {
    const values = markers.filter((entry) => entry.name === `${prefix}-${end}`);
    const unique = new Map(values.map((entry) => [`${entry.pid}:${entry.tid}:${entry.ts}`, entry]));
    return unique.size === 1 ? [...unique.values()][0] : null;
  });
  const [start, end] = selected;
  if (!start || !end || !page || !Number.isInteger(start.pid) || !Number.isInteger(start.tid) || start.pid !== end.pid || start.tid !== end.tid || end.ts < start.ts || !Number.isFinite(page.start_mark_ms) || !Number.isFinite(page.end_mark_ms)) return {status: "unavailable", reason: "Unique matching page user-timing marks were not retained"};
  const offsets = [start.ts - page.start_mark_ms * 1000, end.ts - page.end_mark_ms * 1000];
  const drift = Math.abs(offsets[1] - offsets[0]);
  if (page.end_mark_ms < page.start_mark_ms || !offsets.every(Number.isFinite) || drift > toleranceUs) return {status: "unavailable", reason: "Page/trace clock offsets disagree", offsets_us: offsets, drift_us: drift};
  return {status: "aligned", method: "Two matching page user-timing marks", trace_pid: start.pid, trace_tid: start.tid, offsets_us: offsets, offset_us: (offsets[0] + offsets[1]) / 2, drift_us: drift, tolerance_us: toleranceUs};
}

class FrameTrace {
  constructor(options, context, limits = LIMITS) {
    this.output = options.output;
    this.context = context;
    this.limits = limits;
    this.prefix = `mb-frame-${context.measurement_run_id}`;
    this.errors = [];
    this.markers = [];
    this.names = new Set();
    this.seen = 0;
    this.retained = 0;
    this.bytes = 0;
    this.bufferPeak = 0;
    this.started = false;
    this.endRequested = false;
    fs.mkdirSync(path.dirname(this.output), {recursive: true});
    this.sink = fs.createWriteStream(this.output + ".trace.jsonl", {flags: "wx"});
    this.sink.on("error", (error) => { this.errors.push(`raw_sink:${error.message}`); void this.stop(); });
    this.done = new Promise((resolve) => { this.resolveDone = resolve; });
  }

  retain(events) {
    this.seen += events.length;
    const lines = [];
    for (const event of events) {
      const line = JSON.stringify(event) + "\n";
      const size = Buffer.byteLength(line);
      if (this.retained >= this.limits.rawEvents || this.bytes + size > this.limits.rawBytes || this.errors.some((error) => error.startsWith("raw_sink:"))) {
        if (!this.errors.includes("raw_capture_cap")) this.errors.push("raw_capture_cap");
        void this.stop();
        continue;
      }
      this.bytes += size;
      this.retained += 1;
      lines.push(line);
      if (typeof event.name === "string") this.names.add(event.name);
      if (String(event.cat || "").split(",").includes("blink.user_timing") && [this.prefix + "-start", this.prefix + "-end"].includes(event.name) && Number.isFinite(event.ts)) {
        if (this.markers.length < 8) this.markers.push({name: event.name, ts: event.ts, pid: event.pid, tid: event.tid});
        else if (!this.errors.includes("clock_marker_cap")) this.errors.push("clock_marker_cap");
      }
    }
    // Total queued bytes cannot exceed rawBytes even when the sink is slower than CDP.
    if (lines.length && !this.sink.destroyed && !this.sink.writableEnded) this.sink.write(lines.join(""));
  }

  async start(session, evaluate, sentinel) {
    this.session = session;
    this.evaluate = evaluate;
    this.sentinel = sentinel;
    session.on("Tracing.dataCollected", ({value = []}) => this.retain(value));
    session.on("Tracing.tracingComplete", (event) => { this.completion = event; this.resolveDone(); });
    session.on("Tracing.bufferUsage", (event) => {
      const used = Number(event.percentFull ?? event.value ?? 0);
      if (Number.isFinite(used)) this.bufferPeak = Math.max(this.bufferPeak, used);
      if (used >= 1) { this.errors.push("browser_trace_buffer_full"); void this.stop(); }
    });
    try {
      this.browser = await session.send("Browser.getVersion");
      if (this.browser.product !== "Chrome/158.0.8127.88" || !process.env.DIAGNOSTIC_CHROME_REVISION || this.browser.revision !== process.env.DIAGNOSTIC_CHROME_REVISION) {
        throw new Error("Chrome revision differs from the calibrated interaction trace");
      }
      const result = await session.send("Tracing.getCategories");
      this.available = result.categories;
      // The pre-navigation list can be empty before renderer categories register.
      this.categories = CATEGORIES;
      await session.send("Tracing.start", {transferMode: "ReportEvents", bufferUsageReportingInterval: 1000, traceConfig: {recordMode: "recordUntilFull", traceBufferSizeInKb: this.limits.browserKb, includedCategories: this.categories, enableSampling: false}});
      this.started = true;
      await session.send("Page.addScriptToEvaluateOnNewDocument", {source: observerSource(this.prefix, sentinel, this.limits.pageEvents)});
    } catch (error) {
      this.errors.push(`start:${error.message}`);
      throw error;
    }
  }

  async stop() {
    if (!this.started || this.endRequested) return;
    this.endRequested = true;
    try { await this.session.send("Tracing.end"); }
    catch (error) { this.errors.push(`stop:${error.message}`); this.resolveDone(); }
  }

  finish(payload) {
    if (!this.finishing) this.finishing = this.finishOnce(payload);
    return this.finishing;
  }

  async captureSentinelIdentity() {
    try {
      await this.session.send("DOM.enable");
      const { root } = await this.session.send("DOM.getDocument", { depth: 0 });
      const { nodeId } = await this.session.send("DOM.querySelector", { nodeId: root.nodeId, selector: "#" + this.sentinel });
      const { node } = await this.session.send("DOM.describeNode", { nodeId });
      const { frameTree } = await this.session.send("Page.getFrameTree");
      if (!Number.isInteger(node.backendNodeId) || node.backendNodeId <= 0 || !frameTree?.frame?.id) throw new Error("Sentinel node or top frame is missing");
      this.sentinelTarget = { backendNodeId: node.backendNodeId, frameId: frameTree.frame.id };
    } catch (error) { this.errors.push(`sentinel_identity:${error.message}`); }
  }

  async finishOnce(payload) {
    let page = null;
    try { page = await this.evaluate(this.session, "window.__metabrowserFrameTrace.collect()"); }
    catch (error) { this.errors.push(`page_collection:${error.message}`); }
    if (page?.entries_dropped) this.errors.push("page_event_cap");
    if (page?.receipts_dropped) this.errors.push("receipt_cap");
    if (payload && !this.sentinelTarget) this.errors.push("sentinel_identity_unavailable");
    if (payload && (!Number.isFinite(payload.diagnostic_snapshot?.started_ms) || !Number.isFinite(payload.diagnostic_snapshot?.finished_ms) || payload.diagnostic_snapshot.finished_ms < payload.diagnostic_snapshot.started_ms)) this.errors.push("profile_snapshot_window_unavailable");
    if (page && payload && (!Number.isFinite(payload.time_origin_epoch_ms) || Math.abs(page.time_origin_ms - payload.time_origin_epoch_ms) > 1)) this.errors.push("page_time_origin_differs");
    if (!payload) this.errors.push("standard_profile_unavailable");
    else if (payload.measurement_run_id !== this.context.measurement_run_id) this.errors.push("profile_nonce_differs");
    await this.stop();
    let timeout;
    if (this.started) await Promise.race([this.done, new Promise((resolve) => { timeout = setTimeout(() => { this.errors.push("trace_completion_timeout"); resolve(); }, this.limits.stopMs); })]);
    clearTimeout(timeout);
    if (this.completion?.dataLossOccurred !== false) this.errors.push(this.completion?.dataLossOccurred ? "protocol_trace_data_loss" : "protocol_trace_loss_unknown");
    await new Promise((resolve) => {
      if (this.sink.destroyed) { resolve(); return; }
      this.sink.once("error", resolve);
      this.sink.end(resolve);
    });
    if (this.sink.errored) this.errors.push(`raw_sink:${this.sink.errored.message}`);
    const alignment = alignClock(this.markers, page, this.prefix, this.limits.clockDriftUs);
    if (alignment.status !== "aligned") this.errors.push("clock_alignment_unavailable");
    if (!["EventTiming", "EventProcessing"].every(name => this.names.has(name))) this.errors.push("native_event_timing_unavailable");
    const fields = ["measurement_run_id", "time_origin_epoch_ms", "profile_started_at_ms", "long_task_window_ms", "window_ms", "interaction_inputs", "interaction_input_first_ms", "interaction_input_last_ms", "interactions", "interaction_percentile_scope", "interaction_samples_retained", "interaction_p95_ms", "interaction_max_ms"];
    const report = {
      schema: "metabrowser-frame-diagnostic/v1", diagnostic_only: true,
      context: this.context, limits: this.limits,
      browser_version: this.browser ?? null, driver: {node: process.version, platform: process.platform, arch: process.arch},
      status: this.errors.length ? "incomplete" : "retained",
      limitations: ["Tracing and extra observation can perturb frame scheduling", "Event Timing duration is rounded; its residual is not an independent presentation timestamp", "No release verdict or general no-regression inference"],
      invalid_reasons: [...new Set(this.errors)],
      trace: {path: path.basename(this.output) + ".trace.jsonl", events_seen: this.seen, events_retained: this.retained, events_dropped: this.seen - this.retained, bytes_retained: this.bytes, buffer_peak: this.bufferPeak, completion: this.completion ?? null, requested_categories: CATEGORIES, categories: this.categories ?? [], available_categories: this.available ?? [], event_names: [...this.names].sort()},
      clock_alignment: alignment,
      presentation_marker: {status: "unavailable", reason: "No Chrome-version-specific compositor frame-flow join is available in legacy JSON; use the native event's explicit endpoint classification"},
      page, target: this.sentinelTarget ?? null, standard_profile: payload ? {
        ...Object.fromEntries(fields.map((key) => [key, payload[key]])),
        profile_snapshot_started_ms: payload.diagnostic_snapshot?.started_ms,
        profile_snapshot_finished_ms: payload.diagnostic_snapshot?.finished_ms,
      } : null,
    };
    const target = this.output + ".frame-trace.json";
    const temporary = target + ".partial";
    await fs.promises.writeFile(temporary, JSON.stringify(report, null, 2) + "\n");
    await fs.promises.rename(temporary, target);
    return report;
  }
}

module.exports = {CANDIDATE, CONTROL, LIMITS, CATEGORIES, readContext, observerSource, alignClock, FrameTrace};
