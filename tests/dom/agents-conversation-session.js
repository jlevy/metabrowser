const assert = require("node:assert/strict");

async function main() {
  const {
    childSubject,
    createConversationSearch,
    createConversationState,
    createConversationToolPairs,
    sessionKey,
  } = await import("../../src/metabrowser/builtin_plugins/agents/conversation-state.js");
  const { conversationGroups, structuredMessage } = await import(
    "../../src/metabrowser/builtin_plugins/agents/conversation.js"
  );
  assert.deepEqual(structuredMessage('  {"outcome":"allow","facts":[1]}'), {
    outcome: "allow",
    facts: [1],
  });
  assert.deepEqual(structuredMessage("[1,2]"), [1, 2]);
  assert.deepEqual(structuredMessage('~~~json\n{"result":true}\n~~~'), { result: true });
  assert.equal(structuredMessage("~~~json\n42\n~~~"), null);
  assert.equal(structuredMessage("~~~json\n{}\n~~~\nThis is also prose."), null);
  for (const text of ["[link](https://example.com)", "{incomplete", "42", '"quoted"']) {
    assert.equal(structuredMessage(text), null);
  }
  const identity = { agent: "codex", session_id: "child", home: ".codex" };
  const recovered = {
    agent: "claude",
    session_id: "agent-aaa",
    home: ".claude",
    relation_source: "result_record",
    source_paths: [".claude/projects/demo/parent/subagents/agent-aaa.jsonl"],
  };
  assert.deepEqual(childSubject(recovered), { path: recovered.source_paths[0] });
  assert.equal(
    sessionKey(recovered),
    sessionKey({ ...recovered, relation_source: "catalog_and_record" }),
    "the exact source stays bound to the child read while its logical identity stays stable",
  );
  const read = [];
  const painted = [];
  const branch = createConversationState(
    childSubject(identity),
    (query, signal) => new Promise((resolve) => read.push({ query, signal, resolve })),
    (_, rows, direction) => painted.push({ direction, rows: rows.map(({ id }) => id) }),
  );
  const answer = (index, { rows, ...cursors }) =>
    read[index].resolve({ ...cursors, rows: rows.map((id) => ({ id })) });

  const first = branch.load("latest");
  await branch.load("latest");
  assert.equal(read.length, 1);
  answer(0, { before: "older", after: "tail", rows: ["b", "c"] });
  await first;

  const older = branch.load("before");
  answer(1, { before: null, after: "ignore", rows: ["a", "b"] });
  await older;
  assert.equal(branch.state().after, "tail");
  assert.deepEqual(painted.at(-1).rows, ["a"]);

  const paused = branch.load("after");
  branch.cancel("after");
  assert.equal(read[2].signal.aborted, true);
  answer(2, { after: "stale", rows: ["discarded"] });
  await paused;
  assert.equal(branch.state().after, "tail");

  const resumed = branch.load("after");
  answer(3, { before: "ignore", after: "next", more: true, rows: ["c", "d"] });
  await resumed;
  assert.equal(branch.state().more, true);
  assert.equal(branch.state().before, null);
  assert.deepEqual(painted.at(-1).rows, ["d"]);

  const changed = branch.load("after");
  answer(4, { before: "replacement-older", after: "replacement-tail", reset: true, rows: ["b"] });
  await changed;
  assert.equal(branch.state().before, "replacement-older");
  assert.deepEqual(painted.at(-1).rows, ["b"]);

  const pending = branch.load("before");
  branch.dispose();
  assert.equal(read[5].signal.aborted, true);
  answer(5, { rows: ["discarded"] });
  await pending;
  await branch.load("latest");
  assert.equal(read.length, 6);
  assert.notEqual(sessionKey(identity), sessionKey({ ...identity, home: "other/.codex" }));

  const openingRequests = [];
  const openingPaint = [];
  const report = { id: "report", kind: "text", role: "assistant", message_id: "same-report" };
  const duplicate = { ...report, id: "report-source", raw: { type: "response_item" } };
  const prompt = { id: "question", kind: "prompt", role: "user" };
  const tool = { id: "tool", kind: "tool-call" };
  const reading = createConversationState(
    { path: "session.jsonl" },
    (query, signal) => new Promise((resolve) => openingRequests.push({ query, signal, resolve })),
    (_, rows, direction, openingOlder) => openingPaint.push({ direction, openingOlder, rows }),
  );
  const opening = reading.load("latest");
  openingRequests[0].resolve({
    before: "back-one",
    after: "tail",
    session: { origin: "subagent" },
    rows: [tool, report],
  });
  await new Promise(setImmediate);
  assert.equal(openingPaint[0].rows.at(-1), report, "tail paints before looking for a prompt");
  assert.equal(reading.state().findingPrompt, true);
  openingRequests[1].resolve({ before: "back-two", rows: [duplicate] });
  await new Promise(setImmediate);
  assert.equal(openingPaint[1].rows[0].role, null, "the duplicate gets no second chat bubble");
  assert.equal(openingPaint[1].rows[0].raw, duplicate.raw, "its original record stays addressable");
  openingRequests[2].resolve({ before: "further-back", rows: [prompt] });
  await opening;
  assert.equal(openingRequests.length, 3, "finding a prompt ends the automatic walk");
  assert.equal(reading.state().findingPrompt, false);
  assert.equal(reading.state().after, "tail", "new records still follow the most recent cursor");
  const openingTranscript = {
    requests: openingRequests.map(({ query }) => query),
    painted: openingPaint.map(({ direction, openingOlder, rows }) => ({
      direction,
      openingOlder,
      rows: rows.map(({ id, kind }) => [id, kind]),
    })),
  };

  const canceledRequests = [];
  const canceledPaint = [];
  const canceled = createConversationState(
    { path: "session.jsonl" },
    (_, signal) => new Promise((resolve) => canceledRequests.push({ signal, resolve })),
    (_, rows) => canceledPaint.push(...rows.map(({ id }) => id)),
  );
  const canceledOpening = canceled.load("latest");
  canceledRequests[0].resolve({ before: "resume-here", rows: [report] });
  await new Promise(setImmediate);
  canceled.cancel();
  assert.equal(canceledRequests[1].signal.aborted, true);
  canceledRequests[1].resolve({ before: "too-late", rows: [prompt] });
  await canceledOpening;
  assert.deepEqual(canceledPaint, ["report"], "hidden branches ignore their earlier reply");
  assert.equal(canceled.state().before, "resume-here", "reader can still load that page later");
  assert.equal(canceled.state().findingPrompt, false);

  const reviewReads = [];
  const review = createConversationState(
    { path: "review.jsonl" },
    async (query) => {
      reviewReads.push(query);
      return { before: "still-available", session: { origin: "review" }, rows: [report] };
    },
    () => {},
  );
  await review.load("latest");
  assert.equal(reviewReads.length, 1, "a review does not search for a human prompt");

  const transcript = [prompt, report, tool, duplicate, { ...report, id: "conclusion" }];
  // The browser's grouping acts on the projected rows, including the retained source-only row.
  transcript[3] = openingPaint[1].rows[0];
  const groups = conversationGroups(transcript);
  assert.deepEqual(
    groups.flatMap(({ rows }) => rows),
    transcript,
  );
  assert.deepEqual(
    groups.map(({ kind }) => kind),
    ["message", "message", "activity", "message"],
  );

  const search = createConversationSearch();
  const searchStates = [];
  search.add(
    [
      { id: "recent", text: "A later café" },
      { id: "raw-only", raw: { contents: "café" } },
    ],
    false,
  );
  search.setQuery("  CAFE\u0301  ");
  searchStates.push([search.move(1), search.state()]);
  search.add([{ id: "earlier", title: "Café setup" }], true);
  searchStates.push(["prepended", search.state()]);
  searchStates.push([search.move(1), search.state()]);
  search.add([{ id: "latest", tool_name: "café" }], false);
  searchStates.push([search.move(-1), search.state()]);
  search.clear();
  searchStates.push(["reset", search.state()]);
  assert.deepEqual(searchStates, [
    ["recent", { active: true, count: 1, position: 1 }],
    ["prepended", { active: true, count: 2, position: 2 }],
    ["earlier", { active: true, count: 2, position: 1 }],
    ["latest", { active: true, count: 3, position: 3 }],
    ["reset", { active: true, count: 0, position: 0 }],
  ]);

  const pairs = createConversationToolPairs();
  const call = { id: "call-row", tool_activity: { id: "claude:tool:1", phase: "call" } };
  const result = { id: "result-row", tool_activity: { id: "claude:tool:1", phase: "result" } };
  const unknown = { id: "unknown", tool_activity: { id: null, phase: "result" } };
  pairs.add(result);
  pairs.add(unknown);
  assert.equal(pairs.peer(result.id), undefined);
  pairs.add(call);
  const toolLinks = [pairs.peer(call.id), pairs.peer(result.id)];
  assert.deepEqual(toolLinks, [result.id, call.id]);
  pairs.add(call);
  assert.equal(pairs.peer(call.id), result.id);
  pairs.add({ ...result, id: "second-result" });
  assert.equal(pairs.peer(call.id), undefined, "an ambiguous result loses the link");
  pairs.clear();
  pairs.add(result);
  assert.equal(pairs.peer(result.id), undefined, "reset cannot retain a call");

  console.log(
    JSON.stringify(
      {
        requests: read.map(({ query, signal }) => ({ ...query, cancelled: signal.aborted })),
        painted,
        final: branch.state(),
        opening: openingTranscript,
        canceledOpening: canceledPaint,
        automatedOpening: reviewReads,
        search: searchStates,
        toolLinks,
        groups: groups.map(({ kind, rows }) => [kind, rows.map(({ id }) => id)]),
      },
      null,
      2,
    ),
  );
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
