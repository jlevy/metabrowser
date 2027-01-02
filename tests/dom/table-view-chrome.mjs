// The table view, laid out by a real engine: a served folder of delimited files, the
// shell's own page, and headless Chrome.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/table-view-chrome.mjs METAB ROOT PORT STATE_DIR [SHOTS_DIR]
//
// tests/test_table_view_chrome.py writes the folder, owns the profile and STATE_DIR, runs
// this in a process group of its own, which Chrome and the server join, and judges what it
// prints: one JSON line of measurements. With SHOTS_DIR it also saves a screenshot of each
// table.
//
// What it measures is what no browserless DOM computes: that every row of a table is one
// height, one line or two as the table's longest values need, and a longer value is cut
// with its whole text in the shared tooltip, which shows only for a value cut short; that
// the header stays at the top of the grid's own scroll box as it scrolls, and the box,
// not the page, scrolls; that columns the reader chose keep their first column in place
// as they scroll sideways, and default columns too many for the pane hide from the right
// with a note; and that null is drawn in the muted ink, a number right-aligned in tabular
// numerals, and a date in the monospaced face; that a windowed table's print says which
// rows it printed; the browser's own history: that a run of key presses past Chrome's
// bound on history calls (200 in 10 seconds) still lets Enter push the record's address,
// whose Back link returns to the grid where the keys left it, and that a reload returns
// there too; and that the structured kind's Table tab draws a JSON list of records with
// nested values in the shared grid, and shows a mapping or mixed sequence in the
// structured node table. Which rows, columns, and cells exist, what a key does, and what the
// address holds run browserlessly in tests/dom/table-view-session.js.

// Key presses in a run: past the 200 history calls Chrome allows in 10 seconds.
const PRESSES = 260;

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { launchChrome } from "./chrome-session.mjs";

const [metab, root, port, state, shots] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const started = Date.now();
const phase = (name) => process.stderr.write(`phase ${name} ${Date.now() - started}\n`);

async function serve() {
  const server = spawn(
    metab,
    [
      "serve",
      root,
      "--no-open",
      "--port",
      port,
      "--cache-dir",
      path.join(state, "cache"),
      "--config-dir",
      path.join(state, "config"),
    ],
    {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, METABROWSER_LOG_LEVEL: "WARNING", METABROWSER_EVENT_LOG: "0" },
    },
  );
  const exited = new Promise((resolve) => server.once("exit", resolve));
  let output = "";
  await new Promise((resolve, reject) => {
    const bound = setTimeout(() => reject(new Error(`no server: ${output}`)), 30000);
    const read = (chunk) => {
      output += chunk;
      if (output.includes("Serving ") && output.includes(base)) {
        clearTimeout(bound);
        resolve();
      }
    };
    server.stdout.on("data", read);
    server.stderr.on("data", read);
    server.once("exit", () => reject(new Error(`server exited: ${output}`)));
  });
  return {
    async stop() {
      server.kill("SIGTERM");
      await Promise.race([exited, sleep(20000)]);
      if (server.exitCode === null) {
        server.kill("SIGKILL");
        await exited;
      }
    },
  };
}

// In the page: the shown table view's parts.
const VIEW = `window.__t = () => {
  const view = [...document.querySelectorAll(".table-view")].find((node) => node.getClientRects().length > 0);
  return {
    view,
    scroll: view?.querySelector(".table-scroll"),
    q: (selector) => view?.querySelector(selector),
    qa: (selector) => [...(view?.querySelectorAll(selector) ?? [])],
  };
}`;

const ROWS = `(() => {
  const rows = __t().qa("tbody tr:not(.table-spacer)");
  const round = (value) => Math.round(value * 10) / 10;
  const heights = [...new Set(rows.map((row) => round(row.getBoundingClientRect().height)))];
  const line = parseFloat(getComputedStyle(__t().view).getPropertyValue("--table-line-height"));
  const cells = __t().qa(".table-cell");
  const cut = cells.filter((cell) => cell.scrollWidth > cell.clientWidth + 1 || cell.scrollHeight > cell.clientHeight + 1);
  return {
    rows: rows.length,
    heights,
    line,
    lines: __t().q("table").classList.contains("table-lines-2") ? 2 : 1,
    cellHeights: [...new Set(cells.map((cell) => round(cell.getBoundingClientRect().height)))],
    cut: cut.map((cell) => cell.textContent.slice(0, 20)),
  };
})()`;

// Back and Forward cross files in the shell's own document. A Markdown line
// opens Source, a heading opens Document, and the table's filter belongs only
// to the history entry carrying it. Scope every read to the committed host.
async function checkDestinations(browser) {
  const { evaluate, waitFor } = browser;
  const visit = (target) =>
    evaluate(`window.metabrowser.navigation.open(${JSON.stringify(target)}).then(() => true)`);
  const active = `document.querySelector('#preview-pane > [data-surface-state="active"]')`;
  const grid = async (query, count) => {
    await waitFor(`location.pathname === "/view/short.csv" &&
      location.search === "${query ? `?q=${query}` : ""}" &&
      ${active}?.querySelector(".table-search")?.value === "${query}" &&
      ${active}?.querySelectorAll("tbody tr:not(.table-spacer)").length === ${count}`);
  };
  const line = () =>
    waitFor(`location.hash === "#L2" &&
      ${active}?.dataset.activeView === "source" &&
      ${active}?.querySelector('.source-line-numbers[aria-valuenow="2"]') !== null`);
  const heading = () =>
    waitFor(`location.hash === "#install" &&
      ${active}?.dataset.activeView === "rendered" &&
      ${active}?.querySelector("h2#install")?.getBoundingClientRect().height > 0`);
  const source = { path: "guide.md", fragment: "L2" };
  const destination = { path: "guide.md", fragment: "install" };
  await visit({ path: "short.csv", query: "q=Ada" });
  await grid("Ada", 1);
  await visit(source);
  await line();
  await visit({ path: "short.csv" });
  await grid("", 3);
  await evaluate("history.back()");
  await line();
  await evaluate("history.back()");
  await grid("Ada", 1);
  await evaluate("history.forward()");
  await line();
  await evaluate("history.forward()");
  await grid("", 3);
  await visit(destination);
  await heading();
  await visit(source);
  await line();
  await visit(destination);
  await heading();
}

