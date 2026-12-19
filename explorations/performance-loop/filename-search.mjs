// Measure warmed Quick Search on a deterministic folder using the normal browser UI.
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { BUILD_FIELDS, buildProvenance } from "./provenance.mjs";
import { driver, launchBrowser } from "./transitions-recorder.mjs";
import { stat } from "./transitions-stats.mjs";

const CATALOG_SIZE = 15_000;
const TRIALS = 5;
// The first-visible goal is for the default query and catalog. The other regimes
// show scaling without imposing a deadline on these measurements.
const TARGET_MS = 100;
const QUERY = "research-";
const MATCH_EVERY = 16;
const INPUT = ".search-palette-input";
const FILE_ROW = ".search-palette-option:not(.search-palette-option-pull)[aria-disabled='false']";
const TIMEOUT_MS = 30_000;

function positiveInteger(name, value) {
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < 1) {
    throw new Error(`--${name} must be a positive integer`);
  }
  return number;
}

function parseCondition(value) {
  const match = /^([a-zA-Z0-9_-]+)=(.+)$/.exec(value);
  if (!match) {
    throw new Error("--condition is NAME=/path/to/metab");
  }
  return { label: match[1], metab: path.resolve(match[2]) };
}

function makeCorpus(corpus, count) {
  for (let i = 0; i < count; i += 1) {
    const bucket = path.join(corpus, `group-${Math.floor(i / 250)}`);
    if (i % 250 === 0) {
      fs.mkdirSync(bucket, { recursive: true });
    }
    const name = i % MATCH_EVERY === 0 ? "research-note" : "draft-note";
    fs.writeFileSync(path.join(bucket, `${name}-${i}.md`), "");
  }
}

async function startServer(metab, corpus, home) {
  fs.mkdirSync(home, { recursive: true, mode: 0o700 });
  const child = spawn(metab, [corpus, "--no-open", "--exit-on-eof"], {
    cwd: home,
    stdio: "pipe",
    env: {
      ...process.env,
      METABROWSER_CACHE_DIR: path.join(home, "cache"),
      METABROWSER_CONFIG_DIR: path.join(home, "config"),
      METABROWSER_STATE_DIR: path.join(home, "state"),
      METABROWSER_RECORD_RECENT: "0",
    },
  });
  const closed = new Promise((resolve) => child.once("close", resolve));
  let log = "";
  child.stderr.on("data", (data) => {
    log = (log + data).slice(-1500);
  });
  child.stdin.on("error", () => {}); // The server can exit just before stdin closes.
  async function stop() {
    if (child.exitCode !== null || child.signalCode !== null) {
      return;
    }
    child.stdin.end();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    await closed;
    clearTimeout(timer);
  }
  try {
    const origin = await new Promise((resolve, reject) => {
      let text = "";
      const timeout = setTimeout(() => fail(new Error(`metab did not start\n${log}`)), TIMEOUT_MS);
      const fail = (error) => {
        clearTimeout(timeout);
        reject(error);
      };
      child.once("error", fail);
      child.once("close", (code) => fail(new Error(`metab exited (${code})\n${log}`)));
      const readOrigin = (data) => {
        text = (text + data).slice(-4096);
        const match = /^Serving [^\r\n]* at (http:\/\/127\.0\.0\.1:\d+)/m.exec(text);
        if (match) {
          child.stdout.off("data", readOrigin);
          child.stdout.resume();
          clearTimeout(timeout);
          resolve(match[1]);
        }
      };
      child.stdout.on("data", readOrigin);
    });
    return { origin, stop };
  } catch (error) {
    await stop();
    throw error;
  }
}

