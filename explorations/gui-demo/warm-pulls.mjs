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
  "pull-commits",
  "pull-commit-comparison",
  "issue-markdown",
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
        windows.set(url.pathname + url.search, numbers);
      }
    } else if (RENDERED.has(route)) {
      renders.add(url.pathname + url.search);
    }
  }
  // The picked PR leads the reveal read. Other batches belong to rows the reader
  // scrolled past or to background work elsewhere in the list.
  const visible = [...windows].filter(([, numbers]) => opened.has(numbers[0]));
  const reveals = visible.map(([route]) => route);
  const headers = [...new Set(visible.flatMap(([, numbers]) => numbers))];
  return { opened, reveals, headers, renders };
}

/** Collect pull-commits, Pulls list, and Issues requests seen during setup so live prewarm refreshes them.
 * @param {string} track */
function extraGithubFixtures(track) {
  const openedCommits = new Set();
  const openedIssues = new Set();
  let sawPullsList = false;
  let sawIssuesList = false;
  for (const line of fs.readFileSync(track, "utf8").trim().split("\n")) {
    if (!line.trim()) {
      continue;
    }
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
    if (route === "pulls") {
      sawPullsList = true;
    } else if (route === "pull-commits") {
      const number = Number(url.searchParams.get("number"));
      if (Number.isSafeInteger(number) && number > 0) {
        openedCommits.add(number);
      }
    } else if (route === "issues") {
      sawIssuesList = true;
    } else if (route === "issue" && url.searchParams.size === 1) {
      const number = Number(url.searchParams.get("number"));
      if (Number.isSafeInteger(number) && number > 0) {
        openedIssues.add(number);
      }
    }
  }
  return { openedCommits, openedIssues, sawPullsList, sawIssuesList };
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

/** Fill the real cached change tallies and reveal headers before keeping the setup cache.
 * @param {string} base @param {string} track */
export async function keepRevealFiles(base, track) {
  const { headers, reveals } = pullFixtures(track);
  for (const route of reveals) {
    const { rows } = await request(base, route);
    for (const row of rows) {
      if (row.state === "listed") {
        continue;
      }
      await request(base, `${API}pull-files-refresh`, { number: row.number, retry: true });
      await settled(base, `${API}pull-files?number=${row.number}&limit=0`);
    }
  }
  await warmRevealHeaders(base, headers);
}

/** Prepare the lightweight headers read when the Pulls tab reveals each selected row.
 * The server admits up to eight numbers against the current catalog generation.
 * @param {string} base @param {number[]} numbers */
async function warmRevealHeaders(base, numbers) {
  for (let start = 0; start < numbers.length; start += 8) {
    const batch = numbers.slice(start, start + 8);
    const deadline = Date.now() + 240000;
    let outcome;
    do {
      const { generation } = await request(base, `${API}pulls?state=all&limit=1`);
      outcome = await request(base, `${API}pull-cores-prepare`, {
        state: "all",
        lane: "visible",
        window: { id: "demo-reveal", generation },
        numbers: batch,
      });
      if (outcome.preparation === "ready") {
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 1000));
    } while (Date.now() < deadline);
    if (outcome.preparation !== "ready") {
      throw new Error(
        `demo prewarm: headers for ${batch.join(", ")} did not settle: ${JSON.stringify(outcome)}`,
      );
    }
  }
}

/**
 * Ensure the checkout's comparison store holds each pinned pull request's comparison and
 * commit list so Guided Review, Docs, and Commits open immediately, even on a cold cache.
 * @param {string} base @param {number[]} numbers
 */
export async function warmPullComparisons(base, numbers) {
  for (const number of numbers) {
    await request(base, `${API}pull-refresh`, { number, retry: true, comparison: true });
    await settled(base, `${API}pull?number=${number}`);
    await request(base, `${API}pull-commits-refresh`, { number, retry: true });
    await settled(base, `${API}pull-commits?number=${number}`);
  }
}

/**
 * Find the neighbors in `state=all` order around each revealed row so the panel's
 * background 8-row catalog walk never starts a `202` core refresh on a cohort that
 * shares a visible row (which would breathe `.mb-refreshing` on that visible row).
 * @param {string} base @param {number[]} headers
 * @returns {Promise<number[]>}
 */
async function catalogCohortNeighbors(base, headers) {
  if (headers.length === 0) {
    return [];
  }
  const wanted = new Set(headers);
  /** @type {number[]} */
  const all = [];
  let after = null;
  for (let page = 0; page < 5; page++) {
    const query = after === null ? "state=all&limit=100" : `state=all&limit=100&after=${after}`;
    const envelope = await request(base, `${API}pulls?${query}`);
    const rows = Array.isArray(envelope.rows) ? envelope.rows : [];
    for (const row of rows) {
      const n = Number(row?.number);
      if (Number.isSafeInteger(n) && n > 0) {
        all.push(n);
      }
    }
    after = envelope.next_after ?? null;
    if (after === null || rows.length === 0) {
      break;
    }
  }
  const extra = new Set();
  for (let i = 0; i < all.length; i++) {
    if (!wanted.has(all[i])) {
      continue;
    }
    const from = Math.max(0, i - 7);
    const to = Math.min(all.length - 1, i + 7);
    for (let j = from; j <= to; j++) {
      if (!wanted.has(all[j])) {
        extra.add(all[j]);
      }
    }
  }
  return [...extra];
}

/** Prime the real views on this server, then refresh the records nearest filming time.
 * @param {string} base @param {string} track @param {"cache" | "live"} github */
export async function warmPullViews(base, track, github) {
  const { opened, headers, renders } = pullFixtures(track);
  const { openedCommits, openedIssues, sawPullsList, sawIssuesList } = extraGithubFixtures(track);
  for (const route of renders) {
    await request(base, route);
  }
  if (github === "cache") {
    return;
  }
  if (sawPullsList) {
    await request(base, `${API}pulls-refresh`, { state: "open", target: 100, retry: true });
    await settled(base, `${API}pulls?state=open&limit=1`);
  }
  const cohortNeighbors = sawPullsList ? await catalogCohortNeighbors(base, headers) : [];
  await warmRevealHeaders(base, [...headers, ...cohortNeighbors]);
  for (const number of opened) {
    await request(base, `${API}pull-refresh`, { number, retry: true, comparison: true });
    await settled(base, `${API}pull?number=${number}`);
  }
  for (const number of openedCommits) {
    await request(base, `${API}pull-commits-refresh`, { number, retry: true });
    await settled(base, `${API}pull-commits?number=${number}`);
  }
  if (sawIssuesList) {
    await request(base, `${API}issues-refresh`, { state: "open", retry: true });
    await settled(base, `${API}issues?state=open&limit=1`);
  }
  for (const number of openedIssues) {
    await request(base, `${API}issue-refresh`, { number, retry: true });
    await settled(base, `${API}issue?number=${number}`);
  }
}
