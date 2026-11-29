import assert from "node:assert/strict";
import { renameSync } from "node:fs";
import { setTimeout as pause } from "node:timers/promises";
import { launchChrome } from "./chrome-session.mjs";

const [base, commit, reference, update] = process.argv.slice(2);
const { CHROME_BIN: bin, CHROME_PROFILES: profiles } = process.env;
if (!base || !commit || !reference || !update || !bin || !profiles) {
  throw new Error("needs a server, a checkout fixture, and a Chrome profile");
}

const chrome = await launchChrome(bin, { profiles });
const named = "/tree/branch/main/src/app.txt";
const fixed = `/tree/rev/${commit}/src/app.txt`;
const worktree = "/tree/worktree/src/app.txt";
const pull = "/pull/7/checks";
const pullTree = "/tree/pull/7/";

async function waitFor(expression) {
  const deadline = Date.now() + 20000;
  while (Date.now() < deadline) {
    try {
      if (await chrome.evaluate(expression)) {
        return;
      }
    } catch (error) {
      if (
        !/Runtime\.evaluate: (?:Execution context was destroyed|Cannot find (?:default execution context|context with specified id))/i.test(
          String(error),
        )
      ) {
        throw error;
      }
    }
    await pause(20);
  }
  throw new Error(`Timed out waiting for ${expression}`);
}

async function pathIs(path) {
  await waitFor(`location.pathname === ${JSON.stringify(path)}`);
}

async function fileIs(path, present, absent) {
  await pathIs(path);
  await waitFor(`(() => {
    const preview = document.querySelector("#preview-pane")?.innerText ?? "";
    return preview.split(/\\s+/).includes(${JSON.stringify(present)}) &&
      !preview.split(/\\s+/).includes(${JSON.stringify(absent)});
  })()`);
}

async function open(path) {
  const result = await chrome.send("Page.navigate", { url: base + path });
  assert.equal(result.errorText, undefined);
  await pathIs(path);
}

async function walk(offset, expected) {
  const { currentIndex, entries } = await chrome.send("Page.getNavigationHistory");
  const destination = entries[currentIndex + offset];
  assert.equal(new URL(destination.url).pathname, expected);
  await chrome.send("Page.navigateToHistoryEntry", { entryId: destination.id });
  await pathIs(expected);
}

async function click(element) {
  await waitFor(`Boolean((${element})?.getClientRects().length)`);
  const point = await chrome.evaluate(`(() => {
    const target = ${element};
    target.scrollIntoView({ block: "nearest" });
    const rect = target.getBoundingClientRect();
    return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
  })()`);
  for (const type of ["mousePressed", "mouseReleased"]) {
    await chrome.send("Input.dispatchMouseEvent", {
      type,
      ...point,
      button: "left",
      clickCount: 1,
    });
  }
}

async function chooseBranch(name) {
  await click('document.querySelector("#source-ref-selector .source-ref-selector-toggle")');
  await click(`[...document.querySelectorAll(".source-ref-selector-kinds button")]
    .find(button => button.textContent.trim() === "Branches")`);
  await click(`[...document.querySelectorAll(".source-ref-selector-row")]
    .find(button => button.querySelector(".source-ref-selector-name")?.textContent.trim() === ${JSON.stringify(name)})`);
}

try {
  await chrome.send("Page.enable");
  await open(fixed);
  await fileIs(fixed, "one", "two");
  await chooseBranch("main");
  await fileIs(named, "one", "two");
  await open(worktree);
  await fileIs(worktree, "fixture", "two");

  renameSync(update, reference);
  await walk(-1, named);
  await fileIs(named, "two", "fixture");
  await walk(-1, fixed);
  await fileIs(fixed, "one", "two");
  await walk(1, named);
  await fileIs(named, "two", "fixture");
  await walk(1, worktree);
  await fileIs(worktree, "fixture", "two");

  await open(pull);
  const codeLink = `Array.from(document.querySelectorAll("a[href]"))
    .find(link => link.textContent.trim() === "Browse code")`;
  await waitFor(`(${codeLink})?.pathname === ${JSON.stringify(pullTree)}`);
  await click(codeLink);
  await pathIs(pullTree);
  const codeTree = 'Boolean(document.querySelector("#tree-content .tree-item"))';
  await waitFor(codeTree);
  await walk(-1, pull);
  await waitFor(`(${codeLink})?.pathname === ${JSON.stringify(pullTree)}`);
  await walk(1, pullTree);
  await waitFor(codeTree);

  const untracked = "/tree/worktree/checkout-only.txt";
  await open(untracked);
  await fileIs(untracked, "untracked", "two");
  await chooseBranch("main");
  await pathIs("/tree/branch/main/");
  await waitFor(codeTree);

  const commits = "document.querySelector('.nav-tab-bar .tab-btn[data-tab=\"git\"]')";
  await click(commits);
  await waitFor(
    `(${commits})?.classList.contains("active")
      && document.querySelector(".git-commit-stage")`,
  );
  await chooseBranch("review-base");
  await waitFor(`window.METABROWSER_TREE_SOURCE?.href === "/tree/branch/review-base/"
    && (${commits})?.classList.contains("active")
    && document.querySelector(".git-commit-stage")?.dataset.revision === ${JSON.stringify(commit)}`);
} finally {
  await chrome.close();
}
