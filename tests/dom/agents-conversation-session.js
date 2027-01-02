// Browserless session: the Conversation view's state machines, run against the production modules.
//
// The `/api/plugin/agents/conversation` route owns bounded file, indexed, and document paging
// (`cli-api-agents-conversation.tryscript.md`). What the browser owns is:
//
// - Subject identity (`childSubject`, `sessionKey`) for result-record path recovery and cycle guards.
// - Activity grouping (`conversationGroups`) and cross-page boundary merging (`planBoundaryActivityMerge`).
// - Windowed DOM eviction planning (`computeWindowTrim`, `MAX_RENDERED_GROUPS`).
// - Conversation paging, single-RTT server lookback short-circuiting, fallback client lookback,
//   assistant `message_id` deduplication, cursor resets, cancellation, and disposal
//   (`createConversationState`).
// - Loaded-record NFC search and evicted-row pruning (`createConversationSearch`).
// - Exact 1:1 tool call/result pairing, duplicate-ID ambiguity removal, and evicted-peer pruning
//   (`createConversationToolPairs`).
// - Inline JSON detection for plain JSON and fenced ```json blocks (`structuredMessage`).
//
// Exits 1 on any failed invariant.

const path = require("node:path");
const { pathToFileURL } = require("node:url");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const pluginDir = path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/agents");
const load = (name) => import(pathToFileURL(path.join(pluginDir, name)).href);

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

function makeSession(overrides = {}) {
  return {
    agent: "claude",
    session_id: "s-main",
    home: ".claude",
    title: "Main session",
    origin: "human",
    status: "finished",
    last_activity: 1_800_000_000,
    source_paths: [".claude/projects/-work/s-main.jsonl"],
    unavailable_reason: null,
    ...overrides,
  };
}

function makeRow(id, kind, extra = {}) {
  return {
    id,
    kind,
    role: kind === "prompt" ? "user" : kind === "text" ? "assistant" : null,
    timestamp: 1_800_000_000,
    title: extra.title ?? null,
    text: extra.text ?? null,
    tool_name: extra.tool_name ?? null,
    locator: { source: "rollout", path: "s.jsonl", ordinal: null, offset: 0 },
    raw: { id },
    children: [],
    ...extra,
  };
}

function makePage(rows, overrides = {}) {
  return {
    session: makeSession(overrides.session),
    source: {
      kind: "rollout",
      path: ".claude/projects/-work/s-main.jsonl",
      watch_path: ".claude/projects/-work/s-main.jsonl",
      generation: "gen-1",
      notices: [],
      ...overrides.source,
    },
    before: null,
    after: "after-1",
    more: false,
    reset: false,
    rows,
    family: { parent: null, children: [], children_total: 0 },
    ...overrides,
  };
}

