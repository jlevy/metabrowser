#!/usr/bin/env node
// Standalone capability calibration. Never loaded by the product or release gate.
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const crypto = require("node:crypto");
const { spawn } = require("node:child_process");

const LIMITS = Object.freeze({
	wallMs: 60000,
	commandMs: 10000,
	startupMs: 20000,
	stopMs: 10000,
	rawBytes: 64 * 1024 * 1024,
	rawEvents: 250000,
	browserKb: 32768,
	clockDriftUs: 1000,
	pageEvents: 512,
});
const CATEGORIES = [
	"latency",
	"devtools.timeline",
	"blink.user_timing",
	"toplevel",
	"input",
	"cc",
	"viz",
	"gpu",
	"disabled-by-default-devtools.timeline",
	"disabled-by-default-devtools.timeline.frame",
];
const CONDITIONS = [
	"no-change",
	"change",
	"no-change",
	"change",
	"no-change",
	"change",
	"no-change",
	"change",
];
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const digest = (file) =>
	crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const sameTrack = (a, b) => a.pid === b.pid && a.tid === b.tid;
const coordinate = (e) => `${e.pid}:${e.tid}:${e.ts}`;
const near = (a, b, tolerance) =>
	Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) <= tolerance;

function publish(file, value) {
	const staging = `${file}.partial`;
	fs.writeFileSync(staging, `${JSON.stringify(value, null, 2)}\n`, {
		flag: "wx",
	});
	fs.renameSync(staging, file);
}

/** Require two page marks on the same renderer thread; no wall-clock join. */
function alignClock(events, page, prefix) {
	const marks = ["start", "end"].map((part) => {
		const matches = events.filter(
			(e) =>
				e.name === `${prefix}-${part}` &&
				String(e.cat).split(",").includes("blink.user_timing") &&
				Number.isFinite(e.ts),
		);
		const unique = [
			...new Map(matches.map((e) => [coordinate(e), e])).values(),
		];
		return unique.length === 1 ? unique[0] : null;
	});
	const [start, end] = marks;
	if (
		!start ||
		!end ||
		!page ||
		!sameTrack(start, end) ||
		end.ts < start.ts ||
		!Number.isFinite(page.startMark) ||
		!Number.isFinite(page.endMark) ||
		page.endMark < page.startMark
	) {
		return {
			status: "unavailable",
			reason: "unique ordered same-thread clock marks missing",
		};
	}
	const offsets = [
		start.ts - page.startMark * 1000,
		end.ts - page.endMark * 1000,
	];
	const drift = Math.abs(offsets[0] - offsets[1]);
	return {
		status: drift <= LIMITS.clockDriftUs ? "aligned" : "unavailable",
		pid: start.pid,
		tid: start.tid,
		offsetsUs: offsets,
		driftUs: drift,
		offsetUs: (offsets[0] + offsets[1]) / 2,
		toleranceUs: LIMITS.clockDriftUs,
	};
}

function scopedId(e) {
	if (e.id2?.global !== undefined) return `global:${e.id2.global}`;
	if (e.id2?.local !== undefined) return `local:${e.pid}:${e.id2.local}`;
	if (e.id !== undefined) return `legacy:${e.pid}:${e.scope ?? ""}:${e.id}`;
	return null;
}

/** Recover native slices without pairing anonymous endpoints by proximity. */
function slices(events) {
	const result = [];
	const async = new Map();
	const stacks = new Map();
	// Chrome emits retroactive timing events. Preserve emission order for B/E nesting.
	for (const e of events) {
		if (e.ph === "X" && Number.isFinite(e.dur))
			result.push({ ...e, end: e.ts + e.dur });
		if (e.ph === "b" && scopedId(e) !== null) {
			const key = `${e.cat}:${e.name}:${scopedId(e)}`;
			const list = async.get(key) || [];
			list.push(e);
			async.set(key, list);
		} else if (e.ph === "e" && scopedId(e) !== null) {
			const key = `${e.cat}:${e.name}:${scopedId(e)}`;
			const begin = async.get(key)?.pop();
			if (begin && e.ts >= begin.ts) result.push({ ...begin, end: e.ts });
		} else if (e.ph === "B") {
			const key = `${e.pid}:${e.tid}`;
			const list = stacks.get(key) || [];
			list.push(e);
			stacks.set(key, list);
		} else if (e.ph === "E") {
			const begin = stacks.get(`${e.pid}:${e.tid}`)?.pop();
			if (begin && e.ts >= begin.ts) result.push({ ...begin, end: e.ts });
		}
	}
	return result;
}

