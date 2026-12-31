// A native stack's page in headless Chrome while its stack moves: when the notice of a new
// comparison shows, what it says, and that its button draws the new comparison.
//
//   CHROME_BIN=... CHROME_PROFILES=<dir> STACK_ANSWERS=<file> STACK_MOVED=<file> \
//     [SHOTS_DIR=<dir>] node tests/dom/github-stack-page-notice-chrome.mjs <server base URL>
//
// tests/test_github_stack_page_chrome.py serves the stand-in's home with a fake `gh` whose
// answers are STACK_ANSWERS, where `gh stack` answers #70 as 8, then 10; STACK_MOVED is the
// same answers with #70 as 10 alone. This moves the stack by writing one over the other and
// asking the server to read the stacks again, as the Pulls tab's refresh does, and the page
// reads the move on its own poll:
//
// 1. 8 leaves: the page adopts the new comparison automatically and shows a quiet change
//    note naming #8 with Show earlier comparison.
// 2. The reader scrolls the page, then 8 joins again: the page still adopts the new
//    comparison automatically (interaction never withholds updates), showing "#8 joined
//    the stack." with Show earlier comparison.
// 3. The reader presses Show earlier comparison: the earlier comparison is pinned and
//    Show the new comparison is offered.
// 4. The reader presses Show the new comparison: the latest comparison is drawn and the
//    notice goes.
//
// What the rule decides is the browserless session's (tests/dom/github-stack-page-session.js,
// `answerAction`); this holds the page's glue to it in a real browser: that a press or a wheel
// is what counts as the reader's, that the poll asks `since` the comparison drawn, that the
// notice lands in the status line, and that the button draws again. With SHOTS_DIR it saves a
// screenshot of each step. Each step writes `phase <name> <ms since start>` to stderr.
import fs from "node:fs";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [base] = process.argv.slice(2);
const ANSWERS = process.env.STACK_ANSWERS;
const MOVED = process.env.STACK_MOVED;
if (!base || !process.env.CHROME_BIN || !process.env.CHROME_PROFILES || !ANSWERS || !MOVED) {
  throw new Error(
    "usage: CHROME_BIN CHROME_PROFILES STACK_ANSWERS STACK_MOVED github-stack-page-notice-chrome.mjs <base URL>",
  );
}
const SHOTS = process.env.SHOTS_DIR ?? null;
const started = Date.now();
const phase = (name) => process.stderr.write(`phase ${name} ${Date.now() - started}\n`);
// Each wait's bound: the stacks' refresh through the fake gh, then the page's next poll, at
// the top member's probe interval (5 s, `ATTENDED_PROBE_S` in served_pull.py), on a loaded
// machine. Chrome's start is bounded in chrome-session.mjs.
const STEP_MS = 45000;

const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};

const together = fs.readFileSync(ANSWERS);
const apart = fs.readFileSync(MOVED);

