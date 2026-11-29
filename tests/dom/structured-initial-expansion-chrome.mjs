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
  const active = '#preview-pane > [data-active-view="true"]';
  await page.send("Page.navigate", { url: `${base}/view/wide.json` });
  await page.waitFor(`document.querySelector('${active} .structured-node-grid')`);
  assert.equal(
    await page.evaluate(`document.querySelectorAll('${active} .structured-node-grid tr').length`),
    18,
  );
  await page.evaluate(
    `document.querySelector('#preview-pane > .tab-bar [data-tab="tree"]').click()`,
  );
  await page.waitFor(`document.querySelector('${active} .tree-spacer .srow-container')`);
  assert.equal(await page.evaluate(`document.querySelectorAll('${active} .srow').length`), 1);
  assert.equal(
    await page.evaluate(`document.querySelector('${active} .srow-container').tagName`),
    "BUTTON",
  );
  const focusRoot = () =>
    page.evaluate(`document.querySelector('${active} .srow-container[data-path="$"]').focus()`);
  async function key(key, code, virtualKey) {
    await page.send("Input.dispatchKeyEvent", {
      type: "keyDown",
      key,
      code,
      windowsVirtualKeyCode: virtualKey,
      text: key === "Enter" ? "\r" : key,
    });
    await page.send("Input.dispatchKeyEvent", {
      type: "keyUp",
      key,
      code,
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

  await page.send("Page.navigate", { url: `${base}/view/doc.md` });
  await page.waitFor(
    `document.querySelector('${active} details.kpress-frontmatter > summary') && document.querySelector('${active} details.metabrowser-structured-fence > summary')`,
  );
  await page.evaluate(
    `document.querySelector('${active} details.kpress-frontmatter > summary').click()`,
  );
  await page.waitFor(
    `document.querySelector('${active} details.kpress-frontmatter .structured-node-grid tr')`,
  );
  assert.equal(
    await page.evaluate(
      `document.querySelectorAll('${active} details.kpress-frontmatter .structured-node-grid tr').length`,
    ),
    16,
    "15 fields and header fit exactly",
  );
  assert.equal(
    await page.evaluate(
      `document.querySelectorAll('${active} details.kpress-frontmatter .structured-page-controls').length`,
    ),
    0,
  );
  await page.evaluate(
    `document.querySelector('${active} details.kpress-frontmatter [data-chip-value="Tree"]').click()`,
  );
  await page.waitFor(`document.querySelector('${active} details.kpress-frontmatter .srow')`);
  assert.equal(
    await page.evaluate(
      `document.querySelectorAll('${active} details.kpress-frontmatter .srow').length`,
    ),
    16,
  );
  await page.evaluate(
    `document.querySelector('${active} details.metabrowser-structured-fence > summary').click()`,
  );
  await page.waitFor(
    `document.querySelector('${active} details.metabrowser-structured-fence .structured-node-grid')`,
  );
  assert.ok(
    await page.evaluate(
      `document.querySelectorAll('${active} details.metabrowser-structured-fence .structured-node-grid tr').length <= 16`,
    ),
  );
  await page.evaluate(
    `document.querySelector('${active} details.metabrowser-structured-fence [data-chip-value="Tree"]').click()`,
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
  assert.deepEqual(badAssets, []);
  console.log("structured expansion in served Chrome: passed");
} finally {
  await page?.close();
  server.kill();
  await exited;
}