/** Flow IDs may be separate s/t/f rows at the exact native marker coordinate. */
function flowIndex(events) {
	const index = new Map();
	for (const e of events) {
		if (!["s", "t", "f"].includes(e.ph)) continue;
		const id = scopedId(e);
		if (id === null) continue;
		const key = coordinate(e);
		const set = index.get(key) || new Set();
		set.add(id);
		index.set(key, set);
	}
	return (e) => [...(index.get(coordinate(e)) || [])];
}

/** Validate exported relationships; absence or ambiguity is a capability limit. */
function analyze(events, page, metadata) {
	const clock = alignClock(events, page, metadata.prefix);
	const named = (name) => events.filter((e) => e.name === name);
	const native = slices(events);
	const groups = native.filter((e) => e.name === "EventsInAnimationFrame");
	const processing = native.filter((e) => e.name === "EventProcessing");
	const timing = native.filter((e) => e.name === "EventTiming");
	const flowIds = flowIndex(events);
	const endpoints = events.filter(
		(e) =>
			["EventPresentation", "EventFallbackTime"].includes(e.name) &&
			!["s", "t", "f"].includes(e.ph),
	);
	const groupReports = groups.map((group) => {
		const ids = flowIds(group);
		const linked = endpoints.filter(
			(e) => sameTrack(e, group) && flowIds(e).some((id) => ids.includes(id)),
		);
		return {
			pid: group.pid,
			tid: group.tid,
			ts: group.ts,
			end: group.end,
			flowIds: ids,
			presentation: linked
				.filter((e) => e.name === "EventPresentation")
				.map((e) => ({ ts: e.ts, flowIds: flowIds(e) })),
			fallback: linked
				.filter((e) => e.name === "EventFallbackTime")
				.map((e) => ({ ts: e.ts, flowIds: flowIds(e) })),
		};
	});
	const clicks = (page?.inputs || []).filter((e) => e.type === "click");
	const clickReports = clicks.map((input) => {
		const record = {
			sequence: input.sequence,
			condition: input.condition,
			trusted: input.trusted,
			status: "unavailable",
		};
		if (clock.status !== "aligned") return record;
		const backendId = metadata.targets?.[input.condition]?.backendNodeId;
		const matches = timing.filter((e) => {
			const d = e.args?.data;
			return (
				e.pid === clock.pid &&
				d?.type === "click" &&
				d.nodeId === backendId &&
				d.frame === metadata.frameId &&
				near(d.timeStamp, input.timeStamp, 1) &&
				near(e.ts, clock.offsetUs + d.timeStamp * 1000, LIMITS.clockDriftUs)
			);
		});
		record.nativeMatches = matches.length;
		if (matches.length !== 1) return record;
		const event = matches[0];
		const d = event.args.data;
		// Legacy data.timeStamp and native ts derive from the same creation timestamp.
		const nativeOrigin = event.ts - d.timeStamp * 1000;
		record.native = {
			ts: event.ts,
			end: event.end,
			durationMs: d.duration,
			interactionId: d.interactionId,
			nodeId: d.nodeId,
			frame: d.frame,
			processingStart: d.processingStart,
			processingEnd: d.processingEnd,
			timeStamp: d.timeStamp,
			originOffsetUs: nativeOrigin,
		};
		if (!near((event.end - event.ts) / 1000, d.duration, 0.002)) {
			record.reason = "native duration does not reproduce native endpoint";
			return record;
		}
		const processes = processing.filter(
			(e) =>
				e.pid === event.pid &&
				near(e.ts, nativeOrigin + d.processingStart * 1000, 2) &&
				near(e.end, nativeOrigin + d.processingEnd * 1000, 2),
		);
		record.processingMatches = processes.length;
		if (processes.length !== 1) return record;
		const p = processes[0];
		const containing = groupReports.filter(
			(g) => sameTrack(g, p) && p.ts >= g.ts - 2 && p.end <= g.end + 2,
		);
		record.groupMatches = containing.length;
		if (containing.length !== 1) return record;
		const group = containing[0];
		record.group = group;
		record.processingArgs = p.args || {};
		if (group.presentation.length > 1 || group.fallback.length > 1) {
			record.reason = "ambiguous endpoint for native same-frame group";
			return record;
		}
		if (group.fallback.length) {
			// Chromium emits the first fallback in a group; this is not every event's fallback.
			record.status = "same-frame-group-with-fallback";
			record.endpointEqualsGroupFallback = near(
				event.end,
				group.fallback[0].ts,
				2,
			);
		} else if (
			group.presentation.length === 1 &&
			near(event.end, group.presentation[0].ts, 2)
		) {
			record.status = "same-frame-presentation-feedback";
		} else {
			record.reason =
				"no exact event endpoint and same-flow presentation association";
		}
		return record;
	});
	const missing = [...metadata.errors];
	if (metadata.completion?.dataLossOccurred !== false)
		missing.push("trace-loss-not-explicitly-false");
	if (clock.status !== "aligned") missing.push("clock-unavailable");
	if (!metadata.categories?.includes("latency"))
		missing.push("latency-category-unavailable");
	if (page?.dropped) missing.push("page-capture-cap");
	if (
		clicks.length !== CONDITIONS.length ||
		clicks.some(
			(c, i) =>
				c.condition !== CONDITIONS[i] || c.sequence !== i + 1 || !c.trusted,
		)
	)
		missing.push("trusted-click-sequence-differs");
	const counts = Object.fromEntries(
		[
			"EventTiming",
			"EventProcessing",
			"EventsInAnimationFrame",
			"EventPresentation",
			"EventFallbackTime",
			"Responsiveness.Renderer.UserInteraction",
			"PipelineReporter",
		].map((name) => [name, named(name).length]),
	);
	const identities =
		clock.status === "aligned" &&
		clickReports.every((c) => c.nativeMatches === 1);
	const mapped = clickReports.some(
		(c) => c.status === "same-frame-presentation-feedback",
	);
	const allGroupsMapped =
		clickReports.length === CONDITIONS.length &&
		clickReports.every((c) => c.status !== "unavailable");
	return {
		schema: "metabrowser-frame-capability/v1",
		capabilityOnly: true,
		releaseVerdict: null,
		sourceSemanticStatus: "requires-installed-revision-review",
		captureStatus: missing.length ? "incomplete" : "complete",
		invalidReasons: [...new Set(missing)],
		capability: missing.length
			? "unavailable"
			: mapped && identities && allGroupsMapped
				? "presentation-flow-observed"
				: "partial",
		clock,
		nativeCounts: counts,
		groups: groupReports,
		clicks: clickReports,
		flowCoverage: {
			total: clickReports.length,
			mapped: clickReports.filter((c) => c.status !== "unavailable").length,
		},
		nativeEventIdentity: identities
			? "all-clicks-unique"
			: "partial-or-unavailable",
		fallbackObservation: counts.EventFallbackTime
			? "observed-separately"
			: "not-observed-in-this-capture",
		caveats: [
			"Browser feedback is not proof of physical display presentation.",
			"A group fallback marker does not identify every event in that group as fallback.",
			"Exact installed Chromium revision must be checked against the cited source before causal use.",
			"Quantized PerformanceEventTiming durations are not frame counts; no percentile comparison is made.",
		],
	};
}

