// The retry an inventory route's 503 asks for, in a real engine against a live server.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/inventory-retry-chrome.mjs http://127.0.0.1:PORT
//
// CHROME_PROFILES is where Chrome's profile goes (tests/dom/chrome-session.mjs);
// tests/test_inventory_retry_chrome.py owns it and removes it.
//
// The page's root tree reads are answered here, over the DevTools Protocol, with the
// server's own 503 envelope (src/metabrowser/inventory_moved.py) until a scenario lets
// them through. What the browserless session (tests/dom/inventory-retry-session.js)
// stands in for, this runs for real: the asset loader fetches inventory-retry.js at its
// address after the first 503 and not before; the status line is one line the Files
// band's width, in the band's muted ink; and a load whose retries run out leaves the
// server's sentence in the panel, over which the band gives way.
import { launchChrome } from "./chrome-session.mjs";

const base = process.argv[2];
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// The server's sentence for each code, as `InventoryOutcome.payload` writes it
// (inventory_moved.py).
const ENVELOPES = {
  inventory_provider_failed: "The inventory provider failed while this answer was read",
  inventory_version_moved: "Inventory changed while this answer was read",
};

/** Whether *url* is the root tree's load: not a folder's, a summary, or a grouping. */
function isRootTreeLoad(url) {
  const parsed = new URL(url);
  return (
    parsed.pathname === "/api/tree" &&
    !parsed.searchParams.has("path") &&
    !parsed.searchParams.has("group_by") &&
    parsed.searchParams.get("depth") !== "0"
  );
}

// What the page shows, read in the page.
const READ = `(() => {
  const band = document.getElementById("nav-metadata-files");
  if (!band || !document.body) {
    return { note: null, rows: 0, alert: null, bandShown: false, retryLoads: [], maxAttempts: null };
  }
  const note = band.querySelector(".inventory-retry-note");
  const probe = document.createElement("span");
  probe.style.color = "var(--muted)";
  document.body.append(probe);
  const muted = getComputedStyle(probe).color;
  probe.remove();
  const alert = document.querySelector("#tree-content > [role='alert']");
  const loads = performance
    .getEntriesByType("resource")
    .filter((entry) => entry.name.includes("inventory-retry"));
  const domReady = performance.getEntriesByType("navigation")[0]?.domContentLoadedEventStart ?? 0;
  return {
    note: note
      ? {
          text: note.textContent,
          role: note.getAttribute("role"),
          inkIsMuted: getComputedStyle(note).color === muted,
          oneLine: note.getBoundingClientRect().height <= 2 * parseFloat(getComputedStyle(note).lineHeight || "20"),
          widthOfBand: Math.abs(note.getBoundingClientRect().width - band.getBoundingClientRect().width) <= 1,
        }
      : null,
    rows: document.querySelectorAll("#tab-files .tree-item").length,
    alert: alert ? alert.textContent : null,
    bandShown: band ? getComputedStyle(band).display !== "none" : false,
    retryLoads: loads.map((entry) => ({
      fromStatic: new URL(entry.name).pathname.startsWith("/static/"),
      afterDomReady: entry.startTime >= domReady,
    })),
    maxAttempts: window.MetabrowserInventoryRetry?.limits.maxAttempts ?? null,
  };
})()`;

async function waitFor(browser, predicate, label, ms = 10000) {
  const deadline = Date.now() + ms;
  let last = null;
  while (Date.now() < deadline) {
    last = await browser.evaluate(READ);
    if (predicate(last)) {
      return last;
    }
    await sleep(50);
  }
  failures.push(`${label}: timed out; last seen ${JSON.stringify(last)}`);
  return last;
}

