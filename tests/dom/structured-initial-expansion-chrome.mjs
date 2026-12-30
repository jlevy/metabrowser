// Drive the actual shell and stamped /plugin-static URLs. The Python test owns all
// fixtures, the process group and Chrome profile; no renderer is substituted here.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [metab, root, port, state] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;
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
    env: { ...process.env, METABROWSER_LOG_LEVEL: "WARNING" },
  },
);
const exited = new Promise((resolve) => server.once("exit", resolve));
let output = "";
let page;
try {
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
    server.once("exit", () => {
      clearTimeout(bound);
      reject(new Error(output));
    });
  });
  page = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1280,
  });
  await page.send("Page.enable");
  await page.send("Network.enable");
  const badAssets = [];
  page.on("Network.responseReceived", ({ response }) => {
    if (response.status >= 400 && /\/(plugin-static|static)\//.test(response.url)) {
      badAssets.push(`${response.status} ${response.url}`);
    }
  });
  const active =
    '#preview-pane > .preview-surface-host[data-surface-state="active"] > [data-active-view="true"]';
  await page.send("Page.navigate", { url: `${base}/view/wide.json` });
  await page.waitFor(`document.querySelector('${active} .structured-node-grid')`);
  assert.equal(
    await page.evaluate(`document.querySelectorAll('${active} .structured-node-grid tr').length`),
    18,
  );
  await page.evaluate(
    `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar [data-tab="tree"]').click()`,
  );
  await page.waitFor(`document.querySelector('${active} .tree-spacer .srow-container')`);
  assert.equal(await page.evaluate(`document.querySelectorAll('${active} .srow').length`), 1);
  assert.equal(
    await page.evaluate(`document.querySelector('${active} .srow-container').tagName`),
    "BUTTON",
  );
  const focusRoot = () =>
    page.evaluate(`document.querySelector('${active} .srow-container[data-path="$"]').focus()`);
  async function key(key, code, virtualKey, modifiers = 0) {
    await page.send("Input.dispatchKeyEvent", {
      type: "keyDown",
      key,
      code,
      modifiers,
      windowsVirtualKeyCode: virtualKey,
      text: key === "Enter" ? "\r" : key === " " ? " " : undefined,
    });
    await page.send("Input.dispatchKeyEvent", {
      type: "keyUp",
      key,
      code,
      modifiers,
      windowsVirtualKeyCode: virtualKey,
    });
  }
  await focusRoot();
  assert.equal(
    await page.evaluate("document.activeElement.dataset.path"),
    "$",
    "native disclosure receives keyboard focus",
  );
  await key("Enter", "Enter", 13);
  await page.waitFor(
    `document.querySelector('${active} .srow-container')?.getAttribute('aria-expanded') === 'true'`,
  );
  const opened = await page.evaluate(`(() => {
    const viewport = document.querySelector('${active} .tree-viewport');
    return { rows: viewport.querySelectorAll('.srow').length, height: viewport.querySelector('.tree-spacer').style.height,
      focused: document.activeElement.dataset.path, scroll: viewport.scrollTop };
  })()`);
  assert.ok(opened.rows < 100, JSON.stringify(opened));
  assert.ok(parseFloat(opened.height) > 2000);
  assert.equal(opened.focused, "$");
  assert.equal(opened.scroll, 0);
  await key(" ", "Space", 32);
  await page.waitFor(
    `document.querySelector('${active} .srow-container')?.getAttribute('aria-expanded') === 'false'`,
  );
  assert.equal(await page.evaluate("document.activeElement.dataset.path"), "$");
  await key("Enter", "Enter", 13);
  await page.evaluate(`document.querySelector('${active} .tree-viewport').scrollTop = 1000000`);
  await page.waitFor(
    `document.querySelector('${active} .tree-spacer').textContent.includes('1999')`,
  );
  assert.ok(await page.evaluate(`document.querySelectorAll('${active} .srow').length < 100`));
  assert.equal(
    await page.evaluate(
      `performance.getEntriesByType('resource').filter((entry) => new URL(entry.name).pathname === '/static/structured-expansion.js').length`,
    ),
    1,
    "one canonical module fetch for Values and Tree",
  );

  const frontmatter = `${active} details.kpress-frontmatter.disclosure-managed`;
  const tablist = `${frontmatter} [role="tablist"]`;
  const openDocument = (path) =>
    page.evaluate(`window.metabrowser.navigation.open({ path: "${path}" }).then(() => true)`);
  await openDocument("doc.md");
  await page.waitFor(`document.querySelector('${frontmatter}[open] .structured-node-grid tr')`);
  assert.equal(
    await page.evaluate(
      `document.querySelectorAll('${frontmatter} .structured-node-grid tbody th[scope="row"]').length`,
    ),
    16,
    "16 field rows fit exactly",
  );
  assert.equal(
    await page.evaluate(
      `document.querySelectorAll('${frontmatter} .structured-page-controls').length`,
    ),
    0,
  );
  const tabState = await page.evaluate(`(() => {
    const bar = document.querySelector('${tablist}');
    const row = document.querySelector('${frontmatter} .structured-node-grid tbody td');
    const stroke = (element) => {
      const css = getComputedStyle(element);
      return [css.borderBottomWidth, css.borderBottomStyle, css.borderBottomColor];
    };
    return {
      tabs: [...bar.querySelectorAll('[role="tab"]')].map((tab) => {
        const panel = document.getElementById(tab.getAttribute("aria-controls"));
        return {
          label: tab.textContent, selected: tab.getAttribute("aria-selected"), tabIndex: tab.tabIndex,
          labelled: panel.getAttribute("role") === "tabpanel" && panel.getAttribute("aria-labelledby") === tab.id,
          hidden: panel.hidden,
        };
      }),
      divider: stroke(bar),
      rowDivider: stroke(row),
    };
  })()`);
  assert.deepEqual(tabState.tabs, [
    { label: "Values", selected: "true", tabIndex: 0, labelled: true, hidden: false },
    { label: "Tree", selected: "false", tabIndex: -1, labelled: true, hidden: true },
    { label: "Source", selected: "false", tabIndex: -1, labelled: true, hidden: true },
  ]);
  assert.deepEqual(tabState.divider, tabState.rowDivider);
  assert.ok(parseFloat(tabState.divider[0]) > 0);
  const selectedTab = () =>
    page.evaluate(`document.querySelector('${tablist} [aria-selected="true"]').textContent`);
  const focusedTab = () => page.evaluate("document.activeElement.textContent");
  const measure = (firstLine) =>
    page.evaluate(`(() => {
      const section = document.querySelector('${frontmatter}');
      const heading = section.querySelector("summary").getBoundingClientRect();
      const bar = section.querySelector('[role="tablist"]');
      const tab = bar.querySelector('[role="tab"]').getBoundingClientRect();
      const content = section.querySelector('${firstLine}').getBoundingClientRect();
      return { above: tab.top - heading.bottom, below: content.top - bar.getBoundingClientRect().bottom };
    })()`);
  const valuesSpacing = await measure(".structured-node-grid thead");
  await page.evaluate(`document.querySelector('${tablist} [aria-selected="true"]').focus()`);
  await key("ArrowRight", "ArrowRight", 39);
  assert.equal(await focusedTab(), "Tree");
  assert.equal(await selectedTab(), "Values");
  await key("Enter", "Enter", 13);
  await page.waitFor(`document.querySelector('${frontmatter} .srow')`);
  assert.equal(await selectedTab(), "Tree");
  assert.equal(
    await page.evaluate(`document.querySelectorAll('${frontmatter} .srow').length`),
    17,
    "front matter keeps its root and immediate fields open",
  );
  const treeSpacing = await measure(".srow-container");
  await key("End", "End", 35);
  assert.equal(await focusedTab(), "Source");
  await key(" ", "Space", 32);
  await page.waitFor(`document.querySelector('${frontmatter} pre.code-block > code')`);
  assert.equal(await selectedTab(), "Source");
  const sourceSpacing = await measure("pre.code-block > code");
  for (const spacing of [valuesSpacing, treeSpacing, sourceSpacing]) {
    assert.ok(spacing.above >= 0 && spacing.above < spacing.below, JSON.stringify(spacing));
    assert.ok(Math.abs(spacing.below - valuesSpacing.below) <= 1, JSON.stringify(spacing));
    assert.ok(Math.abs(spacing.above - valuesSpacing.above) <= 1, JSON.stringify(spacing));
  }
  await key("Home", "Home", 36);
  assert.equal(await focusedTab(), "Values");
  assert.equal(await selectedTab(), "Source");
  await key("Tab", "Tab", 9);
  assert.equal(
    await page.evaluate("document.activeElement.getAttribute('aria-label')"),
    "Copy content",
  );
  await key("Tab", "Tab", 9);
  assert.equal(await page.evaluate("document.activeElement.getAttribute('role')"), "region");
  assert.equal(await page.evaluate("document.activeElement.tagName"), "CODE");
  await key("Tab", "Tab", 9, 8);
  await key("Tab", "Tab", 9, 8);
  assert.equal(await focusedTab(), "Source");
  await key("Home", "Home", 36);
  await key("Enter", "Enter", 13);
  assert.equal(await selectedTab(), "Values");
  await page.evaluate(`document.querySelector('${frontmatter} > summary').click()`);
  await page.waitFor(
    `document.querySelector('${frontmatter}:not([open])') && !document.querySelector('${tablist}')`,
  );
  assert.equal(await page.evaluate("document.activeElement.textContent"), "Frontmatter");
  await page.waitFor(
    `document.querySelector('${active} details.metabrowser-structured-fence:not([open]) > summary')`,
  );
  await page.evaluate(
    `document.querySelector('${active} details.metabrowser-structured-fence > summary').click()`,
  );
  await page.waitFor(
    `document.querySelector('${active} details.metabrowser-structured-fence .structured-node-grid')`,
  );
  assert.ok(
    await page.evaluate(
      `document.querySelectorAll('${active} details.metabrowser-structured-fence .structured-node-grid tbody tr:not(:has(.structured-page-controls))').length <= 16`,
    ),
  );
  await page.evaluate(
    `[...document.querySelectorAll('${active} details.metabrowser-structured-fence [role="tab"]')].find((tab) => tab.textContent === "Tree").click()`,
  );
  await page.waitFor(
    `document.querySelector('${active} details.metabrowser-structured-fence .srow')`,
  );
  assert.ok(
    await page.evaluate(
      `document.querySelectorAll('${active} details.metabrowser-structured-fence .srow').length <= 16`,
    ),
  );
  assert.equal(
    await page.evaluate(
      `performance.getEntriesByType('resource').filter((entry) => new URL(entry.name).pathname === '/static/structured-expansion.js').length`,
    ),
    1,
    "one shared module fetch across Markdown modes",
  );
  await openDocument("overflow.md");
  const grid = `${frontmatter}[open] .structured-node-grid`;
  const more = `${grid} tbody > tr:last-child .structured-page-controls button`;
  await page.waitFor(`document.querySelector('${more}')?.textContent === 'More…'`);
  const fields = () =>
    page.evaluate(
      `Array.from(document.querySelectorAll('${grid} th[scope="row"]'), (cell) => cell.textContent)`,
    );
  const expectedFields = Array.from(
    { length: 42 },
    (_, index) => `entry-${String(index).padStart(2, "0")}`,
  );
  const initial = expectedFields.slice(0, 16);
  assert.deepEqual(await fields(), initial, "More follows sixteen data rows");
  for (const count of [32, 42]) {
    await page.evaluate(`document.querySelector('${more}').click()`);
    await page.waitFor(`document.querySelectorAll('${grid} th[scope="row"]').length === ${count}`);
    assert.deepEqual(await fields(), expectedFields.slice(0, count));
  }
  assert.equal(await page.evaluate(`document.querySelector('${more}') === null`), true);

  const diagnostics = `${active} details.metabrowser-kpress-diagnostics`;
  await page.waitFor(`document.querySelector('${diagnostics}:not([open]) > summary')`);
  await page.evaluate(`document.querySelector('${diagnostics} > summary').focus()`);
  await key("Enter", "Enter", 13);
  await page.waitFor(`document.querySelector('${diagnostics}[open] table')`);
  const reported = await page.evaluate(`(() => {
    const details = document.querySelector('${diagnostics}');
    const table = details.querySelector('table');
    const values = document.querySelector('${grid}');
    const key = (grid) => grid.querySelector("tbody th[scope='row'] .tok-key");
    return {
      gap: table.getBoundingClientRect().top - details.querySelector("summary").getBoundingClientRect().bottom,
      message: details.textContent,
      tables: details.querySelectorAll("table").length,
      controls: details.querySelectorAll("button").length,
      sameSize: getComputedStyle(table).fontSize === getComputedStyle(values).fontSize,
      sameFieldInk: getComputedStyle(key(table)).color === getComputedStyle(key(values)).color,
    };
  })()`);
  assert.match(reported.message, /nowhere/);
  assert.ok(Math.abs(reported.gap - valuesSpacing.above) <= 1, JSON.stringify(reported));
  assert.deepEqual(
    [reported.tables, reported.controls, reported.sameSize, reported.sameFieldInk],
    [1, 0, true, true],
  );
  await key(" ", "Space", 32);
  await page.waitFor(`document.querySelector('${diagnostics}:not([open]) > summary')`);
  await openDocument("doc.md");
  await page.waitFor(`document.querySelector('${frontmatter}:not([open]) > summary')`);
  await openDocument("overflow.md");
  await page.waitFor(`document.querySelectorAll('${grid} th[scope="row"]').length === 42`);
  assert.deepEqual(
    await fields(),
    expectedFields,
    "in-session navigation retains expanded rows on the retained surface",
  );
  await page.send("Page.navigate", { url: `${base}/view/overflow.md` });
  await page.waitFor(`document.querySelector('${more}')?.textContent === 'More…'`);
  assert.deepEqual(await fields(), initial, "a fresh load resets expanded rows");
  assert.deepEqual(badAssets, []);
  console.log("structured expansion in served Chrome: passed");
} finally {
  await page?.close();
  server.kill();
  await exited;
}