const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});
const measured = {};
try {
  phase("chrome");
  const { evaluate, send } = chrome;
  const pageErrors = [];
  chrome.on("Runtime.exceptionThrown", ({ exceptionDetails }) =>
    pageErrors.push(exceptionDetails.exception?.description ?? exceptionDetails.text),
  );
  await send("Runtime.enable");
  // What the page shows: its members, the status line's words and whether it offers the new
  // comparison, and whether the body's drawing is the one marked before the stack moved.
  const SHOWN = `(() => {
    const page = document.querySelector(".github-pull-stack-page");
    const status = page?.querySelector(".github-pull-status") ?? null;
    const action = status?.querySelector(".github-pull-stack-take") ?? null;
    const drawn = page?.querySelector('.github-pull-body .github-pull-subtab[data-subtab-state="active"] > .github-pull-diff') ?? null;
    return {
      members: [...(page?.querySelectorAll(".github-pull-stack-members .github-pull-stack-member") ?? [])]
        .map((row) => row.innerText.replace(/\\s+/g, " ").trim()),
      status: status === null || status.hidden ? null : status.innerText.replace(/\\s+/g, " ").trim(),
      actionLabel: action === null || action.hidden ? null : action.innerText.replace(/\\s+/g, " ").trim(),
      marked: drawn?.dataset.checkDrawn ?? null,
      ready: drawn !== null && page.querySelector(".github-pull-diff-holding, .github-pull-diff-loading") === null &&
        page.querySelector(".github-pull-summary .diff-summary") !== null,
    };
  })()`;
  const shown = () => evaluate(SHOWN);
  const waitFor = async (expression) => {
    try {
      return await chrome.waitFor(expression, STEP_MS);
    } catch (error) {
      const stack = await evaluate(
        `fetch("/api/plugin/github/stack?number=70", {cache: "no-store"}).then((r) => r.text()).then((t) => t.slice(0, 1500))`,
      );
      throw new Error(
        `${error.message}\nshown: ${JSON.stringify(await shown())}\nstack 70: ${stack}\npage errors: ${pageErrors.join("\n")}`,
      );
    }
  };
  const frames = () =>
    evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))");
  const shot = async (name) => {
    if (SHOTS === null) {
      return;
    }
    await frames();
    const { data } = await send("Page.captureScreenshot", { format: "png" });
    fs.mkdirSync(SHOTS, { recursive: true });
    fs.writeFileSync(path.join(SHOTS, `${name}.png`), Buffer.from(data, "base64"));
  };
  /** Mark the body's drawing, so a step can tell whether the page drew it again. */
  const mark = (name) =>
    evaluate(
      `document.querySelector('.github-pull-stack-page .github-pull-body .github-pull-subtab[data-subtab-state="active"] > .github-pull-diff').dataset.checkDrawn = ${JSON.stringify(name)}`,
    );
  /** Move the stack: the fake gh answers *answers*, and the server reads the stacks again. */
  const move = async (answers) => {
    fs.writeFileSync(ANSWERS, answers);
    const status = await evaluate(
      `fetch("/api/plugin/github/stacks-refresh", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify({retry: true})}).then((r) => r.status)`,
    );
    check("the stacks are read again", status === 200 || status === 202, String(status));
  };
  /** The centre of the element *selector* names, in the viewport. */
  const centre = (selector) =>
    evaluate(`(() => {
      const box = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
      return { x: Math.round(box.left + box.width / 2), y: Math.round(box.top + box.height / 2) };
    })()`);

  await send("Page.navigate", { url: `${base}/stack/70/changes` });
  await waitFor(`(${SHOWN}).ready && (${SHOWN}).members.length === 2`);
  await frames();
  phase("opened");
  measured.opened = await shown();
  await mark("first");

  // 1. 8 leaves: adopted automatically with a quiet change note naming #8.
  await move(apart);
  await waitFor(
    `(${SHOWN}).members.length === 1 && (${SHOWN}).ready && (${SHOWN}).marked === null`,
  );
  phase("auto-adopted-left");
  measured.caught_up = await shown();
  check(
    "when 8 leaves, the new comparison is adopted automatically with a quiet change note",
    measured.caught_up.status?.includes("#8") === true &&
      measured.caught_up.actionLabel === "Show earlier comparison",
    JSON.stringify(measured.caught_up),
  );
  await shot("notice-1-caught-up");

  // 2. The reader scrolls the page, then 8 joins again: still adopted automatically, and
  //    preserves the reader's scrolled anchor position across the replacement (D3).
  //    Shrink the viewport height for this step so the fixture diff genuinely scrolls.
  await mark("second");
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 360,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await frames();
  const paneBox = await centre("[data-kpress-viewport]");
  await send("Input.dispatchMouseEvent", {
    type: "mouseWheel",
    x: paneBox.x,
    y: paneBox.y,
    deltaX: 0,
    deltaY: 240,
  });
  await frames();
  const SCROLL_ANCHOR = `(() => {
    const pane = document.querySelector("[data-kpress-viewport]");
    if (!pane) return null;
    const viewTop = pane.getBoundingClientRect().top;
    const files = [...pane.querySelectorAll(".github-pull-body .diff-file")];
    const tops = files.map((el) => el.getBoundingClientRect().top - viewTop + pane.scrollTop);
    let idx = -1;
    for (let i = 0; i < tops.length && tops[i] <= pane.scrollTop; i += 1) {
      idx = i;
    }
    const anchor = idx >= 0 ? files[idx] : null;
    return {
      scrollTop: Math.round(pane.scrollTop),
      scrollable: pane.scrollHeight > pane.clientHeight + 20,
      file: anchor?.dataset?.filePath ?? anchor?.querySelector?.(".diff-file-path")?.textContent?.trim() ?? null,
      offset: idx >= 0 ? Math.round(pane.scrollTop - tops[idx]) : Math.round(pane.scrollTop),
    };
  })()`;
  const scrollBefore = await evaluate(SCROLL_ANCHOR);
  measured.scroll_before = scrollBefore;
  await move(together);
  await waitFor(
    `(${SHOWN}).members.length === 2 && (${SHOWN}).ready && (${SHOWN}).marked === null && (${SHOWN}).actionLabel === "Show earlier comparison"`,
  );
  await frames();
  const scrollAfter = await evaluate(SCROLL_ANCHOR);
  measured.scroll_after = scrollAfter;
  await send("Emulation.clearDeviceMetricsOverride");
  await frames();
  phase("auto-adopted-after-scroll");
  measured.auto_adopted = await shown();
  check(
    "even after scrolling, a new comparison is adopted automatically with a quiet note naming 8",
    measured.auto_adopted.status?.includes("#8") === true &&
      measured.auto_adopted.actionLabel === "Show earlier comparison",
    JSON.stringify(measured.auto_adopted),
  );
  check(
    "fixture scrolled before auto-adoption",
    Boolean(scrollBefore?.scrollable && scrollBefore.scrollTop > 0),
    JSON.stringify(scrollBefore),
  );
  check(
    "auto-adoption preserves the reader's scrolled place instead of resetting to top",
    scrollAfter !== null &&
      scrollAfter.scrollTop > 0 &&
      (scrollBefore?.file === null ||
        (scrollAfter.file === scrollBefore.file &&
          Math.abs(scrollAfter.offset - scrollBefore.offset) <= 4)),
    JSON.stringify({ scrollBefore, scrollAfter }),
  );
  const asked = await evaluate(
    `performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => name.includes("/api/plugin/github/stack?"))`,
  );
  check(
    "the poll asks since the comparison drawn",
    asked.some((name) => /&since=[0-9a-f]{32}$/.test(name)),
    JSON.stringify(asked.slice(-3)),
  );
  check(
    "the change note is boxed beside its button",
    await evaluate(
      "document.querySelector('.github-pull-stack-take')?.previousElementSibling?.classList.contains('notice') === true",
    ),
  );
  await shot("notice-2-auto-adopted");

  // 3. The reader presses Show earlier comparison: pins the earlier comparison and offers the new one.
  await mark("third");
  const earlierBtn = await centre(".github-pull-status .github-pull-stack-take");
  for (const type of ["mousePressed", "mouseReleased"]) {
    await send("Input.dispatchMouseEvent", {
      type,
      x: earlierBtn.x,
      y: earlierBtn.y,
      button: "left",
      clickCount: 1,
    });
  }
  await waitFor(
    `(${SHOWN}).ready && (${SHOWN}).marked === null && (${SHOWN}).actionLabel === "Show the new comparison"`,
  );
  phase("pinned-earlier");
  measured.offered = await shown();
  check(
    "clicking Show earlier comparison pins the prior comparison and offers Show the new comparison",
    measured.offered.status?.includes("#8") === true &&
      measured.offered.actionLabel === "Show the new comparison",
    JSON.stringify(measured.offered),
  );
  await shot("notice-3-pinned-offer");

  // 4. The reader presses Show the new comparison: latest is drawn, and the notice goes.
  await mark("fourth");
  const take = await centre(".github-pull-status .github-pull-stack-take");
  for (const type of ["mousePressed", "mouseReleased"]) {
    await send("Input.dispatchMouseEvent", {
      type,
      x: take.x,
      y: take.y,
      button: "left",
      clickCount: 1,
    });
  }
  await waitFor(
    `(${SHOWN}).ready && (${SHOWN}).marked === null && (${SHOWN}).actionLabel === null`,
  );
  phase("taken");
  measured.taken = await shown();
  check(
    "the button draws the new comparison and the notice goes",
    measured.taken.status === null && measured.taken.members.length === 2,
    JSON.stringify(measured.taken),
  );
  await shot("notice-4-taken");

  check("no script error on the page", pageErrors.length === 0, pageErrors.join("\n"));
} finally {
  fs.writeFileSync(ANSWERS, together);
  await chrome.close();
}
if (process.env.MEASURE_OUT) {
  fs.writeFileSync(process.env.MEASURE_OUT, `${JSON.stringify(measured, null, 2)}\n`);
}
if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`stack page notice in Chrome: ${checks} checks passed\n`);