// This runs in Chrome. Start on the final trusted input event, sample visibility on
// animation frames, and clock the file provider's completed batch independently.
function observeSearch(query, inputSelector, fileRowSelector, timeoutMs) {
  const input = document.querySelector(inputSelector);
  window.filenameSearchSample = new Promise((resolve, reject) => {
    let inputAt;
    let visibleAt;
    let finishedAt;
    let result;
    let frame;
    let unsubscribe;
    const timeout = setTimeout(
      () => finish(new Error("Filename results did not arrive")),
      timeoutMs,
    );
    const finish = (error) => {
      clearTimeout(timeout);
      cancelAnimationFrame(frame);
      input.removeEventListener("input", onInput, true);
      unsubscribe?.();
      if (error) {
        reject(error);
      } else {
        resolve({
          firstVisibleMs: visibleAt - inputAt,
          completeMs: finishedAt - inputAt,
          ...result,
        });
      }
    };
    const checkFrame = () => {
      if (visibleAt === undefined) {
        const row = document.querySelector(fileRowSelector);
        if (row?.checkVisibility({ visibilityProperty: true })) {
          const bounds = row.getBoundingClientRect();
          const list = row.closest("[role='listbox']")?.getBoundingClientRect();
          if (
            list &&
            bounds.bottom > Math.max(0, list.top) &&
            bounds.top < Math.min(innerHeight, list.bottom)
          ) {
            visibleAt = performance.now();
          }
        }
      }
      if (visibleAt !== undefined && finishedAt !== undefined) {
        finish();
      } else {
        frame = requestAnimationFrame(checkFrame);
      }
    };
    const onInput = (event) => {
      if (inputAt === undefined && event.isTrusted && input.value === query) {
        inputAt = performance.now();
        frame = requestAnimationFrame(checkFrame);
      }
    };
    unsubscribe = quickFileSearchController.subscribe((state) => {
      const files = state.batches.find((batch) => batch.providerId === "local-known-files");
      if (inputAt === undefined || state.request?.query !== query || !files?.complete) {
        return;
      }
      if (finishedAt !== undefined) {
        return;
      }
      finishedAt = performance.now();
      result = {
        candidateCount: files.candidateCount,
        matches: Number(files.statusMessage?.match(/^\d[\d,.\s]*/)?.[0].replace(/[^\d]/g, "")),
        shown: files.resultCount,
        ranking: state.results
          .filter((row) => row.kind === "file")
          .map((row) => [row.path, row.matchRanges]),
      };
    });
    input.addEventListener("input", onInput, true);
  });
}

async function sample(session, query, expected, count) {
  const { browser, page } = session;
  await page.key("t");
  if (!(await page.waitFor(`document.activeElement?.matches(${JSON.stringify(INPUT)})`))) {
    throw new Error("Quick Search did not focus its query field");
  }
  await page.evaluate(
    `(${observeSearch})(${JSON.stringify(query)}, ${JSON.stringify(INPUT)}, ${JSON.stringify(FILE_ROW)}, ${TIMEOUT_MS})`,
  );
  await browser.page.send("Input.insertText", { text: query });
  const { ranking, ...timing } = await page.evaluate(
    "window.filenameSearchSample",
    TIMEOUT_MS + 2000,
  );
  await page.key("Escape");
  if (
    !(await page.waitFor(
      `document.activeElement && !document.activeElement.matches(${JSON.stringify(INPUT)})`,
    ))
  ) {
    throw new Error("Quick Search did not close");
  }
  if (timing.matches !== expected || timing.candidateCount !== count || !timing.shown) {
    throw new Error(`Unexpected file matches or catalog coverage: ${JSON.stringify(timing)}`);
  }
  return {
    ...timing,
    firstVisibleMs: Number(timing.firstVisibleMs.toFixed(1)),
    completeMs: Number(timing.completeMs.toFixed(1)),
    rankingHash: createHash("sha256").update(JSON.stringify(ranking)).digest("hex"),
  };
}

