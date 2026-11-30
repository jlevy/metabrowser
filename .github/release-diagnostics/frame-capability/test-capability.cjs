const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const {
	CONDITIONS,
	alignClock,
	analyze,
	slices,
	scopedId,
	parseArgs,
	pageHtml,
} = require("./capability.cjs");

function fixture() {
	const prefix = "calibration";
	const origin = 1_000_000;
	const events = [
		{
			name: `${prefix}-start`,
			cat: "blink.user_timing",
			ph: "I",
			pid: 1,
			tid: 2,
			ts: origin,
		},
		{
			name: `${prefix}-end`,
			cat: "blink.user_timing",
			ph: "I",
			pid: 1,
			tid: 2,
			ts: origin + 6_000_000,
		},
	];
	const page = { startMark: 0, endMark: 6000, inputs: [], dropped: 0 };
	const metadata = {
		prefix,
		errors: [],
		categories: ["latency"],
		completion: { dataLossOccurred: false },
		targets: {
			"no-change": { backendNodeId: 8 },
			change: { backendNodeId: 9 },
		},
		frameId: "frame-1",
	};
	CONDITIONS.forEach((condition, index) => {
		const timeStamp = 100 + index * 600;
		const ts = origin + timeStamp * 1000;
		const processingStart = timeStamp + 2,
			processingEnd = timeStamp + 3;
		const fallback = condition === "no-change";
		const duration = fallback ? 4 : 8;
		page.inputs.push({
			sequence: index + 1,
			condition,
			trusted: true,
			type: "click",
			timeStamp,
		});
		events.push(
			{
				name: "EventTiming",
				cat: "devtools.timeline",
				ph: "b",
				pid: 1,
				tid: 2,
				ts,
				id2: { local: `event-${index}` },
				args: {
					data: {
						type: "click",
						nodeId: condition === "change" ? 9 : 8,
						frame: "frame-1",
						timeStamp,
						processingStart,
						processingEnd,
						duration,
						interactionId: index + 1,
					},
				},
			},
			{
				name: "EventTiming",
				cat: "devtools.timeline",
				ph: "e",
				pid: 1,
				tid: 2,
				ts: ts + duration * 1000,
				id2: { local: `event-${index}` },
			},
			{
				name: "EventsInAnimationFrame",
				cat: "latency",
				ph: "X",
				pid: 1,
				tid: 77,
				ts: ts + 2000,
				dur: 2000,
			},
			{
				name: "EventProcessing",
				cat: "latency",
				ph: "X",
				pid: 1,
				tid: 77,
				ts: ts + 2000,
				dur: 1000,
				args: {
					event_timing: {
						type: "click",
						node_id: condition === "change" ? 9 : 8,
						frame: "frame-1",
					},
				},
			},
			{
				name: "flow",
				cat: "latency",
				ph: "s",
				pid: 1,
				tid: 77,
				ts: ts + 2000,
				id2: { local: `frame-${index}` },
			},
			{
				name: fallback ? "EventFallbackTime" : "EventPresentation",
				cat: "latency",
				ph: "I",
				pid: 1,
				tid: 77,
				ts: ts + duration * 1000,
			},
			{
				name: "flow",
				cat: "latency",
				ph: "f",
				pid: 1,
				tid: 77,
				ts: ts + duration * 1000,
				id2: { local: `frame-${index}` },
			},
		);
	});
	return { events, page, metadata };
}

test("maps exact native event identities and frame flow while preserving fallback", () => {
	const f = fixture();
	const result = analyze(f.events, f.page, f.metadata);
	assert.equal(result.captureStatus, "complete");
	assert.equal(result.capability, "presentation-flow-observed");
	assert.equal(result.nativeEventIdentity, "all-clicks-unique");
	assert.deepEqual(
		result.clicks.map((c) => c.status),
		CONDITIONS.map((c) =>
			c === "change"
				? "same-frame-presentation-feedback"
				: "same-frame-group-with-fallback",
		),
	);
	assert.equal(result.releaseVerdict, null);
});

test("timestamp proximity without shared native flow never proves presentation", () => {
	const f = fixture();
	const result = analyze(
		f.events.filter((e) => !["s", "f"].includes(e.ph)),
		f.page,
		f.metadata,
	);
	assert.equal(result.capability, "partial");
	assert.ok(result.clicks.every((c) => c.status === "unavailable"));
});