async function main() {
  const profiles = process.env.CHROME_PROFILES;
  if (!process.env.CHROME_BIN || !profiles) {
    throw new Error("CHROME_BIN and CHROME_PROFILES are required");
  }
  const server = await serve();
  phase("server");
  /** @type {Awaited<ReturnType<typeof launchChrome>> | null} */
  let chrome = null;
  const measured = {};
  try {
    // The mouse journey requires hover capability even on runners without a mouse.
    // Chromium defines HOVER_TYPE_HOVER as 2 in pointer_device.h.
    chrome = await launchChrome(process.env.CHROME_BIN, {
      profiles,
      args: ["--blink-settings=primaryHoverType=2,availableHoverTypes=2"],
    });
    phase("chrome");
    await chrome.send("Page.enable");
    await chrome.send("Runtime.enable");
    const problems = [];
    chrome.on("Runtime.exceptionThrown", (p) =>
      problems.push(JSON.stringify(p.exceptionDetails).slice(0, 300)),
    );
    const shot = async (name) => {
      if (!shots) {
        return;
      }
      fs.mkdirSync(shots, { recursive: true });
      const { data } = await chrome.send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(shots, `${name}.png`), Buffer.from(data, "base64"));
    };
    const open = async (address, rows) => {
      await chrome.send("Page.navigate", { url: `${base}/view/${address}` });
      await chrome.evaluate(VIEW);
      await chrome.waitFor(
        `(() => { try { ${VIEW}; return __t().qa("tbody tr:not(.table-spacer)").length >= ${rows}; } catch { return false; } })()`,
      );
      await chrome.evaluate(VIEW);
      await sleep(200);
    };
    const hover = async (selectorExpression) => {
      const box = await chrome.evaluate(
        `(() => { const r = (${selectorExpression}).getBoundingClientRect(); return {x: r.left + 5, y: r.top + r.height / 2}; })()`,
      );
      await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 });
      await sleep(100);
      await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: box.x, y: box.y });
      await sleep(1200);
      return chrome.evaluate(
        `(() => { const tip = document.querySelector(".custom-tooltip"); return tip && getComputedStyle(tip).display !== "none" ? tip.textContent : null; })()`,
      );
    };

    // One line a row: every row one height, a long value cut on its line, its whole text
    // in the tooltip, and no tooltip for a value shown whole.
    await open("short.csv", 3);
    measured.progressPaint = await chrome.evaluate(`(() => {
      const sidebar = document.querySelector("#index-progress");
      const inline = document.createElement("div");
      document.querySelector("#preview-pane").append(inline);
      window.metabrowser.renderIndexProgress(inline, {
        label: "Indexing collection",
        count: 42,
        unit: "file",
        verb: "scanned",
      });
      const paint = (status) => {
        const text = getComputedStyle(status.querySelector(".index-progress-text"));
        const spinner = getComputedStyle(status.querySelector(".index-progress-spinner"));
        return [text.color, text.fontFamily, text.fontSize, text.lineHeight, spinner.width,
          spinner.height, spinner.borderTop, spinner.borderRight, spinner.animationName,
          spinner.animationDuration];
      };
      const equal = JSON.stringify(paint(sidebar)) === JSON.stringify(paint(inline));
      inline.remove();
      return equal;
    })()`);
    measured.short = await chrome.evaluate(ROWS);
    measured.short.tip = await hover(
      `__t().qa(".table-cell").find((cell) => cell.textContent.startsWith("表表"))`,
    );
    measured.short.wholeTip = await hover(
      `__t().qa(".table-cell").find((cell) => cell.textContent === "Ada")`,
    );
    measured.short.paint = await chrome.evaluate(`(() => {
      const probe = document.createElement("span");
      document.body.append(probe);
      const token = (name) => { probe.style.color = "var(" + name + ")"; return getComputedStyle(probe).color; };
      const ink = { muted: token("--muted"), text: token("--text") };
      probe.remove();
      const nullCell = __t().q(".table-cell-null");
      const number = __t().q("td.data-num");
      const date = __t().q(".table-cell.data-literal:not(.table-cell-null)");
      const name = __t().q(".table-cell:not(.data-literal)");
      return {
        nullInk: getComputedStyle(nullCell).color === ink.muted,
        textInk: getComputedStyle(name).color === ink.text,
        numberAlign: getComputedStyle(number).textAlign,
        numberNumerals: getComputedStyle(number).fontVariantNumeric,
        dateFace: getComputedStyle(date).fontFamily !== getComputedStyle(name).fontFamily,
        dateMono: getComputedStyle(date).fontFamily === getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim() || getComputedStyle(date).fontFamily.toLowerCase().includes("mono"),
      };
    })()`);
    await shot("1-short");
    phase("short");
    await checkDestinations(chrome);
    phase("destinations");

    // Two lines a row: a value with more than the column holds wraps to a second line and
    // is cut there.
    await open("long-text.csv", 2);
    measured.twoLines = await chrome.evaluate(ROWS);
    await shot("2-two-lines");
    phase("two-lines");

    // A long table, printed before it has read past its first page: the page says which
    // rows it printed, and the toolbar, with the count, is not printed.
    await open("many.csv", 20);
    await chrome.send("Emulation.setEmulatedMedia", { media: "print" });
    measured.print = await chrome.evaluate(`(() => {
      window.dispatchEvent(new Event("beforeprint"));
      const note = __t().q(".table-print-note");
      const shown = {
        note: note.textContent,
        noteShown: getComputedStyle(note).display !== "none",
        toolbarShown: getComputedStyle(__t().q(".table-toolbar")).display !== "none",
        rows: __t().qa("tbody tr:not(.table-spacer)").length,
      };
      window.dispatchEvent(new Event("afterprint"));
      return shown;
    })()`);
    // A table read past PRINT_MAX_ROWS: the printout draws that many and says so.
    await chrome.send("Emulation.setEmulatedMedia", { media: "" });
    await open("printed.csv", 20);
    measured.printBound = await chrome.evaluate(`(async () => {
      const scroll = __t().scroll;
      const rowPx = __t().q("tbody tr:not(.table-spacer)").getBoundingClientRect().height;
      const held = () => Math.round(__t().q("tbody").getBoundingClientRect().height / rowPx);
      for (let wait = 0; wait < 400 && held() < 2500; wait++) {
        scroll.scrollTop = scroll.scrollHeight;
        await new Promise((resolve) => setTimeout(resolve, 25));
      }
      const heldBefore = held();
      window.dispatchEvent(new Event("beforeprint"));
      const printed = {
        held: heldBefore,
        rows: __t().qa("tbody tr:not(.table-spacer)").length,
        note: __t().q(".table-print-note").textContent,
      };
      window.dispatchEvent(new Event("afterprint"));
      return printed;
    })()`);

    // A long table: the grid's own box scrolls, and its header stays at the box's top.
    measured.sticky = await chrome.evaluate(`(async () => {
      const scroll = __t().scroll;
      const head = __t().q("thead th");
      const pane = document.querySelector(".preview-pane");
      const before = { box: scroll.getBoundingClientRect().top, head: head.getBoundingClientRect().top };
      scroll.scrollTop = 2000;
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const after = { box: scroll.getBoundingClientRect().top, head: head.getBoundingClientRect().top };
      return {
        scrolled: scroll.scrollTop,
        headAtTop: Math.abs(after.head - after.box) < 1,
        headStill: Math.abs(after.head - before.head) < 1,
        boxScrolls: scroll.scrollHeight > scroll.clientHeight,
        paneStill: pane.scrollTop === 0,
        boxInPane: scroll.getBoundingClientRect().bottom <= pane.getBoundingClientRect().bottom + 1,
        firstDrawn: Number(__t().q("tbody tr:not(.table-spacer)").dataset.index),
      };
    })()`);
    await shot("3-sticky");
    phase("sticky");

    // A run of key presses, then Enter: the view writes its place once the keys stop, not
    // a press each, so Chrome still takes the record's push; the Back link returns to the
    // grid at the row and scroll the keys left, and so does a reload.
    await open("many.csv", 20);
    measured.history = await chrome.evaluate(`(async () => {
      const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const until = async (test) => {
        for (let wait = 0; wait < 200 && !test(); wait++) {
          await new Promise((resolve) => setTimeout(resolve, 25));
        }
        return test();
      };
      const calls = { pushState: 0, replaceState: 0 };
      for (const name of Object.keys(calls)) {
        const original = history[name].bind(history);
        history[name] = (...args) => {
          calls[name] += 1;
          return original(...args);
        };
      }
      const press = (key) =>
        document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      __t().q("tbody tr:not(.table-spacer)").focus();
      for (let index = 0; index < ${PRESSES}; index++) {
        press("ArrowDown");
        if (index % 20 === 19) {
          await frames();
        }
      }
      const whilePressing = { ...calls };
      await new Promise((resolve) => setTimeout(resolve, 1000));
      const afterPause = { ...calls };
      const row = Number(document.activeElement.dataset.index);
      press("Enter");
      const opened = await until(() => __t().q(".table-record-title")?.textContent);
      const recordAddress = location.search;
      const scrollBefore = __t().scroll.scrollTop;
      __t().q(".table-back").click();
      await until(() => __t().q(".table-record").hidden);
      await frames();
      return {
        whilePressing,
        afterPause,
        row,
        opened,
        recordAddress,
        backAddress: location.search,
        gridShown: !__t().scroll.hidden && __t().q(".table-record").hidden,
        tabStop: __t().q("tbody tr[tabindex='0']")?.dataset.index ?? null,
        scrollTop: __t().scroll.scrollTop,
      };
    })()`);
    await chrome.evaluate("window.__beforeReload = true");
    await chrome.send("Page.reload", {});
    await chrome.waitFor(
      `(() => { try { ${VIEW}; return !window.__beforeReload && __t().qa("tbody tr:not(.table-spacer)").length >= 20; } catch { return false; } })()`,
    );
    await chrome.evaluate(VIEW);
    await sleep(500);
    measured.reload = await chrome.evaluate(`({
      scrollTop: __t().scroll.scrollTop,
      tabStop: __t().q("tbody tr[tabindex='0']")?.dataset.index ?? null,
    })`);
    phase("history");

    // Default columns too many for the pane hide from the right, with a note; columns the
    // reader chose all show, and the first stays in place as they scroll sideways.
    await open("wide.csv", 2);
    measured.fit = await chrome.evaluate(`({
      headers: __t().qa("thead th").length,
      note: __t().q(".table-fit-note").hidden ? null : __t().q(".table-fit-note").textContent,
      overflows: __t().scroll.scrollWidth > __t().scroll.clientWidth + 1,
    })`);
    // The toolbar keeps its box as the Live pill comes and goes: the controls before it
    // stay put, and once shown it keeps its slot while hidden.
    measured.toolbar = await chrome.evaluate(`(async () => {
      const frame = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const pill = __t().q(".table-live-pill");
      const columns = __t().q(".table-columns-button");
      const note = __t().q(".table-fit-note");
      const bar = __t().q(".table-toolbar");
      const box = () => {
        const at = columns.getBoundingClientRect();
        const noteAt = note.getBoundingClientRect();
        return [at.left, at.top, noteAt.left, noteAt.top, bar.getBoundingClientRect().height].map(Math.round).join(",");
      };
      for (let tries = 0; tries < 100 && pill.hidden; tries += 1) {
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      const pillLive = !pill.hidden;
      const live = box();
      // The watch drops to waiting, as on a reconnect: the pill hides in its slot.
      pill.hidden = true;
      await frame();
      const waiting = box();
      pill.hidden = false;
      await frame();
      const returned = box();
      return { pillLive, live, waiting, returned };
    })()`);
    await shot("4-fit");
    // `cols` names one field a parameter, repeated (docs/plugin-sdk-reference.md, "Table Sources").
    const all = Array.from({ length: 24 }, (_, i) => `cols=column_name_${i + 1}`).join("&");
    await open(`wide.csv?${all}`, 2);
    measured.pinned = await chrome.evaluate(`(async () => {
      const scroll = __t().scroll;
      const first = __t().q("tbody tr:not(.table-spacer) > :first-child");
      const second = __t().q("tbody tr:not(.table-spacer) > :nth-child(2)");
      const before = { first: first.getBoundingClientRect().left, second: second.getBoundingClientRect().left };
      scroll.scrollLeft = 600;
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return {
        headers: __t().qa("thead th").length,
        note: __t().q(".table-fit-note").hidden ? null : __t().q(".table-fit-note").textContent,
        pinned: __t().q("table").classList.contains("table-pinned"),
        scrolledLeft: scroll.scrollLeft,
        firstStill: Math.abs(first.getBoundingClientRect().left - before.first) < 1,
        secondMoved: before.second - second.getBoundingClientRect().left,
      };
    })()`);
    await shot("5-pinned");
    phase("fit");

    // Standalone structured tables use the record grid for record lists and the node
    // table for other shapes.
    const tableTab = async (address) => {
      await chrome.send("Page.navigate", { url: `${base}/view/${address}` });
      await chrome.waitFor(
        `(() => { const pane = document.querySelector("#preview-pane"); const tab = pane?.querySelector('.tab-btn[data-tab="table"]'); if (pane?.dataset.renderedPath !== ${JSON.stringify(address)} || !tab) { return false; } tab.click(); return true; })()`,
      );
      await chrome.evaluate(VIEW);
    };
    const captureCopy = `Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async (value) => { window.__rowCopy = value; } },
      configurable: true,
    })`;
    await tableTab("records.json");
    await chrome.waitFor(
      `(() => { try { ${VIEW}; return __t().qa("tbody tr:not(.table-spacer)").length >= 2; } catch { return false; } })()`,
    );
    await chrome.evaluate(VIEW);
    measured.records = await chrome.evaluate(`({
      tab: document.querySelector('#preview-pane .tab-btn.active')?.dataset.tab ?? null,
      headers: __t().qa("thead th").map((th) => th.textContent.replace("▾", "").trim()).filter(Boolean),
      rows: __t().qa("tbody tr:not(.table-spacer)").length,
    })`);
    await chrome.evaluate(captureCopy);
    await chrome.evaluate(`__t().q('button[aria-label="Copy record 1"]').click()`);
    await chrome.waitFor(`typeof window.__rowCopy === "string"`);
    measured.records.copy = await chrome.evaluate("window.__rowCopy");
    await chrome.evaluate(`__t().q(".table-position").click()`);
    await chrome.waitFor(
      `(() => { try { ${VIEW}; return __t().qa(".table-record-json .structured-tree").length >= 2; } catch { return false; } })()`,
    );
    measured.records.trees = await chrome.evaluate(
      `__t().qa(".table-record-json .structured-tree").map((tree) => tree.textContent.replace(/\\s+/g, " ").trim())`,
    );
    await shot("6-record");
    await chrome.send("Page.navigate", { url: `${base}/view/mapping.json` });
    await chrome.waitFor(
      `(() => { const pane = document.querySelector("#preview-pane"); return pane?.dataset.renderedPath === "mapping.json" && Boolean(pane.querySelector('.structured-node-grid button[aria-label="Copy value"]')); })()`,
    );
    measured.mappingTabs = await chrome.evaluate(
      `[...document.querySelectorAll("#preview-pane .tab-btn")].map((tab) => tab.dataset.tab)`,
    );
    measured.mappingRow = await chrome.evaluate(
      `[...document.querySelectorAll("#preview-pane .structured-node-grid tbody tr > *")].map((cell) => cell.textContent)`,
    );
    assert.ok(await chrome.evaluate('matchMedia("(hover: hover)").matches'), "mouse hover");
    const keyCopy = `document.querySelector('button[aria-label="Copy key"]')`;
    const valueCopy = `document.querySelector('button[aria-label="Copy value"]')`;
    const copyPaint = (copy, opacity, pointerEvents) =>
      `getComputedStyle(${copy}).opacity === "${opacity}" && getComputedStyle(${copy}).pointerEvents === "${pointerEvents}"`;
    await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 2, y: 2 });
    await chrome.waitFor(`${copyPaint(keyCopy, 0, "none")} && ${copyPaint(valueCopy, 0, "none")}`);
    const rowBackground = () =>
      chrome.evaluate(`getComputedStyle(${keyCopy}.closest("tr")).backgroundColor`);
    const restingBackground = await rowBackground();
    for (const [copy, other] of [
      [keyCopy, valueCopy],
      [valueCopy, keyCopy],
    ]) {
      const point = await chrome.evaluate(`(() => {
        const icon = ${copy};
        const label = document.createRange();
        label.selectNode(icon.previousSibling);
        const text = label.getBoundingClientRect();
        const button = icon.getBoundingClientRect();
        return { x: text.left + text.width / 2, y: text.top + text.height / 2,
                 follows: button.left >= text.right - 1 && button.top < text.bottom && button.bottom > text.top };
      })()`);
      assert.ok(point.follows, "the icon sits directly after its field");
      await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: point.x, y: point.y });
      await chrome.waitFor(`${copyPaint(copy, 1, "auto")} && ${copyPaint(other, 0, "none")}`);
      assert.equal(await rowBackground(), restingBackground);
    }
    await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 2, y: 2 });
    await chrome.waitFor(copyPaint(valueCopy, 0, "none"));
    await chrome.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab" });
    await chrome.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab" });
    await chrome.evaluate(`${keyCopy}.focus()`);
    await chrome.waitFor(copyPaint(keyCopy, 1, "auto"));
    await chrome.evaluate(captureCopy);
    measured.mappingCopy = [];
    for (const copy of [keyCopy, valueCopy]) {
      await chrome.evaluate(`delete window.__rowCopy; ${copy}.click()`);
      await chrome.waitFor(`typeof window.__rowCopy === "string"`);
      measured.mappingCopy.push(await chrome.evaluate("window.__rowCopy"));
    }
    await tableTab("mixed.json");
    const mixedGrid = 'document.querySelector("#preview-pane .data-grid")';
    await chrome.waitFor(`${mixedGrid}?.tBodies[0].rows.length === 3`);
    measured.mixed = await chrome.evaluate(
      `[...${mixedGrid}.tBodies[0].rows].map((row) => [...row.cells].map(
        (cell) => cell.querySelector(".structured-branch-preview")?.textContent ?? cell.textContent,
      ))`,
    );
    measured.branchLayout = await chrome.evaluate(`(() => {
      const rows = ${mixedGrid}.tBodies[0].rows;
      const first = rows[0];
      const button = first.querySelector(".structured-branch-toggle");
      const icon = button.querySelector(".toggle-chevron").getBoundingClientRect();
      const box = button.getBoundingClientRect();
      const label = document.createRange();
      const preview = first.querySelector(".structured-branch-preview");
      label.selectNodeContents(preview);
      const style = getComputedStyle(button);
      return {
        usesTableTextSize: style.fontSize === getComputedStyle(button.closest("td")).fontSize,
        iconAfterLabel: label.getBoundingClientRect().right <= icon.left,
        iconCentered: Math.abs((icon.top + icon.bottom - box.top - box.bottom) / 2) <= 1,
        rowHeightMatches: Math.abs(first.getBoundingClientRect().height - rows[2].getBoundingClientRect().height) <= 1,
        flatPointer: style.cursor === "pointer" && style.borderInlineStartWidth === "0px" &&
          style.backgroundColor === "rgba(0, 0, 0, 0)",
      };
    })()`);
    await chrome.send("Emulation.setDeviceMetricsOverride", {
      width: 720,
      height: 840,
      deviceScaleFactor: 1,
      mobile: false,
    });
    // The Markdown host adds KPress's box-sizing cascade around the shared grid.
    await chrome.send("Page.navigate", { url: `${base}/view/copy-fields.md` });
    await chrome.waitFor(
      `document.querySelectorAll('#preview-pane details.kpress-frontmatter[open] tbody button[aria-label^="Copy "]').length >= 4`,
    );
    measured.copyFields = await chrome.evaluate(`(() => {
      const grid = document.querySelector("#preview-pane .structured-node-grid");
      const rows = [...grid.tBodies[0].rows].slice(0, 2);
      const rowHeights = rows.map((row) => row.getBoundingClientRect().height);
      const geometry = rows.map((row) => [...row.cells].map((cell) => {
        const field = cell.querySelector(".structured-node-cell");
        const button = field.querySelector("button");
        const text = document.createRange();
        text.selectNodeContents(field.querySelector(".structured-node-text"));
        const lines = [...text.getClientRects()];
        const clip = field.closest(".structured-row-clip").getBoundingClientRect();
        const icon = button.getBoundingClientRect();
        const box = field.getBoundingClientRect();
        return {
          wraps: lines.at(-1).top > lines[0].top,
          compact: box.right < clip.right - icon.width,
          contained: icon.left >= clip.left - 1 && icon.right <= clip.right + 1
            && icon.top >= clip.top - 1 && icon.bottom <= clip.bottom + 1,
          sized: Math.abs(icon.width - parseFloat(getComputedStyle(field).getPropertyValue("--icon-btn-size"))) <= 1,
          upperRight: Math.abs(icon.top - box.top) <= 1 && Math.abs(icon.right - box.right) <= 1
            && lines.every((line) => line.right <= icon.left + 1),
        };
      }));
      const buttons = rows.flatMap((row) => [...row.querySelectorAll(".icon-btn")]);
      const visible = buttons.every((button) => {
        button.focus();
        return document.activeElement === button && getComputedStyle(button).pointerEvents === "auto";
      });
      return {
        longWrapped: geometry[0].every((cell) => cell.wraps),
        shortFitsOneLine: geometry[1].every((cell) => !cell.wraps),
        shortStaysCompact: geometry[1].every((cell) => cell.compact),
        contained: geometry.flat().every((cell) => cell.contained),
        reservedWidthMatchesIcon: geometry.flat().every((cell) => cell.sized),
        upperRight: geometry.flat().every((cell) => cell.upperRight),
        keyboardVisible: visible,
        heightStable: rows.every((row, index) => row.getBoundingClientRect().height === rowHeights[index]),
      };
    })()`);
    const namedField = (
      key,
    ) => `[...document.querySelectorAll('#preview-pane .structured-node-grid tbody th')].find(
      (cell) => cell.querySelector('.structured-node-text')?.textContent === ${JSON.stringify(key)}
    )`;
    for (const key of ["nest", ...Array.from({ length: 8 }, (_, index) => `depth-${index + 1}`)]) {
      const toggle = `(${namedField(key)})?.parentElement.querySelector(".structured-branch-toggle")`;
      await chrome.waitFor(toggle);
      await chrome.evaluate(
        `if ((${toggle}).getAttribute("aria-expanded") === "false") (${toggle}).click()`,
      );
    }
    await chrome.waitFor(namedField("bottom"));
    measured.deepCopyFits = await chrome.evaluate(`(async () => {
      const cell = (${namedField("bottom")});
      const row = cell.closest("tr");
      await Promise.allSettled(row.getAnimations({subtree: true}).map((motion) => motion.finished));
      const height = row.getBoundingClientRect().height;
      const button = cell.querySelector("button");
      button.focus();
      const icon = button.getBoundingClientRect();
      const clip = cell.querySelector(".structured-row-clip").getBoundingClientRect();
      return icon.left >= clip.left - 1 && icon.right <= clip.right + 1
        && icon.top >= clip.top - 1 && icon.bottom <= clip.bottom + 1
        && document.activeElement === button && getComputedStyle(button).pointerEvents === "auto"
        && row.getBoundingClientRect().height === height;
    })()`);
    await tableTab("previews.json");
    await chrome.waitFor(
      `Boolean(document.querySelector('#preview-pane [aria-label="More… values"]'))`,
    );
    // Preview, count, and chevron stay in one target even when the preview clips.
    measured.previewFit = await chrome.evaluate(`(async () => {
      const rows = () => [...document.querySelectorAll("#preview-pane .structured-node-grid tbody tr")];
      const key = (row) => row.querySelector("th .structured-node-text")?.textContent;
      const named = (name) => rows().find((row) => key(row) === name);
      window.__values = {
        rootKeys: () => rows().map(key).filter((key) => key && !/^\\d+$/.test(key)),
        children: (name) => {
          const keys = [];
          for (let row = named(name)?.nextElementSibling; row && /^\\d+$/.test(key(row)); row = row.nextElementSibling) {
            keys.push(Number(key(row)));
          }
          return keys;
        },
        named,
      };
      const tiny = named("tiny");
      const long = named("long");
      for (const row of [tiny, long]) {
        const opener = row.querySelector(".structured-branch-toggle");
        if (opener.getAttribute("aria-expanded") === "true") opener.click();
      }
      const body = tiny.closest("tbody");
      await Promise.allSettled(body.getAnimations({subtree:true}).filter((flight) =>
        "transitionProperty" in flight).map((flight) => flight.finished));
      const tinyCount = tiny.querySelector(".structured-branch-count");
      const small = tiny.querySelector(".structured-branch-preview");
      const preview = long.querySelector(".structured-branch-preview");
      const count = long.querySelector(".structured-branch-count");
      const button = long.querySelector(".structured-branch-toggle");
      const chevron = button.querySelector(".toggle-chevron").getBoundingClientRect();
      const countBox = count.getBoundingClientRect();
      const control = button.getBoundingClientRect();
      const cell = button.closest("td").getBoundingClientRect();
      const ink = document.createElement("span");
      ink.style.color = "var(--muted)";
      count.after(ink);
      const countMuted = getComputedStyle(count).color === getComputedStyle(ink).color;
      ink.remove();
      return {
        tinyWhole: small.getClientRects().length > 0 && small.textContent === "[1, 2]" && small.scrollWidth <= small.clientWidth,
        tinyCountShown: tinyCount.getBoundingClientRect().width > 0 && tinyCount.innerText === "(2 items)",
        completeLongPreview: !preview.textContent.includes("…"),
        longClipped: preview.scrollWidth > preview.clientWidth,
        noDuplicateTooltip: !button.hasAttribute("data-tip-text") && !button.hasAttribute("title"),
        longCountShown: countBox.width > 0 && count.innerText === "(1 item)",
        countFits: countBox.left >= preview.getBoundingClientRect().right && countBox.right <= cell.right,
        controlFitsAfterCount: chevron.left >= countBox.right && control.right <= cell.right,
        oneControl: preview.closest("button") === button && count.closest("button") === button,
        countMuted,
      };
    })()`);
    const valuesControl = (label) =>
      `document.querySelector('#preview-pane button[aria-label="${label}"]')`;
    const clickValues = async (label, text) => {
      const button = valuesControl(label);
      assert.equal(await chrome.evaluate(`${button}?.innerText.trim()`), text, label);
      await chrome.evaluate(`${button}.click()`);
    };
    const children = (name) => `window.__values.children("${name}")`;
    const indices = (start, count) => Array.from({ length: count }, (_, i) => start + i);
    const firstRootPage = [
      "tiny",
      "long",
      "small",
      "large",
      ...indices(0, 12).map((i) => `sibling-${i}`),
    ];
    assert.deepEqual(await chrome.evaluate("window.__values.rootKeys()"), firstRootPage);
    for (const [name, count] of [
      ["small", 9],
      ["large", 142],
    ]) {
      assert.deepEqual(await chrome.evaluate(children(name)), []);
      const branch = `window.__values.named("${name}").querySelector(".structured-branch-toggle")`;
      if (name === "small") {
        await chrome.evaluate(`${branch}.querySelector(".structured-branch-preview").click()`);
      } else {
        await chrome.evaluate(`${branch}.focus()`);
        const enter = { key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 };
        await chrome.send("Input.dispatchKeyEvent", {
          type: "keyDown",
          ...enter,
          text: "\r",
          unmodifiedText: "\r",
        });
        await chrome.send("Input.dispatchKeyEvent", { type: "keyUp", ...enter });
      }
      const length = Math.min(count, 16);
      await chrome.waitFor(`${children(name)}.length === ${length}`);
      assert.deepEqual(await chrome.evaluate(children(name)), indices(0, length));
    }
    assert.equal(await chrome.evaluate(valuesControl("More… in small")), null);
    const continuation = await chrome.evaluate(`(async () => {
      const button = ${valuesControl("More… in large")};
      const ellipsis = button.previousElementSibling;
      const child = window.__values.named("large").nextElementSibling;
      const flights = [child, button.closest("tr")].flatMap((row) => row.getAnimations({ subtree: true }));
      await Promise.allSettled(flights.filter((flight) => "transitionProperty" in flight).map((flight) => flight.finished));
      const glyph = ellipsis.getBoundingClientRect();
      const more = button.getBoundingClientRect();
      const childKey = child.querySelector("th .structured-node-text").getBoundingClientRect();
      return {
        marker: ellipsis.textContent,
        separate: !ellipsis.closest("button") && glyph.width > 0 && glyph.right <= more.left,
        leftOffset: glyph.left - childKey.left,
        extraRowHeight: button.closest("tr").getBoundingClientRect().height - child.getBoundingClientRect().height,
      };
    })()`);
    assert.equal(continuation.marker, "…");
    assert.ok(continuation.separate);
    assert.ok(Math.abs(continuation.leftOffset) <= 1, JSON.stringify(continuation));
    assert.ok(continuation.extraRowHeight <= 1, JSON.stringify(continuation));
    await chrome.evaluate(
      'window.__firstLargeChild = window.__values.named("large").nextElementSibling',
    );
    for (const count of [32, 64, 128, 142]) {
      await clickValues("More… in large", "More…");
      await chrome.waitFor(`${children("large")}.length === ${count}`);
      assert.deepEqual(await chrome.evaluate(children("large")), indices(0, count));
      assert.deepEqual(await chrome.evaluate(children("small")), indices(0, 9));
    }
    assert.equal(await chrome.evaluate(valuesControl("More… in large")), null);
    for (const count of [32, 64, 72]) {
      await clickValues("More… values", "More…");
      await chrome.waitFor(`window.__values.rootKeys().length === ${count}`);
      assert.deepEqual(await chrome.evaluate("window.__values.rootKeys()"), [
        ...firstRootPage,
        ...indices(12, count - 16).map((i) => `sibling-${i}`),
      ]);
    }
    assert.equal(await chrome.evaluate(valuesControl("More… values")), null);
    assert.equal(
      await chrome.evaluate(
        'window.__values.named("large").nextElementSibling === window.__firstLargeChild',
      ),
      true,
    );
    await chrome.send("Page.navigate", { url: `${base}/view/frontmatter.md` });
    const frontmatter = "details.kpress-frontmatter";
    const chooseExcerptTab = (section, label) =>
      chrome.evaluate(`[...(${section}).querySelectorAll('[role="tab"]')].find(
        (tab) => tab.textContent === ${JSON.stringify(label)}
      ).click()`);
    const frontGrid = `document.querySelector("${frontmatter} .data-grid")`;
    const rowNamed = (name) =>
      `[...document.querySelectorAll("${frontmatter} .data-grid tbody tr")].find(
        (candidate) => candidate.querySelector("th")?.textContent === ${JSON.stringify(name)}
      )`;
    await chrome.waitFor(`Boolean((${rowNamed("slot")})?.querySelector(".disclosure-toggle"))`);
    measured.initialFrontmatter = await chrome.evaluate(`({
      keys: [...${frontGrid}.tBodies[0].rows].map((row) => row.cells[0].textContent),
      pickers: document.querySelectorAll("${frontmatter} select").length,
      slotOpen: (${rowNamed("slot")}).querySelector(".disclosure-toggle").getAttribute("aria-expanded"),
      slotPreview: (${rowNamed("slot")}).querySelector(".structured-branch-preview").textContent,
      slotPreviewKeys: [...(${rowNamed("slot")}).querySelectorAll(".structured-branch-preview .tok-key")]
        .map((key) => key.textContent),
    })`);
    await chrome.evaluate(captureCopy);
    await chrome.evaluate(
      `(${rowNamed("slot")}).querySelector('button[aria-label="Copy slot"]').click()`,
    );
    await chrome.waitFor(`typeof window.__rowCopy === "string"`);
    measured.branchCopy = await chrome.evaluate("window.__rowCopy");
    await chrome.evaluate(
      `window.__frontGrid = ${frontGrid}; window.__titleRow = ${rowNamed("title")}`,
    );
    for (const name of ["slot", "roles"]) {
      const row = rowNamed(name);
      await chrome.waitFor(
        `(${row})?.querySelector(".disclosure-toggle")?.getAttribute("aria-expanded") === "false"`,
      );
      await chrome.evaluate(`(${row}).querySelector(".disclosure-toggle").click()`);
    }
    await chrome.waitFor(
      `[...document.querySelectorAll("${frontmatter} .data-grid tbody td")].some((cell) => cell.textContent === "host")`,
    );
    measured.inlineExpansion = await chrome.evaluate(
      `window.__frontGrid === ${frontGrid} && window.__titleRow === ${rowNamed("title")}`,
    );
    // The outer inset must remain in the first step, and mixed mapping and sequence
    // rows must advance by the same distance at every depth.
    measured.nestedIndent = await chrome.evaluate(`(() => {
      const fields = ["person", "section", "slot", "roles", "0"];
      const cells = [...${frontGrid}.querySelectorAll("th[scope=row]")];
      const labels = fields.map((field) => cells.find((cell) => cell.textContent === field)
        .querySelector(".structured-node-text"));
      const left = labels.map((label) => label.getBoundingClientRect().left);
      return {
        rowFontSize: parseFloat(getComputedStyle(labels[0]).fontSize),
        steps: left.slice(1).map((value, index) => value - left[index]),
      };
    })()`);
    measured.frontmatterFits = await chrome.evaluate(
      `${frontGrid}.getBoundingClientRect().right <= document.querySelector("${frontmatter}").getBoundingClientRect().right`,
    );
    await chooseExcerptTab(`document.querySelector("${frontmatter}")`, "Source");
    await chrome.waitFor(
      `Boolean(document.querySelector("${frontmatter} [data-mb-copy-payload]"))`,
    );
    measured.frontmatter = await chrome.evaluate(`(() => {
      const details = document.querySelector("${frontmatter}");
      return {
        firstLine: Number(details.querySelector(".source-excerpt-line").dataset.line),
        copy: details.querySelector("[data-mb-copy-payload]").textContent,
      };
    })()`);
    await chrome.send("Emulation.clearDeviceMetricsOverride");
    const fences = `document.querySelectorAll("details.metabrowser-structured-fence")`;
    const yamlFence = `${fences}[0]`;
    const jsonFence = `${fences}[1]`;
    await chrome.waitFor(`${fences}.length === 2`);
    await chrome.evaluate(`${yamlFence}.querySelector("summary").click()`);
    await chrome.evaluate(`${jsonFence}.querySelector("summary").click()`);
    await chrome.waitFor(
      `Boolean(${yamlFence}.querySelector(".structured-node-grid") && ${jsonFence}.querySelector(".structured-node-grid"))`,
    );
    measured.fencedValues = await chrome.evaluate(
      `[${yamlFence}, ${jsonFence}].map((fence) => fence.querySelector(".structured-branch-preview").textContent)`,
    );
    await chooseExcerptTab(yamlFence, "Source");
    const hasSourceColor = (fence, language) => `(() => {
      const code = ${fence}?.querySelector("pre.source-excerpt > code.language-${language}.hljs");
      const key = code?.querySelector(".hljs-attr");
      const value = code?.querySelector(".hljs-string");
      if (!key || !value) return false;
      const plainColor = getComputedStyle(code).color;
      return getComputedStyle(key).color === plainColor && getComputedStyle(value).color !== plainColor;
    })()`;
    await chrome.waitFor(hasSourceColor(yamlFence, "yaml"));
    await chooseExcerptTab(yamlFence, "Values");
    await chooseExcerptTab(jsonFence, "Tree");
    await chrome.waitFor(`Boolean(${jsonFence}.querySelector(".structured-tree"))`);
    await chooseExcerptTab(jsonFence, "Source");
    await chrome.waitFor(`Boolean(${jsonFence}.querySelector("[data-mb-copy-payload]"))`);
    await chrome.waitFor(hasSourceColor(jsonFence, "json"));
    measured.fencedViews = await chrome.evaluate(`(async () => {
      const json = ${jsonFence};
      const firstLine = Number(json.querySelector(".source-excerpt-line").dataset.line);
      const code = json.querySelector("pre.source-excerpt > code");
      code.style.maxWidth = "18ch";
      const rows = code.querySelectorAll(".source-excerpt-line");
      const wraps = code.scrollWidth <= code.clientWidth + 1 && rows[1].offsetHeight > rows[0].offsetHeight;
      const source = json.querySelector("[data-mb-copy-payload]").textContent;
      const body = json.lastElementChild;
      const own = () => body.getAnimations().filter((flight) =>
        flight.transitionProperty === "grid-template-rows");
      await Promise.allSettled(own().map((flight) => flight.finished));
      const before = json.getBoundingClientRect().height;
      const toggled = new Promise((resolve) => json.addEventListener("toggle", resolve, {once:true}));
      json.querySelector("summary").click();
      await toggled;
      const flight = own()[0];
      if (!flight) throw Error("Managed KPress disclosure did not start the grid transition");
      flight.pause();
      flight.currentTime = flight.effect.getComputedTiming().duration / 2;
      const middle = json.getBoundingClientRect().height;
      if (!json.lastElementChild.inert || !json.nextElementSibling.hidden) {
        throw Error("The closing fence lost its inert content or exposed the fallback during travel");
      }
      flight.currentTime = flight.effect.getComputedTiming().duration * 0.999;
      const nearEnd = json.getBoundingClientRect().height;
      flight.finish();
      await flight.finished;
      await Promise.resolve();
      const after = json.getBoundingClientRect().height;
      if (!(before > middle && middle > after)) throw Error("Fence close did not travel");
      if (Math.abs(nearEnd - after) > 1 || body.isConnected) {
        throw Error("Fence retained its inset at the end of closing: " + [nearEnd, after].join(", "));
      }
      return { firstLine, source, wraps, yamlTableStaysOpen: ${yamlFence}.open && Boolean(${yamlFence}.querySelector(".structured-node-grid")) };
    })()`);
    await chrome.waitFor(`!${jsonFence}.nextElementSibling.hidden`);
    measured.fencedViews.jsonFallbackReturns = true;
    const syntaxKinds = ["key", "string", "number", "bool", "null"];
    const palette = (scope, classPrefix = "") =>
      chrome.evaluate(`(() => {
        const scope = document.querySelector(${JSON.stringify(scope)});
        return ${JSON.stringify(syntaxKinds)}.map((kind) => {
          const token = scope.querySelector(${JSON.stringify(classPrefix)} + ".tok-" + kind);
          if (!token) return null;
          const style = getComputedStyle(token);
          return { color: style.color, weight: style.fontWeight };
        });
      })()`);
    measured.sameSyntaxStyle = {};
    for (const address of ["types.json", "types.yaml"]) {
      await tableTab(address);
      await chrome.waitFor(
        'Boolean(document.querySelector(".structured-branch-preview .tok-null"))',
      );
      const preview = await palette("#preview-pane .structured-branch-preview");
      const expanded = await palette(
        "#preview-pane .structured-node-grid",
        ".structured-node-text",
      );
      await chrome.evaluate(
        "document.querySelector('#preview-pane .tab-btn[data-tab=\"tree\"]').click()",
      );
      await chrome.waitFor(
        'Boolean(document.querySelector("#preview-pane .structured-tree .tok-null"))',
      );
      const tree = await palette("#preview-pane .structured-tree");
      assert.ok(tree.every(Boolean));
      assert.equal(new Set(tree.map((part) => part.color)).size, syntaxKinds.length);
      assert.equal(tree[0].color, await chrome.evaluate("getComputedStyle(document.body).color"));
      const weights = await chrome.evaluate(`(() => {
        const style = getComputedStyle(document.documentElement);
        return ${JSON.stringify(syntaxKinds)}.map((kind) =>
          style.getPropertyValue(kind === "key" ? "--weight-normal" : "--weight-bold").trim());
      })()`);
      assert.deepEqual(
        tree.map((part) => part.weight),
        weights,
      );
      assert.deepEqual(preview, tree);
      assert.deepEqual(expanded, tree);
      measured.sameSyntaxStyle[address] = true;
    }
    await tableTab("invalid.yaml");
    const sourceAction = 'document.querySelector("#preview-pane .notice-row > button")';
    await chrome.waitFor(`${sourceAction}?.textContent === "View Source"`);
    measured.structuredNotice = await chrome.evaluate(`(() => {
      const button = ${sourceAction};
      const notice = button.previousElementSibling;
      const textBox = notice.getBoundingClientRect();
      const actionBox = button.getBoundingClientRect();
      return { actionBesideMessage: notice.getAttribute("role") === "status" && textBox.right < actionBox.left &&
        actionBox.top < textBox.bottom && actionBox.bottom > textBox.top };
    })()`);
    await chrome.evaluate(`${sourceAction}.click()`);
    const activeView = 'document.querySelector("#preview-pane .tab-btn.active")?.dataset.tab';
    await chrome.waitFor(`${activeView} === "source"`);
    measured.structuredNotice.activeView = await chrome.evaluate(activeView);
    phase("records");
    const hasCell = (text) =>
      `__t().qa(".table-cell").some((cell) => cell.textContent === ${JSON.stringify(text)})`;
    const waitForCell = (text) => chrome.waitFor(hasCell(text));
    const initialise = (db, text) => {
      db.exec("CREATE TABLE events (id INTEGER PRIMARY KEY, note TEXT NOT NULL)");
      db.prepare("INSERT INTO events VALUES (?, ?)").run(1, text);
    };
    const livePath = path.join(root, "active.sqlite");
    const writer = new DatabaseSync(livePath);
    try {
      writer.exec("PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0");
      initialise(writer, "first WAL entry");
      await open("active.sqlite/events", 1);
      await waitForCell("first WAL entry");
      const checkpoint = fs.readFileSync(livePath);
      const walBytes = fs.statSync(`${livePath}-wal`).size;
      writer.prepare("INSERT INTO events VALUES (?, ?)").run(2, "WAL-only update");
      assert.ok(fs.statSync(`${livePath}-wal`).size > walBytes);
      assert.deepEqual(fs.readFileSync(livePath), checkpoint);
      await waitForCell("WAL-only update");
    } finally {
      writer.close();
    }

    const ordinaryPath = path.join(root, "ordinary.sqlite");
    const build = (file, text) => {
      const db = new DatabaseSync(file);
      try {
        initialise(db, text);
      } finally {
        db.close();
      }
    };
    build(ordinaryPath, "ordinary original");
    await open("ordinary.sqlite/events", 1);
    await waitForCell("ordinary original");
    const replacement = path.join(state, "replacement.sqlite");
    build(replacement, "ordinary replacement");
    fs.renameSync(replacement, ordinaryPath);
    await waitForCell("ordinary replacement");
    measured.sqliteRefresh = true;
    phase("sqlite-refresh");

    const searchDb = new DatabaseSync(path.join(root, "search.sqlite"));
    try {
      searchDb.exec(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT); " +
          "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<16400) " +
          "INSERT INTO notes SELECT i, CASE WHEN i=16400 THEN 'last needle' ELSE 'other' END FROM n",
      );
    } finally {
      searchDb.close();
    }
    await open("search.sqlite/notes?q=needle", 0);
    // Demand-driven bounded search automatically continues across slices until matches arrive.
    await waitForCell("last needle");
    measured.sqliteSearch = await chrome.evaluate(
      `!__t().q(".table-continue") && !__t().q(".table-stop-scan")`,
    );
    phase("sqlite-search");

    // SoftSchema folder collection: Collection Overview ranking contract tables ahead of
    // $problems, single-table auto-open on a single-contract subfolder, cross-table ref
    // chip + hover card across subfolders, and record inspector with rendered Markdown
    // prose body + inline per-field diagnostics.
    await chrome.send("Page.navigate", { url: `${base}/view/softschema-collection#table` });
    await chrome.waitFor(
      `(() => {
        const pane = document.querySelector("#preview-pane");
        const ov = pane?.querySelector(".softschema-overview");
        return pane?.dataset.renderedPath === "softschema-collection"
          && Boolean(ov)
          && ov.querySelectorAll(".softschema-section").length === 2
          && ov.querySelectorAll(".softschema-table-link").length >= 3
          && ov.querySelectorAll(".softschema-problems-list tbody tr").length === 1;
      })()`,
    );
    measured.softschemaOverview = await chrome.evaluate(`(() => {
      const ov = document.querySelector("#preview-pane .softschema-overview");
      const sections = [...ov.querySelectorAll(".softschema-section")].map(
        (section) => section.querySelector(".table-catalog-heading")?.textContent?.trim() ?? "",
      );
      const tables = [...ov.querySelectorAll(".softschema-table-link")].map((link) =>
        link.textContent.trim(),
      );
      const pills = [...ov.querySelectorAll(".softschema-section:first-of-type .softschema-pill")].map(
        (pill) => pill.textContent.trim(),
      );
      const problems = [...ov.querySelectorAll(".softschema-problems-list tbody tr")].map(
        (row) => row.querySelector("th")?.textContent?.trim() ?? "",
      );
      return {
        tab: document.querySelector("#preview-pane .tab-btn.active")?.dataset.tab ?? null,
        sections,
        tables,
        pills,
        problems,
      };
    })()`);
    await shot("7-softschema-overview");

    // Single-table auto-open on a clean single-contract subfolder under entities/.
    await chrome.send("Page.navigate", {
      url: `${base}/view/softschema-collection/entities/verified#table`,
    });
    await chrome.waitFor(
      `(() => {
        try {
          const pane = document.querySelector("#preview-pane");
          if (pane?.dataset.renderedPath !== "softschema-collection/entities/verified") return false;
          ${VIEW};
          return __t().qa("tbody tr:not(.table-spacer)").length === 2
            && Boolean(__t().q(".table-catalog-link"));
        } catch {
          return false;
        }
      })()`,
    );
    await chrome.evaluate(VIEW);
    measured.softschemaAutoOpen = await chrome.evaluate(`({
      hasOverview: Boolean(document.querySelector("#preview-pane .softschema-overview")),
      rows: __t().qa("tbody tr:not(.table-spacer)").length,
      catalogHref: __t().q(".table-catalog-link")?.getAttribute("href") ?? null,
      rowText: __t().qa("tbody tr:not(.table-spacer)").map((tr) => tr.textContent.replace(/\\s+/g, " ").trim()),
    })`);

    // Cross-table reference chip + hover card from tasks/ referencing entities/.
    await chrome.send("Page.navigate", {
      url: `${base}/view/softschema-collection/tasks?table=fixture.sample%3ATask%2Fv1`,
    });
    await chrome.waitFor(
      `(() => {
        try {
          const pane = document.querySelector("#preview-pane");
          if (pane?.dataset.renderedPath !== "softschema-collection/tasks") return false;
          ${VIEW};
          return __t().qa("tbody tr:not(.table-spacer)").length === 2
            && __t().qa("a.table-ref").some((a) => a.textContent.trim() === "Ada Lovelace");
        } catch {
          return false;
        }
      })()`,
    );
    await chrome.evaluate(VIEW);
    const refPoint = await chrome.evaluate(`(() => {
      const chip = __t().qa("a.table-ref").find((a) => a.textContent.trim() === "Ada Lovelace");
      const r = chip.getBoundingClientRect();
      return {
        x: r.left + r.width / 2,
        y: r.top + r.height / 2,
        href: chip.getAttribute("href"),
        refTable: chip.dataset.refTable ?? null,
      };
    })()`);
    await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 });
    await sleep(100);
    await chrome.send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: refPoint.x,
      y: refPoint.y,
    });
    await chrome.waitFor(
      `(() => {
        const card = document.querySelector(".custom-tooltip .table-card");
        const tip = document.querySelector(".custom-tooltip");
        return Boolean(card && tip && getComputedStyle(tip).display !== "none");
      })()`,
    );
    measured.softschemaRefCard = await chrome.evaluate(`(() => {
      const card = document.querySelector(".custom-tooltip .table-card");
      return {
        refTable: ${JSON.stringify(refPoint.refTable)},
        label: card.querySelector(".table-card-label")?.textContent?.trim() ?? null,
        fields: [...card.querySelectorAll(".table-card-field")].map((f) =>
          f.textContent.replace(/\\s+/g, " ").trim(),
        ),
      };
    })()`);
    await shot("8-softschema-ref-card");

    // Record inspector: rendered Markdown prose body + inline per-field diagnostics.
    await chrome.send("Page.navigate", {
      url: `${base}/view/softschema-collection/entities?table=fixture.sample%3AEntity%2Fv1`,
    });
    await chrome.waitFor(
      `(() => {
        try {
          const pane = document.querySelector("#preview-pane");
          if (pane?.dataset.renderedPath !== "softschema-collection/entities") return false;
          ${VIEW};
          return __t().qa("tbody tr:not(.table-spacer)").length === 5;
        } catch {
          return false;
        }
      })()`,
    );
    await chrome.evaluate(VIEW);
    await chrome.evaluate(`(() => {
      const row = __t()
        .qa("tbody tr:not(.table-spacer)")
        .find((tr) => tr.textContent.includes("Diagnostic Sample"));
      const trigger = row.querySelector("a.table-position, a");
      if (trigger) {
        trigger.click();
      } else {
        row.focus();
        row.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      }
    })()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          const rec = __t().q(".table-record");
          if (!rec || rec.hidden) return false;
          return Boolean(
            rec.querySelector(".table-record-diagnostic")
              && rec.querySelector(".table-record-markdown .softschema-record-markdown h1"),
          );
        } catch {
          return false;
        }
      })()`,
    );
    measured.softschemaRecord = await chrome.evaluate(`(() => {
      const rec = __t().q(".table-record");
      const title = rec.querySelector(".table-record-title")?.textContent?.trim() ?? null;
      const mdHost = rec.querySelector(".table-record-markdown .softschema-record-markdown");
      const fieldDiags = {};
      const children = [...(rec.querySelector(".table-record-fields")?.children ?? [])];
      for (let i = 0; i + 1 < children.length; i += 2) {
        const dt = children[i];
        const dd = children[i + 1];
        const notes = [...dd.querySelectorAll(".table-record-diagnostic")].map((n) =>
          n.textContent.trim(),
        );
        if (notes.length > 0) {
          const fieldName = dt.firstChild?.textContent?.trim() || dt.textContent.trim();
          fieldDiags[fieldName] = notes;
        }
      }
      return {
        title,
        markdownHeading: mdHost?.querySelector("h1")?.textContent?.trim() ?? null,
        markdownText: mdHost?.textContent?.replace(/\\s+/g, " ").trim() ?? "",
        fieldDiags,
      };
    })()`);
    // Embedded root-array `.structured-subtable` mounted inside `.table-view > .table-record`
    // must keep `table-layout: auto`, default row cursor, and `--panel-cell-padding` on headers
    // without `.table-view .table-scroll > .data-grid` rules leaking across sibling panes.
    measured.softschemaSubtablePaint = await chrome.evaluate(`(async () => {
      const rec = __t().q(".table-record");
      const mainGrid = __t().q(".table-scroll > .data-grid");
      const mainRow = mainGrid?.querySelector("tbody tr:not(.table-spacer)");
      const host = document.createElement("div");
      host.className = "table-record-value table-record-json";
      rec.append(host);
      const tokenProbe = document.createElement("div");
      tokenProbe.style.padding = "var(--panel-cell-padding)";
      rec.append(tokenProbe);
      const readPage = async () => ({
        status: "ready",
        format: "json",
        document_count: 1,
        node: {
          kind: "array",
          child_count: 2,
          record_table_pointer: "",
          record_table_columns: ["symbol", "exchange", "price"],
        },
        children: [
          {
            segment: 0,
            node: {
              kind: "object",
              child_count: 3,
              children: [
                { segment: "symbol", node: { kind: "string", value: "ACME", child_count: 0 } },
                { segment: "exchange", node: { kind: "string", value: "NYSE", child_count: 0 } },
                { segment: "price", node: { kind: "number", value: "100", child_count: 0 } },
              ],
            },
          },
          {
            segment: 1,
            node: {
              kind: "object",
              child_count: 3,
              children: [
                { segment: "symbol", node: { kind: "string", value: "BETA", child_count: 0 } },
                { segment: "exchange", node: { kind: "string", value: "NASDAQ", child_count: 0 } },
                { segment: "price", node: { kind: "number", value: "200", child_count: 0 } },
              ],
            },
          },
        ],
        next_offset: null,
      });
      const handle = await window.metabrowser.mountStructuredExcerpt(host, {
        label: "Listings",
        ext: ".json",
        path: "entities/broken.md",
        pages: async () => ({
          table: readPage,
          tree: async () => [],
          source: async () => ({ status: "ready", format: "json", source_text: "[]" }),
          copyRow: async () => "{}",
        }),
      });
      try {
        for (let i = 0; i < 60 && !host.querySelector(".structured-subtable"); i++) {
          await new Promise((resolve) => setTimeout(resolve, 25));
        }
        const subtable = host.querySelector(".structured-subtable");
        const th = subtable?.querySelector("thead th");
        const tr = subtable?.querySelector("tbody tr");
        const probeStyle = getComputedStyle(tokenProbe);
        const thStyle = th ? getComputedStyle(th) : null;
        return {
          hasSubtable: Boolean(subtable),
          subtableLayout: subtable ? getComputedStyle(subtable).tableLayout : null,
          subtableRowCursor: tr ? getComputedStyle(tr).cursor : null,
          subtableThPaddingTop: thStyle?.paddingTop ?? null,
          subtableThPaddingBottom: thStyle?.paddingBottom ?? null,
          tokenPaddingTop: probeStyle.paddingTop,
          tokenPaddingBottom: probeStyle.paddingBottom,
          mainGridLayout: mainGrid ? getComputedStyle(mainGrid).tableLayout : null,
          mainGridRowCursor: mainRow ? getComputedStyle(mainRow).cursor : null,
        };
      } finally {
        handle?.dispose?.();
        host.remove();
        tokenProbe.remove();
      }
    })()`);
    await shot("9-softschema-record");
    phase("softschema");

    // Multi-array wrapped JSON: cold-load ← Values, sibling switcher, subtable chips,
    // Record Detail preview + inline sub-tables, clean drill-down URL, and ← <ParentTable>.
    await chrome.send("Page.navigate", { url: `${base}/view/bundle.json?table=%2Forgs` });
    await chrome.waitFor(
      `(() => {
        try {
          const pane = document.querySelector("#preview-pane");
          if (pane?.dataset.renderedPath !== "bundle.json") return false;
          ${VIEW};
          return __t().qa("tbody tr:not(.table-spacer)").length === 2
            && Boolean(__t().q(".table-sibling-switcher"))
            && Boolean(__t().q(".table-subtable"));
        } catch {
          return false;
        }
      })()`,
    );
    await chrome.evaluate(VIEW);
    const coldMeta = await chrome.evaluate(`(() => {
      const coldReturnLabel = __t().q(".table-catalog-link")?.textContent?.replace(/\\s+/g, " ").trim() ?? null;
      const rows = __t().qa("tbody tr:not(.table-spacer)");
      const membersLink = rows[0]?.querySelector(".table-subtable");
      const zeroSpan = rows[1]?.querySelector(".table-subtable-zero");
      const switcher = __t().q(".table-sibling-switcher");
      switcher.click();
      const options = [...__t().qa(".table-sibling-option .menu-item-label")].map((el) => el.textContent.trim());
      const footnotesOpt = [...__t().qa(".table-sibling-option")].find(
        (el) => el.dataset.siblingTable === "/footnotes",
      );
      footnotesOpt?.click();
      return {
        coldReturnLabel,
        siblingOptions: options,
        membersChip: {
          text: membersLink?.textContent?.trim() ?? null,
          tip: membersLink?.dataset.tipText ?? null,
          href: membersLink?.getAttribute("href") ?? null,
        },
        zeroCell: {
          tag: zeroSpan?.localName ?? null,
          text: zeroSpan?.textContent?.trim() ?? null,
          hasLink: Boolean(rows[1]?.querySelector(".table-subtable")),
        },
      };
    })()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          return location.search === "?table=%2Ffootnotes"
            && __t().qa("tbody tr:not(.table-spacer)").length === 2
            && __t().q(".table-sibling-label")?.textContent?.trim() === "footnotes";
        } catch {
          return false;
        }
      })()`,
    );
    const switchedSearch = await chrome.evaluate(`location.search`);
    // Switch back to /orgs, open Row 1 Record Detail, verify inline + preview sub-tables,
    // click Open full table, verify clean URL + ← orgs, then click ← orgs to return via history.back().
    await chrome.evaluate(`(() => {
      __t().q(".table-sibling-switcher").click();
      const orgsOpt = [...__t().qa(".table-sibling-option")].find(
        (el) => el.dataset.siblingTable === "/orgs",
      );
      orgsOpt?.click();
    })()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          return location.search === "?table=%2Forgs"
            && Boolean(__t().q(".table-subtable"));
        } catch {
          return false;
        }
      })()`,
    );
    await chrome.evaluate(`__t().q("tbody tr:not(.table-spacer) .table-position").click()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          const rec = __t().q(".table-record");
          return rec && !rec.hidden && rec.querySelectorAll(".table-record-subtable").length === 2;
        } catch {
          return false;
        }
      })()`,
    );
    const recordMeta = await chrome.evaluate(`(() => {
      const rec = __t().q(".table-record");
      const grids = [...rec.querySelectorAll(".table-record-subtable")];
      const previewRows = grids[0]?.querySelectorAll("tbody tr").length ?? 0;
      const inlineRows = grids[1]?.querySelectorAll("tbody tr").length ?? 0;
      const summary = rec.querySelector(".table-record-subtable-summary")?.textContent?.trim() ?? null;
      const cta = rec.querySelector(".btn.table-subtable-open");
      const ctaText = cta?.textContent?.trim() ?? null;
      cta?.click();
      return {
        recordPreviewRows: previewRows,
        recordInlineRows: inlineRows,
        recordPreviewSummary: summary,
        recordPreviewCta: ctaText,
      };
    })()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          return location.search === "?table=%2Forgs%2F0%2Fmembers"
            && __t().qa("tbody tr:not(.table-spacer)").length === 12
            && Boolean(__t().q(".table-return-link"));
        } catch {
          return false;
        }
      })()`,
    );
    const drilledMeta = await chrome.evaluate(`(() => {
      const ret = __t().q(".table-return-link");
      const info = {
        drilledSearch: location.search,
        drilledRows: __t().qa("tbody tr:not(.table-spacer)").length,
        drilledReturnLabel: ret?.textContent?.replace(/\\s+/g, " ").trim() ?? null,
      };
      ret?.click();
      return info;
    })()`);
    await chrome.waitFor(
      `(() => {
        try {
          ${VIEW};
          const rec = __t().q(".table-record");
          const params = new URLSearchParams(location.search);
          return params.get("table") === "/orgs"
            && params.get("record") === "@1"
            && !params.has("return")
            && rec && !rec.hidden;
        } catch {
          return false;
        }
      })()`,
    );
    const returnedSearch = await chrome.evaluate(`location.search`);
    measured.subtableDrilldown = {
      ...coldMeta,
      switchedSearch,
      ...recordMeta,
      ...drilledMeta,
      returnedSearch,
    };
    phase("subtable-drilldown");
    measured.exceptions = problems;
  } finally {
    if (chrome) {
      await chrome.close();
    }
    await server.stop();
  }
  process.stdout.write(`${JSON.stringify(measured)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack ?? error}\n`);
  process.exit(1);
});