function pageHtml(prefix) {
	return `<!doctype html><meta charset="utf-8"><title>Trace capability calibration</title>
<style>body{font:16px sans-serif;margin:40px;background:white}.target{display:inline-block;width:240px;height:60px;margin:0 30px 30px 0;user-select:none}#patch{width:600px;height:300px;background:rgb(40,80,160)}</style>
<div class="target" id="no-change">Click without a DOM change</div><div class="target" id="change">Click with a visible color change</div><div id="patch"></div>
<script>
(() => {
  const prefix = ${JSON.stringify(prefix)};
  const cap = ${LIMITS.pageEvents};
  const inputs = [], entries = [], marks = [], changes = [], visibility = [];
  let dropped = 0, current = null, color = false;
  const keep = (array, value) => array.length < cap ? array.push(value) : dropped++;
  const mark = (name) => { const time = performance.mark(name).startTime; keep(marks, {name, time}); return time; };
  const retain = (list) => list.forEach((e) => keep(entries, {name:e.name, startTime:e.startTime,
    processingStart:e.processingStart, processingEnd:e.processingEnd, duration:e.duration,
    interactionId:e.interactionId, target:e.target?.id ?? null}));
  const observer = new PerformanceObserver((list) => retain(list.getEntries()));
  observer.observe({type:'event', buffered:true, durationThreshold:16});
  const startMark = mark(prefix + '-start');
  for (const type of ['pointerdown', 'pointerup', 'click']) document.addEventListener(type, (event) => {
    if (!current || event.target.id !== current.condition) return;
    const now = mark(prefix + '-' + current.sequence + '-' + type);
    keep(inputs, {...current, type, trusted:event.isTrusted, timeStamp:event.timeStamp,
      now, target:event.target.id, pointerId:event.pointerId});
    if (type === 'click' && current.condition === 'change') {
      color = !color;
      document.getElementById('patch').style.backgroundColor = color ? 'rgb(180,40,60)' : 'rgb(40,80,160)';
      keep(changes, {...current, color, now:performance.now()});
    }
  });
  document.addEventListener('visibilitychange', () => keep(visibility, {state:document.visibilityState, now:performance.now()}));
  window.calibration = {
    arm(sequence, condition) { current = {sequence, condition}; mark(prefix + '-' + sequence + '-armed'); },
    collect() { retain(observer.takeRecords()); observer.disconnect();
      const endMark = mark(prefix + '-end');
      return {timeOrigin:performance.timeOrigin, startMark, endMark, inputs, entries, marks,
        changes, dropped, visibility, finalVisibility:document.visibilityState}; }
  };
})();
</script>`;
}

