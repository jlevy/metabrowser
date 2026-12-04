const assert = require("node:assert/strict");

async function main() {
  const { childSubject, createConversationState, sessionKey } = await import(
    "../../src/metabrowser/builtin_plugins/agents/conversation-state.js"
  );
  const identity = { agent: "codex", session_id: "child", home: ".codex" };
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

  console.log(
    JSON.stringify(
      {
        requests: read.map(({ query, signal }) => ({ ...query, cancelled: signal.aborted })),
        painted,
        final: branch.state(),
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