async function openSession(condition, corpus, home, count) {
  const build = buildProvenance(condition.metab);
  const server = await startServer(condition.metab, corpus, home);
  let browser;
  try {
    browser = await launchBrowser({ profileDir: path.join(home, "chrome") });
    const page = driver(browser);
    await page.navigate(`${server.origin}/view/`);
    if (
      !(await page.waitFor(
        `typeof knownFileCatalog !== "undefined" && knownFileCatalog?.snapshot()?.complete === true && quickFileSearchController`,
        180_000,
      ))
    ) {
      throw new Error("The resident browser catalog did not finish warming");
    }
    const coverage = await page.evaluate(`(() => {
      const { complete, files, truncated } = knownFileCatalog.snapshot();
      return { complete, files: files.length, truncated };
    })()`);
    if (!coverage.complete || coverage.truncated || coverage.files !== count) {
      throw new Error(`Unexpected warmed catalog: ${JSON.stringify(coverage)}`);
    }
    return { server, browser, page, build, coverage, condition };
  } catch (error) {
    await browser?.close();
    await server.stop();
    throw error;
  }
}

const { values } = parseArgs({
  options: {
    condition: { type: "string", multiple: true },
    files: { type: "string", default: String(CATALOG_SIZE) },
    runs: { type: "string", default: String(TRIALS) },
    query: { type: "string", default: QUERY },
  },
});
const conditions = (values.condition ?? []).map(parseCondition);
if (
  conditions.length < 1 ||
  conditions.length > 2 ||
  new Set(conditions.map((c) => c.label)).size !== conditions.length
) {
  throw new Error("Pass one or two distinct --condition NAME=/path/to/metab arguments");
}
const count = positiveInteger("files", values.files);
const trials = positiveInteger("runs", values.runs);
if (values.query !== QUERY && values.query !== "a") {
  throw new Error("Use --query research- or --query a (the dense query)");
}
const expected = values.query === QUERY ? Math.ceil(count / MATCH_EVERY) : count;
const home = fs.mkdtempSync(path.join(os.tmpdir(), "metabrowser-filename-search-"));
const corpus = path.join(home, "files");
const sessions = [];
try {
  makeCorpus(corpus, count);
  for (const condition of conditions) {
    const session = await openSession(
      condition,
      corpus,
      path.join(home, "conditions", condition.label),
      count,
    );
    sessions.push({ ...session, samples: [] });
    await sample(session, values.query, expected, count);
  }
  for (let round = 0; round < trials; round += 1) {
    const ordered = round % 2 === 0 ? sessions : sessions.toReversed();
    for (const session of ordered) {
      session.samples.push(await sample(session, values.query, expected, count));
    }
  }
  if (
    new Set(sessions.flatMap(({ samples }) => samples.map(({ rankingHash }) => rankingHash)))
      .size !== 1
  ) {
    throw new Error("Final filename rows changed between samples");
  }
  const builds = sessions.map(({ condition, browser, build, coverage, samples }) => {
    const end = buildProvenance(condition.metab);
    if (BUILD_FIELDS.some((field) => build[field] !== end[field])) {
      throw new Error(`The ${condition.label} build changed during measurement`);
    }
    return {
      label: condition.label,
      build: Object.fromEntries(BUILD_FIELDS.map((field) => [field, build[field]])),
      chrome: browser.version?.product ?? null,
      coverage,
      firstVisible: stat(samples.map((row) => row.firstVisibleMs)),
      complete: stat(samples.map((row) => row.completeMs)),
      samples,
    };
  });
  const report = {
    scenario: "filename-search/v1",
    query: values.query,
    ...(count === CATALOG_SIZE && values.query === QUERY ? { targetMs: TARGET_MS } : {}),
    host: {
      arch: os.arch(),
      system: `${os.platform()} ${os.release()}`,
      cpu: os.cpus()[0]?.model ?? null,
    },
    builds,
  };
  console.log(JSON.stringify(report, null, 2));
} finally {
  for (const { server, browser } of sessions.reverse()) {
    await browser.close();
    await server.stop();
  }
  fs.rmSync(home, { recursive: true, force: true });
}