class Session {
	constructor(url) {
		this.socket = new WebSocket(url);
		this.listeners = new Map();
		this.pending = new Map();
		this.id = 0;
		this.ready = new Promise((resolve, reject) => {
			const timer = setTimeout(
				() => reject(new Error("CDP socket open timeout")),
				LIMITS.commandMs,
			);
			this.socket.addEventListener(
				"open",
				() => {
					clearTimeout(timer);
					resolve();
				},
				{ once: true },
			);
			this.socket.addEventListener(
				"error",
				() => {
					clearTimeout(timer);
					reject(new Error("CDP socket error"));
				},
				{ once: true },
			);
		});
		this.socket.addEventListener("message", (event) => {
			const message = JSON.parse(String(event.data));
			if (!message.id) {
				for (const fn of this.listeners.get(message.method) || [])
					fn(message.params || {});
				return;
			}
			const call = this.pending.get(message.id);
			if (!call) return;
			this.pending.delete(message.id);
			clearTimeout(call.timer);
			if (message.error)
				call.reject(new Error(`${call.method}: ${message.error.message}`));
			else call.resolve(message.result || {});
		});
		this.socket.addEventListener("close", () => {
			for (const call of this.pending.values()) {
				clearTimeout(call.timer);
				call.reject(new Error("CDP closed"));
			}
			this.pending.clear();
		});
	}
	on(name, fn) {
		this.listeners.set(name, [...(this.listeners.get(name) || []), fn]);
	}
	async send(method, params = {}) {
		await this.ready;
		const id = ++this.id;
		const result = new Promise((resolve, reject) => {
			const timer = setTimeout(() => {
				this.pending.delete(id);
				reject(new Error(`${method}: timed out`));
			}, LIMITS.commandMs);
			this.pending.set(id, { method, timer, resolve, reject });
		});
		this.socket.send(JSON.stringify({ id, method, params }));
		return result;
	}
	close() {
		this.socket.close();
	}
}