async function main() {
  const bin = process.env.CHROME_BIN;
  const profiles = process.env.CHROME_PROFILES;
  if (!bin || !profiles || !base) {
    throw new Error("CHROME_BIN, CHROME_PROFILES, and a server address are required");
  }
  const browser = await launchChrome(bin, { profiles });
  try {
    await browser.send("Page.enable");
    await browser.send("Network.enable");
    await browser.send("Network.setCacheDisabled", { cacheDisabled: true });
    // How the next root tree loads are answered: each an envelope's code and its
    // Retry-After, or null to let the load through to the server.
    let script = [];
    let rootLoads = 0;
    browser.on("Fetch.requestPaused", async (params) => {
      try {
        if (!isRootTreeLoad(params.request.url) || script.length === 0) {
          await browser.send("Fetch.continueRequest", { requestId: params.requestId });
          return;
        }
        rootLoads += 1;
        const [code, retryAfter] = script.length > 1 ? script.shift() : script[0];
        if (code === null) {
          await browser.send("Fetch.continueRequest", { requestId: params.requestId });
          return;
        }
        const body = JSON.stringify({ error: ENVELOPES[code], code, retry_after_s: retryAfter });
        await browser.send("Fetch.fulfillRequest", {
          requestId: params.requestId,
          responseCode: 503,
          responseHeaders: [
            { name: "Content-Type", value: "application/json" },
            { name: "Retry-After", value: String(retryAfter) },
          ],
          body: Buffer.from(body, "utf8").toString("base64"),
        });
      } catch (error) {
        failures.push(`interception failed: ${error?.stack || error}`);
      }
    });
    await browser.send("Fetch.enable", {
      patterns: [{ urlPattern: "*/api/tree*", requestStage: "Request" }],
    });

    // A provider being replaced: two answers ask for a retry, the third reaches the server.
    script = [
      ["inventory_provider_failed", 1],
      ["inventory_provider_failed", 1],
      [null, 0],
    ];
    await browser.send("Page.navigate", { url: `${base}/view/` });
    const busy = await waitFor(browser, (seen) => seen.note !== null, "the busy line shows");
    check(
      "a wait after an unanswered retry says the index is busy",
      busy.note?.text === "The folder’s index is busy; retrying…",
      JSON.stringify(busy.note),
    );
    check(
      "the line is a status, one line the band's width in the band's muted ink",
      busy.note?.role === "status" &&
        busy.note.inkIsMuted &&
        busy.note.widthOfBand &&
        busy.note.oneLine,
      JSON.stringify(busy.note),
    );
    check(
      "the retry's bundle was fetched once, after the page's scripts ran",
      busy.retryLoads.length === 1 &&
        busy.retryLoads[0].fromStatic &&
        busy.retryLoads[0].afterDomReady,
      JSON.stringify(busy.retryLoads),
    );
    const painted = await waitFor(
      browser,
      (seen) => seen.rows > 0 && seen.note === null,
      "the tree paints and the line goes",
    );
    check("the tree paints once a retry is answered", painted.rows > 0, JSON.stringify(painted));
    check("the root tree was asked for three times", rootLoads === 3, String(rootLoads));

    // A version that keeps moving: every answer asks again at once, until the attempts end.
    rootLoads = 0;
    script = [["inventory_version_moved", 0]];
    await browser.send("Page.navigate", { url: `${base}/view/` });
    const ended = await waitFor(browser, (seen) => seen.alert !== null, "the failure shows");
    check(
      "a load whose retries run out shows the server's sentence and the one remedy",
      ended.alert === `${ENVELOPES.inventory_version_moved}. Reload the page to try again.`,
      JSON.stringify(ended.alert),
    );
    check(
      "the band gives way to the failure, with no status line left",
      !ended.bandShown && ended.note === null,
      JSON.stringify(ended),
    );
    check(
      "the root tree was asked for once, then once for each attempt",
      ended.maxAttempts !== null && rootLoads === 1 + ended.maxAttempts,
      `${rootLoads} loads, ${ended.maxAttempts} attempts`,
    );
  } finally {
    await browser.close();
  }
}

main()
  .catch((error) => {
    failures.push(`inventory retry session threw: ${error?.stack || error}`);
  })
  .then(() => {
    if (failures.length > 0) {
      console.error(failures.join("\n"));
      process.exitCode = 1;
    } else {
      console.log(`inventory retry in Chrome: ${checks} checks passed`);
    }
  });