async function main() {
  const cs = await load("conversation-state.js");
  const conv = await load("conversation.js");
  const transcript = {};

  // -- subject identity -----------------------------------------------------------------
  {
    const resultChild = makeSession({
      session_id: "agent-a",
      relation_source: "result_record",
      source_paths: [".claude/projects/-work/s-main/subagents/agent-a.jsonl"],
    });
    const spawnChild = makeSession({
      session_id: "agent-b",
      relation_source: "spawn_record",
      source_paths: [".claude/projects/-work/s-main/subagents/agent-b.jsonl"],
    });
    const resultSubject = cs.childSubject(resultChild);
    const spawnSubject = cs.childSubject(spawnChild);
    assert(
      "path" in resultSubject && resultSubject.path.endsWith("agent-a.jsonl"),
      "result_record child resolves directly by source path",
    );
    assert(
      "agent" in spawnSubject && spawnSubject.id === "agent-b",
      "non-result child resolves by qualified identity",
    );
    assert(
      cs.sessionKey(resultChild) !== cs.sessionKey(spawnChild),
      "distinct sessions produce distinct ancestry keys",
    );
    transcript.subjects = {
      resultChild: resultSubject,
      spawnChild: spawnSubject,
      distinctKeys: cs.sessionKey(resultChild) !== cs.sessionKey(spawnChild),
    };
  }

  // -- grouping & cross-page boundary merging -------------------------------------------
  {
    const rows = [
      makeRow("r1", "prompt", { text: "Check tests" }),
      makeRow("r2", "thinking", { text: "Reading suite" }),
      makeRow("r3", "tool-call", { tool_name: "Bash" }),
      makeRow("r4", "tool-result", { tool_name: "Bash" }),
      makeRow("r5", "text", { text: "All green." }),
      makeRow("r6", "control", { title: "Turn completed" }),
    ];
    const groups = cs.conversationGroups(rows);
    assert(groups.length === 4, "prompt + activity(3) + reply + trailing activity(1)");
    assert(
      groups[1].kind === "activity" && groups[1].rows.length === 3,
      "merges consecutive tools",
    );

    const beforeIncoming = cs.conversationGroups([
      makeRow("p0", "prompt", { text: "Earlier" }),
      makeRow("a0", "thinking", { text: "Earlier thought" }),
    ]);
    const beforePlan = cs.planBoundaryActivityMerge(beforeIncoming, "before", true);
    assert(
      beforePlan.mergedRows.length === 1 && beforePlan.mergedRows[0].id === "a0",
      "prepend boundary merges trailing activity into existing leading activity",
    );
    assert(
      beforePlan.standaloneGroups.length === 1 && beforePlan.standaloneGroups[0].kind === "message",
      "prepend leaves non-boundary groups standalone",
    );

    const afterIncoming = cs.conversationGroups([
      makeRow("a7", "tool-call", { tool_name: "Read" }),
      makeRow("r8", "text", { text: "Done." }),
    ]);
    const afterPlan = cs.planBoundaryActivityMerge(afterIncoming, "after", true);
    assert(
      afterPlan.mergedRows.length === 1 && afterPlan.mergedRows[0].id === "a7",
      "append boundary merges leading activity into existing trailing activity",
    );
    assert(
      afterPlan.standaloneGroups.length === 1 && afterPlan.standaloneGroups[0].rows[0].id === "r8",
      "append leaves trailing reply standalone",
    );

    const boundedActivity = cs.conversationGroups(
      Array.from({ length: cs.MAX_ACTIVITY_GROUP_ROWS + 5 }, (_, i) =>
        makeRow(`tool-${i}`, "tool-call", { tool_name: "Read" }),
      ),
    );
    assert(
      boundedActivity.length === 2 &&
        boundedActivity[0].rows.length === cs.MAX_ACTIVITY_GROUP_ROWS &&
        boundedActivity[1].rows.length === 5,
      "long non-message runs split at MAX_ACTIVITY_GROUP_ROWS",
    );

    const cappedMerge = cs.planBoundaryActivityMerge(
      afterIncoming,
      "after",
      true,
      cs.MAX_ACTIVITY_GROUP_ROWS,
    );
    assert(
      cappedMerge.mergedRows.length === 0 && cappedMerge.standaloneGroups.length === 2,
      "boundary merge does not exceed MAX_ACTIVITY_GROUP_ROWS",
    );

    transcript.grouping = {
      groupShapes: groups.map((g) => `${g.kind}:${g.rows.length}`),
      boundedActivityShapes: boundedActivity.map((g) => `${g.kind}:${g.rows.length}`),
      beforeMerge: {
        merged: beforePlan.mergedRows.map((r) => r.id),
        standalone: beforePlan.standaloneGroups.map((g) => `${g.kind}:${g.rows.length}`),
      },
      afterMerge: {
        merged: afterPlan.mergedRows.map((r) => r.id),
        standalone: afterPlan.standaloneGroups.map((g) => `${g.kind}:${g.rows.length}`),
      },
      cappedMergeBlocked: cappedMerge.mergedRows.length === 0,
    };
  }

  // -- windowed DOM eviction planning ---------------------------------------------------
  {
    const under = cs.computeWindowTrim(50, "after");
    const overAfter = cs.computeWindowTrim(cs.MAX_RENDERED_GROUPS + 12, "after");
    const overBefore = cs.computeWindowTrim(cs.MAX_RENDERED_GROUPS + 5, "before");
    assert(under.dropCount === 0, "no trim below ceiling");
    assert(overAfter.side === "start" && overAfter.dropCount === 12, "append trims from start");
    assert(overBefore.side === "end" && overBefore.dropCount === 5, "prepend trims from end");
    transcript.windowTrim = {
      ceiling: cs.MAX_RENDERED_GROUPS,
      under,
      overAfter,
      overBefore,
    };
  }

  // -- paging state: single-RTT latest, before/after, unavailable preservation & reset ---
  {
    const queries = [];
    const painted = [];
    const responses = [
      makePage(
        [
          makeRow("m2", "text", { message_id: "msg-1", text: "Final reply" }),
          makeRow("m2-dup", "text", { message_id: "msg-1", text: "Duplicate streaming chunk" }),
        ],
        { before: "b-1", after: "a-1", lookback_pages: 2 },
      ),
      makePage([makeRow("p1", "prompt", { text: "Opening prompt" })], {
        before: null,
        after: "a-0",
      }),
      makePage([makeRow("m3", "text", { text: "Live streamed reply" })], {
        before: "b-2",
        after: "a-2",
        more: false,
      }),
      // Transient non-reset unavailable response on `after` must preserve existing cursors.
      makePage([], {
        source: {
          kind: "unavailable",
          path: null,
          watch_path: null,
          generation: null,
          notices: [],
        },
        before: null,
        after: null,
        reset: false,
      }),
      makePage([makeRow("r-new", "prompt", { text: "Replaced transcript" })], {
        before: null,
        after: "a-reset",
        reset: true,
      }),
    ];
    let idx = 0;
    const state = cs.createConversationState(
      { path: ".claude/projects/-work/s-main.jsonl" },
      async (query) => {
        queries.push(query);
        return responses[idx++];
      },
      (page, rows, direction) => {
        painted.push({
          direction,
          reset: page.reset,
          rows: rows.map((r) => `${r.id}:${r.kind}`),
        });
      },
    );
    await state.load("latest");
    assert(queries.length === 1, "opening load issues one single-RTT request");
    assert(
      painted[0].rows[1] === "m2-dup:context",
      "duplicate assistant message_id collapses to context row",
    );
    await state.load("before");
    assert(state.state().before === null && state.state().after === "a-1", "before keeps after");
    await state.load("after");
    assert(state.state().after === "a-2", "live append advances after cursor");
    await state.load("after");
    assert(
      state.state().after === "a-2" && painted.length === 3,
      "non-reset unavailable page preserves live cursor and skips paint",
    );
    await state.load("after");
    assert(
      state.state().after === "a-reset" && state.state().before === null,
      "reset replaces cursors",
    );

    // Cancellation and disposal abort in-flight request cleanly.
    let aborted = false;
    const cancellable = cs.createConversationState(
      { path: ".claude/projects/-work/s-main.jsonl" },
      (_query, signal) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener("abort", () => {
            aborted = true;
            reject(new Error("aborted"));
          });
        }),
      () => {},
    );
    const pending = cancellable.load("latest");
    assert(cancellable.state().pending === "latest", "tracks pending direction");
    cancellable.dispose();
    await pending;
    assert(aborted && cancellable.state().pending === null, "dispose aborts in-flight read");

    transcript.paging = {
      queries: queries.length,
      preservedAfterOnUnavailable: true,
      painted,
      disposedAborted: aborted,
    };
  }

  // -- loaded-record search with NFC normalization & window eviction pruning ------------
  {
    const search = cs.createConversationSearch();
    search.add(
      [
        makeRow("s1", "prompt", { text: "Check e\u0301clair config" }),
        makeRow("s2", "tool-call", {
          tool_name: "Bash",
          tool_activity: { id: "c1", phase: "call", command: "pytest tests/eclair.py" },
        }),
        makeRow("s3", "text", {
          text: "Summary",
          attachments: [{ kind: "image", name: "\u00e9clair-shot.png" }],
        }),
      ],
      false,
    );
    search.setQuery("\u00e9clair");
    const initial = search.state();
    const first = search.move(1);
    const second = search.move(1);
    const wrapped = search.move(1);
    const back = search.move(-1);
    assert(
      initial.count === 2 && first === "s1" && second === "s3",
      "NFC search matches body & attachment",
    );
    assert(wrapped === "s1" && back === "s3", "search wraps cleanly forward and backward");

    search.remove(new Set(["s1"]));
    const afterEvict = search.state();
    assert(afterEvict.count === 1, "evicted row removed from loaded search index");

    transcript.search = {
      initial,
      walk: [first, second, wrapped, back],
      afterEvict,
    };
  }

  // -- 1:1 tool call/result pairing, duplicate ambiguity, and eviction pruning ----------
  {
    const pairs = cs.createConversationToolPairs();
    const call1 = makeRow("tc1", "tool-call", { tool_activity: { id: "call-1", phase: "call" } });
    const res1 = makeRow("tr1", "tool-result", {
      tool_activity: { id: "call-1", phase: "result" },
    });
    const dup1 = makeRow("tr1-dup", "tool-result", {
      tool_activity: { id: "call-1", phase: "result" },
    });
    const call2 = makeRow("tc2", "tool-call", { tool_activity: { id: "call-2", phase: "call" } });
    const res2 = makeRow("tr2", "tool-result", {
      tool_activity: { id: "call-2", phase: "result" },
    });

    assert(pairs.add(call1).length === 0, "unpaired call emits no link yet");
    const linked = pairs.add(res1);
    assert(linked.join(",") === "tc1,tr1", "matching result links 1:1 pair");
    assert(pairs.peer("tc1") === "tr1" && pairs.peer("tr1") === "tc1", "bidirectional peer lookup");

    const invalidated = pairs.add(dup1);
    assert(
      invalidated.join(",") === "tc1,tr1" && !pairs.peer("tc1") && !pairs.peer("tr1"),
      "duplicate ID clears ambiguous link",
    );

    pairs.add(call2);
    pairs.add(res2);
    const affectedByEvict = pairs.remove(new Set(["tc2"]));
    assert(
      affectedByEvict.join(",") === "tr2" && !pairs.peer("tr2"),
      "evicting call clears dangling peer on surviving result",
    );

    transcript.toolPairs = {
      linked,
      invalidated,
      affectedByEvict,
    };
  }

  // -- structured inline JSON detection & pre-render prose selection --------------------
  {
    const plain = conv.structuredMessage('{"ok": true, "count": 2}');
    const fenced = conv.structuredMessage("```json\n[1, 2, 3]\n```");
    const prose = conv.structuredMessage("Hello, this is plain markdown.");
    const scalar = conv.structuredMessage("42");
    assert(plain && plain.ok === true, "parses raw JSON object");
    assert(Array.isArray(fenced) && fenced.length === 3, "parses fenced JSON array");
    assert(prose === null && scalar === null, "rejects prose and primitive scalars");
    const picked = cs.collectPrerenderableProse(
      [
        makeRow("p1", "prompt", { text: "User **prompt** stays plain" }),
        makeRow("a1", "text", { text: "Assistant **bold** prose" }),
        makeRow("a2", "text", { text: "Assistant **bold** prose" }),
        makeRow("a3", "text", { text: '{"ok": true}' }),
        makeRow("a4", "text", { text: "```json\n[1, 2]\n```" }),
        makeRow("pl1", "plan", { text: "1. Step one" }),
        makeRow("tc1", "tool-call", { text: "ls -la" }),
        makeRow("empty", "text", { text: "" }),
      ],
      (value) => conv.structuredMessage(value) !== null,
    );
    assert(
      picked.length === 2 &&
        picked[0] === "Assistant **bold** prose" &&
        picked[1] === "1. Step one",
      `expected unique non-structured assistant/plan prose, got ${JSON.stringify(picked)}`,
    );
    const ten = Array.from({ length: 10 }, (_, idx) => `turn-${idx + 1}`);
    const splitSmall = cs.splitPrerenderProse(picked);
    const splitStart = cs.splitPrerenderProse(ten, cs.TAIL_PRERENDER_MAX_FRAGMENTS, "start");
    const splitEnd = cs.splitPrerenderProse(ten, cs.TAIL_PRERENDER_MAX_FRAGMENTS, "end");
    assert(
      splitSmall.immediate.length === 2 && splitSmall.deferred.length === 0,
      "pages within limit prerender completely before first paint",
    );
    assert(
      splitStart.immediate.length === cs.TAIL_PRERENDER_MAX_FRAGMENTS &&
        splitStart.immediate[0] === "turn-1" &&
        splitStart.immediate.at(-1) === "turn-8" &&
        splitStart.deferred.join(",") === "turn-9,turn-10",
      "opening loads prerender visible top turns immediately and defer lower off-screen turns",
    );
    assert(
      splitEnd.immediate.length === cs.TAIL_PRERENDER_MAX_FRAGMENTS &&
        splitEnd.immediate[0] === "turn-3" &&
        splitEnd.immediate.at(-1) === "turn-10" &&
        splitEnd.deferred.join(",") === "turn-1,turn-2",
      "before/after loads prerender the boundary tail immediately and defer earlier turns",
    );
    transcript.structuredMessage = {
      plain,
      fenced,
      prose,
      scalar,
      prerenderableProse: picked,
      tailSplit: {
        limit: cs.TAIL_PRERENDER_MAX_FRAGMENTS,
        small: splitSmall,
        start: splitStart,
        end: splitEnd,
      },
    };
  }

  process.stdout.write(`${JSON.stringify(transcript, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