async function evaluate(session, expression) {
	const r = await session.send("Runtime.evaluate", {
		expression,
		returnByValue: true,
		awaitPromise: true,
	});
	if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
	return r.result?.value;
}

/** One Linux browser, fixed inputs, capped trace. No product workload or A/B pair. */
async function capture(options) {
	if (process.platform !== "linux")
		throw new Error(
			"Live capture is Linux-only; local checks must use the synthetic test.",
		);
	if (!process.env.DISPLAY)
		throw new Error("Headed calibration requires DISPLAY (use xvfb-run).");
	const out = path.resolve(options.out);
	fs.mkdirSync(out); // Fresh evidence only: never overwrite a previous calibration.
	const prefix = `mb-capability-${crypto.randomUUID()}`;
	const helper = path.resolve(
		options.repo,
		"explorations/performance-loop/capture-browser.js",
	);
	const { dispatchTrustedClickAtPoint } = require(helper);
	const metadata = {
		prefix,
		errors: [],
		categories: [],
		targets: {},
		limits: LIMITS,
		node: process.version,
		platform: process.platform,
		expectedBrowser: options.expectedBrowser,
		helperSha256: digest(helper),
		scriptSha256: digest(__filename),
		protocolSha256: digest(path.join(__dirname, "PROTOCOL.md")),
		requestedCategories: CATEGORIES,
		conditions: CONDITIONS,
		mode: "headed",
		startedAt: new Date().toISOString(),
	};
	let page = null,
		session = null,
		chrome = null,
		traceStarted = false,
		sink = null;
	let rawBytes = 0,
		rawSeen = 0,
		rawEvents = [];
	let wall,
		expired = false;
	const profile = path.join(out, "chrome-profile");
	fs.mkdirSync(profile);
	const server = http.createServer((_request, response) => {
		response.writeHead(200, {
			"Content-Type": "text/html",
			"Cache-Control": "no-store",
		});
		response.end(pageHtml(prefix));
	});
	let fatal = null;
	const deadline = new Promise((_, reject) => {
		wall = setTimeout(() => {
			expired = true;
			session?.close();
			chrome?.kill("SIGKILL");
			reject(new Error("60-second capability wall bound reached"));
		}, LIMITS.wallMs);
	});
	const run = async () => {
		await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
		chrome = spawn(
			options.chrome,
			[
				`--user-data-dir=${profile}`,
				"--remote-debugging-port=0",
				"--no-first-run",
				"--no-default-browser-check",
				"--disable-background-networking",
				"--disable-component-update",
				"--disable-sync",
				"--window-size=1600,900",
				"about:blank",
			],
			{ stdio: ["ignore", "ignore", "pipe"] },
		);
		metadata.chromeStderrTail = "";
		chrome.stderr.on("data", (chunk) => {
			metadata.chromeStderrTail = (
				metadata.chromeStderrTail + String(chunk)
			).slice(-32000);
		});
		let launchError = null;
		chrome.on("error", (error) => {
			launchError = error;
		});
		const deadlineAt = Date.now() + LIMITS.startupMs;
		const activePort = path.join(profile, "DevToolsActivePort");
		while (!fs.existsSync(activePort)) {
			if (launchError) throw launchError;
			if (chrome.exitCode !== null || Date.now() >= deadlineAt)
				throw new Error("Chrome did not publish DevToolsActivePort");
			await sleep(50);
		}
		const port = fs.readFileSync(activePort, "utf8").split("\n")[0];
		const targets = await (
			await fetch(`http://127.0.0.1:${port}/json/list`, {
				signal: AbortSignal.timeout(LIMITS.commandMs),
			})
		).json();
		const target = targets.find((t) => t.type === "page");
		if (!target) throw new Error("Chrome page target missing");
		session = new Session(target.webSocketDebuggerUrl);
		metadata.browser = await session.send("Browser.getVersion");
		if (metadata.browser.product !== options.expectedBrowser)
			throw new Error(`Browser pin mismatch: ${metadata.browser.product}`);
		await session.send("Page.enable");
		await session.send("Runtime.enable");
		await session.send("DOM.enable");
		await session.send("Page.bringToFront");
		metadata.availableCategories = (
			await session.send("Tracing.getCategories")
		).categories;
		metadata.categories = CATEGORIES.filter((c) =>
			metadata.availableCategories.includes(c),
		);
		for (const required of [
			"latency",
			"devtools.timeline",
			"blink.user_timing",
		]) {
			if (!metadata.categories.includes(required))
				throw new Error(`Required trace category missing: ${required}`);
		}
		sink = fs.createWriteStream(path.join(out, "trace.jsonl"), { flags: "wx" });
		sink.on("error", (e) => metadata.errors.push(`trace-write:${e.message}`));
		let finish;
		const completed = new Promise((resolve) => {
			finish = resolve;
		});
		session.on("Tracing.tracingComplete", (event) => {
			metadata.completion = event;
			finish();
		});
		session.on("Tracing.bufferUsage", (event) => {
			metadata.bufferPeak = Math.max(
				metadata.bufferPeak || 0,
				event.percentFull ?? event.value ?? 0,
			);
		});
		session.on("Tracing.dataCollected", ({ value = [] }) => {
			rawSeen += value.length;
			for (const event of value) {
				const line = `${JSON.stringify(event)}\n`;
				const bytes = Buffer.byteLength(line);
				if (
					rawEvents.length >= LIMITS.rawEvents ||
					rawBytes + bytes > LIMITS.rawBytes
				) {
					if (!metadata.errors.includes("raw-capture-cap"))
						metadata.errors.push("raw-capture-cap");
					continue;
				}
				rawBytes += bytes;
				rawEvents.push(event);
				if (!sink.destroyed) sink.write(line);
			}
		});
		await session.send("Tracing.start", {
			transferMode: "ReportEvents",
			bufferUsageReportingInterval: 1000,
			traceConfig: {
				recordMode: "recordUntilFull",
				traceBufferSizeInKb: LIMITS.browserKb,
				includedCategories: metadata.categories,
				enableSampling: false,
			},
		});
		traceStarted = true;
		const url = `http://127.0.0.1:${server.address().port}/`;
		await session.send("Page.navigate", { url });
		const readyBy = Date.now() + LIMITS.commandMs;
		while (!(await evaluate(session, "Boolean(window.calibration)"))) {
			if (Date.now() > readyBy)
				throw new Error("Synthetic page did not initialize");
			await sleep(50);
		}
		await sleep(500);
		metadata.frameId = (
			await session.send("Page.getFrameTree")
		).frameTree.frame.id;
		const document = await session.send("DOM.getDocument");
		for (const condition of ["no-change", "change"]) {
			const { nodeId } = await session.send("DOM.querySelector", {
				nodeId: document.root.nodeId,
				selector: `#${condition}`,
			});
			const { node } = await session.send("DOM.describeNode", { nodeId });
			metadata.targets[condition] = {
				nodeId,
				backendNodeId: node.backendNodeId,
				point: await evaluate(
					session,
					`(() => {const r=document.getElementById(${JSON.stringify(condition)}).getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`,
				),
			};
		}
		for (let index = 0; index < CONDITIONS.length; index++) {
			const condition = CONDITIONS[index];
			await evaluate(
				session,
				`window.calibration.arm(${index + 1},${JSON.stringify(condition)})`,
			);
			await dispatchTrustedClickAtPoint(
				session,
				metadata.targets[condition].point,
			);
			await sleep(600);
		}
		await sleep(500);
		page = await evaluate(session, "window.calibration.collect()");
		if (
			page.finalVisibility !== "visible" ||
			page.visibility.some((v) => v.state !== "visible")
		)
			metadata.errors.push("page-not-continuously-visible");
		if (page.changes.length !== 4)
			metadata.errors.push("visible-change-sequence-differs");
		await session.send("Tracing.end");
		traceStarted = false;
		let stopTimer;
		try {
			await Promise.race([
				completed,
				new Promise((_, reject) => {
					stopTimer = setTimeout(
						() => reject(new Error("Trace completion timeout")),
						LIMITS.stopMs,
					);
				}),
			]);
		} finally {
			clearTimeout(stopTimer);
		}
	};
	try {
		await Promise.race([run(), deadline]);
	} catch (error) {
		fatal = error;
		metadata.errors.push(String(error.stack || error));
	} finally {
		clearTimeout(wall);
		if (traceStarted && session && !expired) {
			try {
				await session.send("Tracing.end");
			} catch (error) {
				metadata.errors.push(`abort-trace:${error.message}`);
			}
		}
		session?.close();
		if (chrome && chrome.exitCode === null && chrome.pid) {
			chrome.kill("SIGTERM");
			await Promise.race([
				new Promise((resolve) => chrome.once("exit", resolve)),
				sleep(1500),
			]);
			if (chrome.exitCode === null) chrome.kill("SIGKILL");
		}
		server.closeAllConnections();
		await new Promise((resolve) => server.close(resolve));
		if (sink && !sink.destroyed)
			await new Promise((resolve) => {
				sink.once("error", resolve);
				sink.end(resolve);
			});
		metadata.raw = {
			eventsSeen: rawSeen,
			eventsRetained: rawEvents.length,
			eventsDropped: rawSeen - rawEvents.length,
			bytesRetained: rawBytes,
		};
		if (metadata.bufferPeak >= 1) metadata.errors.push("browser-buffer-full");
		metadata.finishedAt = new Date().toISOString();
		publish(path.join(out, "page.json"), page);
		publish(path.join(out, "metadata.json"), metadata);
		publish(
			path.join(out, "analysis.json"),
			analyze(rawEvents, page, metadata),
		);
		// Only the fresh profile this invocation created is disposable.
		fs.rmSync(profile, { recursive: true, force: true });
	}
	if (fatal) throw fatal;
	return {
		output: out,
		capture: metadata.errors.length ? "incomplete" : "retained",
	};
}