test("fallback dominates a mixed group even when presentation matches the endpoint", () => {
	const f = fixture();
	const group = f.events.find((e) => e.name === "EventPresentation");
	const flow = f.events.find((e) => e.ph === "f" && e.ts === group.ts);
	f.events.push(
		{ ...group, name: "EventFallbackTime", ts: group.ts - 1000 },
		{ ...flow, ts: group.ts - 1000 },
	);
	const result = analyze(f.events, f.page, f.metadata);
	assert.equal(result.clicks[1].status, "same-frame-group-with-fallback");
	assert.equal(result.clicks[1].endpointEqualsGroupFallback, false);
});

test("clock drift and renderer changes invalidate mapping", () => {
	const f = fixture();
	f.events[1].ts += 2000;
	assert.equal(
		alignClock(f.events, f.page, f.metadata.prefix).status,
		"unavailable",
	);
	f.events[1].ts -= 2000;
	f.events[1].pid = 9;
	assert.equal(
		analyze(f.events, f.page, f.metadata).captureStatus,
		"incomplete",
	);
});

test("unknown loss, observed loss, and caps remain incomplete even with good flow", () => {
	for (const completion of [{}, { dataLossOccurred: true }]) {
		const f = fixture();
		f.metadata.completion = completion;
		assert.equal(
			analyze(f.events, f.page, f.metadata).capability,
			"unavailable",
		);
	}
	const f = fixture();
	f.metadata.errors.push("raw-capture-cap");
	assert.equal(
		analyze(f.events, f.page, f.metadata).captureStatus,
		"incomplete",
	);
});

test("nearby event from another target does not satisfy identity", () => {
	const f = fixture();
	for (const e of f.events) if (e.args?.data) e.args.data.nodeId = 123;
	assert.equal(
		analyze(f.events, f.page, f.metadata).nativeEventIdentity,
		"partial-or-unavailable",
	);
});

test("multiple native event or processing matches are rejected", () => {
	const f = fixture();
	const process = f.events.find((e) => e.name === "EventProcessing");
	f.events.push({ ...process });
	const result = analyze(f.events, f.page, f.metadata);
	assert.equal(result.clicks[0].processingMatches, 2);
	assert.equal(result.clicks[0].status, "unavailable");
});

test("native duration must reproduce endpoint without 8ms-bin inference", () => {
	const f = fixture();
	f.events.find((e) => e.args?.data).args.data.duration = 16;
	assert.equal(
		analyze(f.events, f.page, f.metadata).clicks[0].status,
		"unavailable",
	);
});

test("local flow IDs cannot join across processes; global IDs keep scope", () => {
	assert.notEqual(
		scopedId({ pid: 1, id2: { local: "a" } }),
		scopedId({ pid: 2, id2: { local: "a" } }),
	);
	assert.equal(
		scopedId({ pid: 1, id2: { global: "a" } }),
		scopedId({ pid: 2, id2: { global: "a" } }),
	);
});

test("native nested begin/end slices preserve source emission order", () => {
	const e = (ph, ts, name) => ({
		ph,
		ts,
		name,
		pid: 1,
		tid: 2,
		cat: "latency",
	});
	const result = slices([
		e("B", 100, "EventsInAnimationFrame"),
		e("B", 110, "EventProcessing"),
		e("E", 120),
		e("E", 150),
	]);
	assert.deepEqual(
		result.map((r) => [r.name, r.ts, r.end]),
		[
			["EventProcessing", 110, 120],
			["EventsInAnimationFrame", 100, 150],
		],
	);
});

test("missing or untrusted click is an incomplete capture", () => {
	const f = fixture();
	f.page.inputs[2].trusted = false;
	assert.equal(
		analyze(f.events, f.page, f.metadata).captureStatus,
		"incomplete",
	);
});

test("embedded page script parses without executing browser code", () => {
	const script = pageHtml("fixed-prefix")
		.split("<script>")[1]
		.split("</script>")[0];
	assert.doesNotThrow(() => new vm.Script(script));
});

test("requires every path and an explicit Chrome 158 product pin", () => {
	assert.throws(() => parseArgs([]), /Missing/);
	assert.throws(
		() =>
			parseArgs([
				"--repo",
				"x",
				"--out",
				"y",
				"--chrome",
				"z",
				"--expected-browser",
				"Chrome/159.0.1.1",
			]),
		/Chrome 158/,
	);
	assert.equal(
		parseArgs([
			"--repo",
			"x",
			"--out",
			"y",
			"--chrome",
			"z",
			"--expected-browser",
			"Chrome/158.0.8127.36",
		]).expectedBrowser,
		"Chrome/158.0.8127.36",
	);
});
