// Stack status boxes and shared loading states in the production page. The stack route
// alone is scripted through CDP; the server, shell, styles, polling and navigation are real.
import fs from "node:fs";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [base] = process.argv.slice(2);
if (!base || !process.env.CHROME_BIN || !process.env.CHROME_PROFILES) {
  throw new Error("usage: CHROME_BIN CHROME_PROFILES github-stack-status-chrome.mjs <base>");
}
let readFailure = false;
let posts = 0;
const failures = [];
let checks = 0;
// The Pulls navigation can independently be adding rows while a stack settles.
const findStackProgress =
  "document.querySelector('.github-pull-stack-page :is(.mb-loading-block, .mb-loading-mark)')";
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}: ${detail}`);
  }
};
const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});
const measured = {};
try {
  const { send, evaluate } = chrome;
  const waitFor = async (expression) => {
    try {
      return await chrome.waitFor(expression, 45000);
    } catch (failure) {
      throw new Error(
        `${failure.message}\n${JSON.stringify(await evaluate(`({body: document.body?.innerText, progress: ${findStackProgress}?.outerHTML ?? null, errors: window.stackStatusErrors ?? []})`))}\n${errors.join("\n")}`,
      );
    }
  };
  const errors = [];
  chrome.on("Runtime.exceptionThrown", ({ exceptionDetails }) =>
    errors.push(exceptionDetails.exception?.description ?? exceptionDetails.text),
  );
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Page.navigate", { url: `${base}/stack/70/changes` });
  await waitFor(
    "document.querySelector('.github-pull-body .github-pull-subtab[data-subtab-state=\"active\"] > .github-pull-diff') !== null",
  );
  const current = await evaluate(`fetch("/api/plugin/github/stack?number=70").then(r => r.json())`);
  if (current.comparison === null) {
    throw new Error("the stand-in's current stack has no comparison");
  }
  const pending = {
    ...current,
    state: "pending",
    comparison: null,
    pending: [8, 10],
    lacking: [],
    members: current.members.map((member) => ({
      ...member,
      head: null,
      pending: true,
      fetching: member.number === 8,
    })),
  };
  let answer = pending;
  const intercepted = new Set();

  chrome.on("Fetch.requestPaused", ({ requestId, request }) => {
    intercepted.add(request.url);
    const route = new URL(request.url).pathname;
    if (route !== "/api/plugin/github/stack" && route !== "/api/plugin/github/pull-refresh") {
      void send("Fetch.continueRequest", { requestId }).catch((error) =>
        errors.push(String(error)),
      );
      return;
    }
    const refreshing = route === "/api/plugin/github/pull-refresh";
    if (refreshing) {
      posts += 1;
    }
    void send("Fetch.fulfillRequest", {
      requestId,
      responseCode: refreshing ? 202 : readFailure ? 503 : 200,
      responseHeaders: [{ name: "content-type", value: "application/json" }],
      body: Buffer.from(JSON.stringify(refreshing ? {} : answer)).toString("base64"),
    }).catch((error) => errors.push(String(error)));
  });
  await send("Fetch.enable", {
    patterns: [
      // CDP treats a bare ? as a wildcard, which also catches sibling stacks routes.
      { urlPattern: `${base}/api/plugin/github/stack\\?number=70`, requestStage: "Request" },
      {
        urlPattern: `${base}/api/plugin/github/stack\\?number=70&since=*`,
        requestStage: "Request",
      },
      { urlPattern: `${base}/api/plugin/github/pull-refresh`, requestStage: "Request" },
    ],
  });
  const siblingStacks = await evaluate("fetch('/api/plugin/github/stacks').then(r => r.json())");
  check(
    "the sibling stacks route reaches the real server without interception",
    Array.isArray(siblingStacks.stacks) && !intercepted.has(`${base}/api/plugin/github/stacks`),
    JSON.stringify(siblingStacks),
  );
  await send("Page.addScriptToEvaluateOnNewDocument", {
    source: `window.stackLoadingFirstPaint = null;
      new MutationObserver(() => {
        const row = document.querySelector('.github-pull-body > .mb-loading-block');
        if (row && window.stackLoadingFirstPaint === null) {
          window.stackLoadingFirstPaint = getComputedStyle(row).visibility;
        }
      }).observe(document, {childList: true, subtree: true});`,
  });
  const inspect = () =>
    evaluate(`(() => {
    const page = document.querySelector('.github-pull-stack-page');
    const progress = page?.querySelector(':is(.mb-loading-block, .mb-loading-mark)');
    const glyph = progress?.firstElementChild;
    return {
      boxes: [...(page?.querySelectorAll('.github-pull-stack-notice-row > .notice') ?? [])].map(n => ({
        text: n.textContent, severity: n.dataset.severity ?? null,
        color: getComputedStyle(n).color,
        border: getComputedStyle(n).borderTopColor,
        ground: getComputedStyle(n).backgroundColor,
        links: [...n.querySelectorAll('a')].map(a => a.getAttribute('href')),
      })),
      progress: progress ? {
        role: progress.getAttribute('role'), text: progress.innerText,
        name: progress.getAttribute('aria-label'),
        animation: getComputedStyle(glyph).animationName,
        visibility: getComputedStyle(progress).visibility,
        inBody: progress.parentElement.classList.contains('github-pull-body'),
        width: progress.getBoundingClientRect().width,
        height: progress.getBoundingClientRect().height,
        same: progress === window.stackProgressBeforePoll,
      } : null,
      firstPaint: window.stackLoadingFirstPaint,
      overflow: page ? page.scrollWidth > page.clientWidth : null,
      bodyBusy: page?.getAttribute('aria-busy'),
      retry: !!page?.querySelector('.notice-row > .github-pull-remedy'),
      rootInk: getComputedStyle(document.documentElement).getPropertyValue('--text').trim(),
      drawn: !!page?.querySelector('.github-pull-body .github-pull-subtab[data-subtab-state="active"] > .github-pull-diff'),
    };
  })()`);
  const frames = () =>
    evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))");
  const shot = async (name) => {
    if (!process.env.SHOTS_DIR) {
      return;
    }
    const { data } = await send("Page.captureScreenshot", { format: "png" });
    fs.mkdirSync(process.env.SHOTS_DIR, { recursive: true });
    fs.writeFileSync(path.join(process.env.SHOTS_DIR, `${name}.png`), Buffer.from(data, "base64"));
  };
  await send("Page.reload", { ignoreCache: true });
  await waitFor(`${findStackProgress} !== null`);
  await evaluate(`window.stackProgressBeforePoll = ${findStackProgress}`);
  await waitFor("document.querySelector('.notice-row > .github-pull-remedy') !== null");
  await waitFor(
    "getComputedStyle(document.querySelector('.github-pull-body > .mb-loading-block')).visibility === 'visible'",
  );
  measured.initial = await inspect();
  check(
    "loading waits through the quiet period",
    measured.initial.firstPaint === "hidden",
    JSON.stringify(measured.initial),
  );
  check(
    "polls keep the progress element",
    measured.initial.progress?.same,
    JSON.stringify(measured.initial),
  );
  check(
    "missing content has one accessible shape without loading prose",
    measured.initial.progress?.role === "status" &&
      measured.initial.progress.inBody &&
      measured.initial.progress.text === "" &&
      !!measured.initial.progress.name,
    JSON.stringify(measured.initial),
  );
  check(
    "the failure is a notice next to the loading shape",
    measured.initial.boxes.length === 1 &&
      measured.initial.boxes.some((n) => n.severity === "warning"),
    JSON.stringify(measured.initial),
  );
  check(
    "Retry stays beside its failure while another member loads",
    measured.initial.retry && measured.initial.progress?.visibility === "visible",
    JSON.stringify(measured.initial),
  );
  check(
    "progress does not mark the whole page busy",
    measured.initial.bodyBusy === null,
    JSON.stringify(measured.initial),
  );
  check(
    "the replacement shape reserves space in the body",
    measured.initial.progress?.width > measured.initial.progress?.height &&
      measured.initial.progress?.height > 0,
    JSON.stringify(measured.initial),
  );
  await shot("stack-status-initial");
  const beforeRetry = posts;
  const beforeRetryResources = await evaluate(
    "performance.getEntriesByType('resource').filter(e => e.name.includes('/pull-refresh')).length",
  );
  await evaluate("document.querySelector('.notice-row > .github-pull-remedy').click()");
  await waitFor("document.querySelector('.notice-row > .github-pull-remedy') === null");
  await waitFor(
    `performance.getEntriesByType('resource').filter(e => e.name.includes('/pull-refresh')).length > ${beforeRetryResources}`,
  );
  check(
    "Retry asks for the pending records again",
    posts > beforeRetry,
    `${beforeRetry} -> ${posts}`,
  );

  // The first comparison arrives, then a refresh holds it while members are fetched again.
  const fork = await evaluate(
    "fetch('/api/plugin/github/stack?number=71').then(r => r.json()).then(e => e.members.find(m => m.number === 7))",
  );
  check(
    "another stack reaches the real server without interception",
    fork?.number === 7 && !intercepted.has(`${base}/api/plugin/github/stack?number=71`),
    JSON.stringify(fork),
  );
  const omissions = [7, 11, 12, 13, 14, 15];
  const omittedMembers = omissions.map((number, index) => ({ ...fork, number, place: index + 2 }));
  const members = [
    current.members[0],
    ...omittedMembers,
    { ...current.members.at(-1), place: omittedMembers.length + 2 },
  ];
  const states = Object.fromEntries(
    Object.keys(current.states).map((state) => [
      state,
      members.filter((member) => member.state === state).length,
    ]),
  );
  const drawnMissing = { ...current, members, states, lacking: omissions };
  answer = drawnMissing;
  await waitFor(
    "document.querySelector('.github-pull-body .github-pull-subtab[data-subtab-state=\"active\"] > .github-pull-diff') !== null",
  );
  await waitFor(`${findStackProgress} === null`);
  await evaluate("document.querySelector('.github-pull-body').dataset.statusKept = 'yes'");
  answer = pending;
  await waitFor(
    "document.querySelector('.github-pull-status :is(.mb-loading-block, .mb-loading-mark)') !== null",
  );
  await evaluate(
    `window.stackProgressBeforePoll = ${findStackProgress}; window.omissionLinkBeforePoll = document.querySelector('.github-pull-status .notice a'); window.omissionLinkBeforePoll.focus()`,
  );
  await waitFor("document.querySelector('.github-pull-status .github-pull-remedy') !== null");
  check(
    "an unrelated poll keeps focus on the omission link",
    await evaluate("document.activeElement === window.omissionLinkBeforePoll"),
  );
  measured.held = await inspect();
  check("a refresh keeps the drawn comparison", measured.held.drawn, JSON.stringify(measured.held));
  const warning = measured.held.boxes.find((n) => n.links.length > 0);
  check(
    "all omitted members have local Changes links",
    warning?.links.join(",") ===
      "/pull/7/files,/pull/11/files,/pull/12/files,/pull/13/files,/pull/14/files,/pull/15/files",
    JSON.stringify(warning),
  );
  check(
    "retained-comparison loading survives polls",
    measured.held.progress?.same,
    JSON.stringify(measured.held),
  );
  const quietLive = await evaluate(
    "document.querySelector('.github-pull-stack-page > [aria-live]').textContent",
  );
  check(
    "a fetch update does not announce the unchanged omission again",
    !quietLive.includes("This comparison omits"),
    quietLive,
  );

  for (const scheme of ["light", "dark"]) {
    await send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value: scheme }],
    });
    for (const width of [1280, 375]) {
      await send("Emulation.setDeviceMetricsOverride", {
        width,
        height: 900,
        deviceScaleFactor: 1,
        mobile: false,
      });
      const collapsed = await evaluate(
        "document.querySelector('.container').hasAttribute('data-nav-collapsed')",
      );
      if (collapsed !== (width === 375)) {
        const key = { key: "\\", code: "Backslash", windowsVirtualKeyCode: 220 };
        await send("Input.dispatchKeyEvent", { type: "keyDown", text: "\\", ...key });
        await send("Input.dispatchKeyEvent", { type: "keyUp", ...key });
      }
      await waitFor(
        `document.querySelector('.container').hasAttribute('data-nav-collapsed') === ${width === 375}`,
      );
      await evaluate(
        "Promise.all(document.getAnimations().filter(a => a.effect?.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {})))",
      );
      await frames();
      const painted = await inspect();
      measured[`${scheme}_${width}`] = painted;
      check(
        `${scheme} ${width}: complete boxed notices fit`,
        painted.boxes.length >= 2 && !painted.overflow,
        JSON.stringify(painted),
      );
      const identities = await evaluate(`(() => {
        const page = document.querySelector('.github-pull-stack-page');
        const reference = document.createElement('div'); reference.className = 'notice'; page.append(reference);
        const expected = getComputedStyle(reference);
        const ok = [...page.querySelectorAll('.github-pull-stack-notice-row > .notice')].every(n => {
          const css = getComputedStyle(n);
          return css.color === expected.color && css.backgroundColor === expected.backgroundColor && parseFloat(css.borderTopWidth) > 0;
        }); reference.remove(); return ok;
      })()`);
      check(`${scheme} ${width}: notices share surface and text ink`, identities);
      await shot(`stack-status-${scheme}-${width}`);
    }
  }
  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-reduced-motion", value: "reduce" }],
  });
  await frames();
  measured.reduced = await inspect();
  check(
    "reduced motion leaves a static activity mark",
    measured.reduced.progress?.animation === "none" && measured.reduced.progress.width > 0,
    JSON.stringify(measured.reduced),
  );
  await evaluate(
    "Object.defineProperty(navigator, 'onLine', {configurable: true, value: false}); window.dispatchEvent(new Event('offline'))",
  );
  await waitFor(`${findStackProgress} === null`);
  measured.offline = await inspect();
  check(
    "offline pending work has no animated progress",
    measured.offline.drawn && measured.offline.progress === null,
    JSON.stringify(measured.offline),
  );
  const whileOffline = await evaluate(`${findStackProgress} === null`);
  readFailure = true;
  await evaluate(
    `delete navigator.onLine; window.dispatchEvent(new Event('online')); window.stackProgressImmediatelyOnline = !!${findStackProgress}`,
  );
  check(
    "reconnecting waits for a fresh confirmation",
    whileOffline && !(await evaluate("window.stackProgressImmediatelyOnline")),
  );
  await waitFor(
    "document.querySelector('.github-pull-status').textContent.includes('Could not read this stack.')",
  );
  check("a failed reconnect keeps activity unconfirmed", (await inspect()).progress === null);
  readFailure = false;
  await waitFor(`${findStackProgress} !== null`);
  check("a later successful read reconfirms activity", (await inspect()).progress !== null);
  answer = { ...answer, members: answer.members.map((member) => ({ ...member, fetching: false })) };
  await waitFor(`${findStackProgress} === null`);
  measured.idle = await inspect();
  check(
    "pending idle work has no animated progress",
    measured.idle.progress === null,
    JSON.stringify(measured.idle),
  );
  answer = pending;
  await evaluate("document.querySelector('.notice-row > .github-pull-remedy')?.click()");
  await waitFor(`${findStackProgress} !== null`);
  readFailure = true;
  await waitFor(
    "document.querySelector('.github-pull-status').textContent.includes('Could not read this stack.')",
  );
  measured.unreadable = await inspect();
  check(
    "a failed refresh is boxed while content remains",
    measured.unreadable.drawn &&
      measured.unreadable.boxes.some(
        (n) => n.text === "Could not read this stack." && n.severity === "warning",
      ),
    JSON.stringify(measured.unreadable),
  );
  check(
    "a failed read withdraws unconfirmed activity",
    measured.unreadable.progress === null,
    JSON.stringify(measured.unreadable),
  );
  readFailure = false;
  answer = drawnMissing;
  await waitFor(
    `${findStackProgress} === null && document.querySelectorAll('.github-pull-stack-notice-row > .notice').length === 1`,
  );
  const liveAfterFetch = await evaluate(
    "document.querySelector('.github-pull-stack-page > [aria-live]').textContent",
  );
  check(
    "settled fetching leaves no stale live text beside a steady warning",
    !liveAfterFetch.includes("Fetching") && !liveAfterFetch.includes("Waiting"),
    liveAfterFetch,
  );
  // A retained comparison move auto-adopts with a quiet change note and Show earlier comparison
  // beside Retry; clicking Show earlier comparison pins the prior pair so an expired newer
  // comparison is offered immediately beside Retry while preserving the pinned omissions.
  answer = {
    ...drawnMissing,
    comparison: { ...current.comparison, key: "e".repeat(32), right: current.comparison.left },
    members: pending.members,
    pending: [10],
    lacking: [8],
    moved: { since: current.comparison.key, members: [] },
  };
  await waitFor(
    "document.querySelector('.github-pull-stack-take') !== null && document.querySelector('.github-pull-remedy') !== null",
  );
  const autoControls = await evaluate(
    "[...document.querySelectorAll('.github-pull-status .notice-row > button')].map(b => b.textContent.trim())",
  );
  check(
    "Retry precedes Show earlier comparison in actual DOM order (no inline Details)",
    autoControls.length === 2 &&
      autoControls[0]?.includes("Retry") &&
      autoControls[1]?.includes("Show earlier comparison"),
    JSON.stringify(autoControls),
  );
  await evaluate("document.querySelector('.github-pull-stack-take').click()");
  // Wait for the provisional retention probe to confirm and commit the pin before advancing
  // the fake server to the next (evicted) comparison.
  await waitFor(
    "document.querySelector('.github-pull-stack-take')?.textContent?.includes('Show the new comparison')",
  );
  answer = {
    ...drawnMissing,
    comparison: { ...current.comparison, key: "f".repeat(32), right: current.comparison.left },
    members: pending.members,
    pending: [8, 10],
    lacking: [8],
    moved: null,
  };
  await waitFor(
    "document.querySelector('.github-pull-stack-take')?.textContent?.includes('Show the new comparison') && document.querySelector('.github-pull-remedy') !== null",
  );
  const controls = await evaluate(
    "[...document.querySelectorAll('.github-pull-status .notice-row > button')].map(b => b.textContent.trim())",
  );
  check(
    "Retry precedes Take in actual DOM order (no inline Details)",
    controls.length === 2 &&
      controls[0]?.includes("Retry") &&
      controls[1]?.includes("Show the new comparison"),
    JSON.stringify(controls),
  );
  check(
    "an offered comparison is not described as blocked",
    !(await inspect()).progress &&
      !(await inspect()).boxes.some((n) => n.text.startsWith("Waiting for")),
    JSON.stringify(await inspect()),
  );
  const retained = (await inspect()).boxes.find((n) => n.links.length > 0);
  check(
    "the offer retains the drawn comparison's omissions",
    retained?.links.length === omissions.length,
    JSON.stringify(retained),
  );
  answer = current;
  await waitFor("document.querySelector('.github-pull-status').hidden");
  check("settling removes all transient notices", (await inspect()).boxes.length === 0);
  check("no script errors", errors.length === 0, errors.join("\n"));
} finally {
  await chrome.close();
}
if (process.env.MEASURE_OUT) {
  fs.writeFileSync(process.env.MEASURE_OUT, `${JSON.stringify(measured, null, 2)}\n`);
}
if (failures.length) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`stack status in Chrome: ${checks} checks passed\n`);
