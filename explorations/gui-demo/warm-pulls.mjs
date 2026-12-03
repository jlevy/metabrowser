// The setup take records the same local reads a reader makes. Use its reveal window to
// fill the file lists the background lane did not reach, then warm the process that will
// serve the film. Rendered guides and diffs do not survive a server restart.
import fs from "node:fs";

const API = "/api/plugin/github/";
const RENDERED = new Set([
  "guided-review",
  "pull-markdown",
  "pull-rendered-diff",
  "pull-comparison",
]);

/** @param {string} track */
export function pullFixtures(track) {
  const opened = new Set();
  const windows = new Map();
  const renders = new Set();
  for (const line of fs.readFileSync(track, "utf8").trim().split("\n")) {
    const event = JSON.parse(line);
    if (
      event.kind !== "request" ||
      event.method !== "GET" ||
      event.status !== 200 ||
      typeof event.url !== "string" ||
      !event.url.startsWith(API)
    ) {
      continue;
    }
    const url = new URL(event.url, "http://localhost");
    const route = url.pathname.slice(API.length);
    if (route === "pull" && url.searchParams.size === 1) {
      const number = Number(url.searchParams.get("number"));
      if (Number.isSafeInteger(number) && number > 0) {
        opened.add(number);
      }
    } else if (route === "pull-files-summary") {
      const numbers = (url.searchParams.get("numbers") ?? "").split(",").map(Number);
      if (numbers.every((n) => Number.isSafeInteger(n) && n > 0) && numbers.length > 1) {
        windows.set(url.pathname + url.search, numbers[0]);
      }
    } else if (RENDERED.has(route)) {
      renders.add(url.pathname + url.search);
    }
  }
  // The picked PR leads the reveal read. Other batches belong to rows the reader
  // scrolled past or to background work elsewhere in the list.
  const reveals = [...windows].filter(([, first]) => opened.has(first)).map(([route]) => route);
  return { opened, reveals, renders };
}

/** @param {string} base @param {string} route @param {Record<string, unknown>} [body] */
async function request(base, route, body) {
  const response = await fetch(base + route, {
    method: body === undefined ? "GET" : "POST",
    ...(body === undefined
      ? {}
      : {
          headers: { origin: base, "content-type": "application/json" },
          body: JSON.stringify(body),
        }),
    signal: AbortSignal.timeout(120000),
  });
  if (!response.ok) {
    throw new Error(`demo prewarm: ${route} returned ${response.status}`);
  }
  return response.json();
}

/** @param {string} base @param {string} route */
async function settled(base, route) {
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline) {
    const value = await request(base, route);
    if (value.refreshing === false) {
      return value;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`demo prewarm: ${route} is still refreshing after 120 seconds`);
}

/** Fill the real cached change tallies around each reveal before keeping the setup cache.
 * @param {string} base @param {string} track */
export async function keepRevealFiles(base, track) {
  for (const route of pullFixtures(track).reveals) {
    const { rows } = await request(base, route);
    for (const row of rows) {
      if (row.state === "listed") {
        continue;
      }
      await request(base, `${API}pull-files-refresh`, { number: row.number, retry: true });
      await settled(base, `${API}pull-files?number=${row.number}&limit=0`);
    }
  }
}

/** Prime the real views on this server, then refresh the records nearest filming time.
 * @param {string} base @param {string} track @param {"cache" | "live"} github */
export async function warmPullViews(base, track, github) {
  const { opened, renders } = pullFixtures(track);
  for (const route of renders) {
    await request(base, route);
  }
  if (github === "cache") {
    return;
  }
  // The repository can gain a PR between the setup take and this one. The open list's
  // top rows, including grouped stacks, provide the landing when the reader presses P.
  await request(base, `${API}pulls-refresh`, { state: "open", retry: true });
  const list = await settled(base, `${API}pulls?state=open&limit=2`);
  for (const row of list.rows) {
    opened.add(row.number);
  }
  for (const number of opened) {
    await request(base, `${API}pull-refresh`, { number, retry: true });
    await settled(base, `${API}pull?number=${number}`);
  }
}