function parseArgs(args) {
	const accepted = new Set([
		"--repo",
		"--out",
		"--chrome",
		"--expected-browser",
	]);
	const values = {};
	for (let i = 0; i < args.length; i += 2) {
		if (!accepted.has(args[i]) || !args[i + 1])
			throw new Error(
				"Usage: capability.cjs --repo REPO --out NEW_DIR --chrome EXECUTABLE --expected-browser Chrome/158.0.8127.36",
			);
		if (values[args[i]]) throw new Error(`Duplicate argument ${args[i]}`);
		values[args[i]] = args[i + 1];
	}
	for (const key of accepted)
		if (!values[key]) throw new Error(`Missing ${key}`);
	if (!/^Chrome\/158\.\d+\.\d+\.\d+$/.test(values["--expected-browser"]))
		throw new Error("This calibration requires an explicit Chrome 158 pin");
	return {
		repo: values["--repo"],
		out: values["--out"],
		chrome: values["--chrome"],
		expectedBrowser: values["--expected-browser"],
	};
}

module.exports = {
	LIMITS,
	CONDITIONS,
	alignClock,
	scopedId,
	slices,
	flowIndex,
	analyze,
	pageHtml,
	parseArgs,
};
if (require.main === module)
	capture(parseArgs(process.argv.slice(2)))
		.then((r) => {
			process.stdout.write(`${JSON.stringify(r)}\n`);
		})
		.catch((error) => {
			process.stderr.write(`${error.stack || error}\n`);
			process.exitCode = 1;
		});
