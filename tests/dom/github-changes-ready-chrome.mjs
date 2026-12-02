// A pull request's Changes is ready before its key, in headless Chrome against a live `metab`
// server serving a checkout of the GitHub stand-in.
//
//   CHROME_BIN=... CHROME_PROFILES=<dir> node tests/dom/github-changes-ready-chrome.mjs <base URL>
//
// tests/test_github_changes_ready_chrome.py serves the checkout with a fake `gh`, owns the profile
// directory, and stops this process's whole group, Chrome included, however the run ends
// (tests/process_group.py).
//
// Pull request 7's page is opened by its address and left to settle: its comparison read, its
// first screen's rendered Markdown asked for, and the diff plugin's on-demand modules loaded, which
// the page warms with its comparison (`preloadChanges` in builtin_plugins/diff/index.js). Then the
// key `g` opens Changes. From that key to the diff's first paint the page makes no request for a
// module of the diff plugin, for the comparison, or for rendered Markdown: what Changes waits on is
// the browser's own work. (Its File type counts, `view=types`, are asked for as the diff mounts
// and nothing waits on them.) One line of JSON goes to stdout: the requests the key was followed
// by, and the milliseconds from the key to the first paint, which is printed and not judged, as
// timing on a loaded runner is not a property of the code.
import { launchChrome } from "./chrome-session.mjs";

const [base] = process.argv.slice(2);
if (!base || !process.env.CHROME_BIN || !process.env.CHROME_PROFILES) {
  throw new Error("usage: CHROME_BIN CHROME_PROFILES github-changes-ready-chrome.mjs <base>");
}
// One page load; a loaded machine has needed several seconds for one.
const STEP_MS = 30000;

const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
});
try {
  await chrome.send("Page.enable");
  await chrome.send("Network.enable");
  /** @type {string[]} */
  const requests = [];
  chrome.on("Network.requestWillBeSent", (params) => {
    requests.push(new URL(params.request.url).pathname + new URL(params.request.url).search);
  });
  await chrome.send("Page.navigate", { url: `${base}/pull/7` });
  await chrome.waitFor(`document.querySelector(".github-pull") !== null`, STEP_MS);
  // Settled: the comparison's first screen of Markdown is read, which the page asks for last, once
  // the browser is idle, and the diff plugin's modules are loaded.
  const asked = (/** @type {string} */ part) => requests.some((url) => url.includes(part));
  const deadline = Date.now() + STEP_MS;
  while (
    !(
      asked("/api/plugin/github/pull-rendered-diff") &&
      asked("diff-type-filter.js") &&
      asked("diff-view-file.js")
    )
  ) {
    if (Date.now() > deadline) {
      throw new Error(`the page did not read ahead; its requests:\n${requests.join("\n")}`);
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  // The reads are on the wire: let them end, and the page go quiet.
  await new Promise((resolve) => setTimeout(resolve, 1000));
  const before = requests.length;
  await chrome.evaluate(`window.__keyAt = performance.now(); window.__painted = null;
    new MutationObserver((_, observer) => {
      const host = document.querySelector(".github-pull-diff");
      if (host && !host.classList.contains("github-pull-diff-holding") && host.querySelector(".diff-file-view")) {
        window.__painted = performance.now() - window.__keyAt;
        observer.disconnect();
      }
    }).observe(document.body, { subtree: true, childList: true, attributes: true });`);
  await chrome.send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "g",
    code: "KeyG",
    text: "g",
    windowsVirtualKeyCode: 71,
  });
  await chrome.send("Input.dispatchKeyEvent", {
    type: "keyUp",
    key: "g",
    code: "KeyG",
    windowsVirtualKeyCode: 71,
  });
  await chrome.waitFor(`window.__painted !== null`, STEP_MS);
  const painted = await chrome.evaluate(`window.__painted`);
  const after = requests.slice(before);
  const late = after.filter(
    (url) =>
      /\/plugin-static\/diff\//.test(url) ||
      /\/api\/plugin\/github\/pull-rendered-diff/.test(url) ||
      (/\/api\/plugin\/github\/pull-comparison/.test(url) && !url.includes("view=types")),
  );
  process.stdout.write(
    `${JSON.stringify({ path: await chrome.evaluate("location.pathname"), late, paintedMs: Math.round(painted) })}\n`,
  );
} finally {
  await chrome.close();
}
