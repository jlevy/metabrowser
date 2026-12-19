import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { warmPullViews } from "../../explorations/gui-demo/warm-pulls.mjs";

const track = path.join(process.argv[2], "track.jsonl");
const routes = [
  "pull?number=1",
  "pull-files-summary?numbers=1,2,3,4,5,6,7,8,9",
  "pull-files-summary?numbers=1,2,3",
  "pull-files-summary?numbers=10,11",
];
fs.writeFileSync(
  track,
  routes
    .map((route) =>
      JSON.stringify({
        kind: "request",
        method: "GET",
        status: 200,
        url: `/api/plugin/github/${route}`,
      }),
    )
    .join("\n"),
);

const batches = [];
let generation = 0;
const refreshed = [];
globalThis.fetch = async (url, options) => {
  const route = url.split("/").at(-1);
  if (route === "pulls?state=all&limit=1") {
    return Response.json({ generation: String(++generation) });
  }
  const body = options.body && JSON.parse(options.body);
  if (route === "pull-cores-prepare") {
    assert.equal(body.window.generation, String(generation));
    assert.equal(body.state, "all");
    assert.equal(body.lane, "visible");
    batches.push(body.numbers);
    return Response.json({ preparation: batches.length === 1 ? "not_owner" : "ready" });
  }
  if (route === "pull-refresh") {
    assert.equal(batches.length, 3);
    refreshed.push(body.number);
    return Response.json({});
  }
  assert.equal(route, "pull?number=1");
  return Response.json({ refreshing: false });
};

await warmPullViews("http://localhost", track, "cache");
assert.equal(generation, 0);
await warmPullViews("http://localhost", track, "live");
const first = [1, 2, 3, 4, 5, 6, 7, 8];
assert.deepEqual(batches, [first, first, [9]]);
assert.deepEqual(refreshed, [1]);
