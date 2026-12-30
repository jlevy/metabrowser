// Paint evidence for front matter only. Functional expansion also runs browserlessly
// in structured-initial-expansion-session.js; this measures actual CSS and virtualization.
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
  { stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, METABROWSER_LOG_LEVEL: "WARNING" } },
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
  page = await launchChrome(process.env.CHROME_BIN, { profiles: process.env.CHROME_PROFILES });
  await page.send("Page.enable");
  const frontmatter =
    '#preview-pane > .preview-surface-host[data-surface-state="active"] > [data-active-view="true"] details.kpress-frontmatter.disclosure-managed';
  const viewport = `${frontmatter} .tree-viewport`;
  const measurements = [];
  async function openTree(name) {
    await page.send("Page.navigate", { url: `${base}/view/${name}.md` });
    await page.waitFor(`document.querySelector('${frontmatter} [role="tab"]')`);
    await page.evaluate(
      `[...document.querySelectorAll('${frontmatter} [role="tab"]')].find((tab) => tab.textContent === "Tree").click()`,
    );
    await page.waitFor(`document.querySelector('${viewport} .srow')`);
  }
  async function measure(name) {
    const metrics = await page.evaluate(`(() => {
      const viewport = document.querySelector('${viewport}');
      const mount = viewport.parentElement;
      const rowHeight = parseFloat(getComputedStyle(viewport.querySelector('.srow')).height);
      const maxRows = Number(getComputedStyle(viewport).getPropertyValue('--structured-excerpt-visible-lines'));
      return {
        rows: viewport.querySelectorAll('.srow').length,
        rowHeight, maxRows, height: viewport.clientHeight, scrollHeight: viewport.scrollHeight,
        width: viewport.clientWidth, scrollWidth: viewport.scrollWidth,
        mountHeight: mount.getBoundingClientRect().height,
        rootOpen: viewport.querySelector('.srow-container[data-path="$"]')?.getAttribute('aria-expanded'),
      };
    })()`);
    measurements.push({ name, ...metrics });
    assert.equal(metrics.scrollWidth, metrics.width, JSON.stringify(metrics));
    assert.equal(metrics.mountHeight, metrics.height, JSON.stringify(metrics));
    assert.ok(metrics.height <= metrics.maxRows * metrics.rowHeight, JSON.stringify(metrics));
    return metrics;
  }
  await openTree("small");
  const small = await measure("small");
  assert.equal(small.rootOpen, "true");
  assert.equal(small.rows, 6);
  assert.equal(small.height, small.rows * small.rowHeight);
  assert.equal(small.height, small.scrollHeight, "small front matter has no vertical scroll");
  assert.ok(
    await page.evaluate(
      `document.querySelector('${viewport}').textContent.includes('complete-value-end')`,
    ),
    "ellipsis retains complete selectable scalar text",
  );
  // Narrow the real excerpt while retaining the production shell, tokens and row markup.
  await page.evaluate(
    `document.querySelector('${frontmatter} [role="tabpanel"]:not([hidden])').style.width = '240px'`,
  );
  const narrow = await measure("small-narrow");
  assert.ok(narrow.width <= 240);
  assert.equal(narrow.height, small.height);
  assert.ok(
    await page.evaluate(`(() => {
    const row = document.querySelector('${viewport} .srow-container');
    const chevron = row.querySelector('.srow-chevron');
    return chevron.getBoundingClientRect().width > 0 && row.getBoundingClientRect().width <= 240;
  })()`),
  );
  await openTree("nested");
  const nested = await measure("nested");
  assert.equal(nested.rows, 4, "large nested arrays start closed while small siblings expand");
  assert.equal(nested.height, nested.scrollHeight);
  for (const count of [16, 31, 32, 64, 128, 2048]) {
    await openTree(`flat-${count}`);
    const metrics = await measure(`flat-${count}`);
    assert.equal(metrics.rootOpen, "true");
    assert.equal(metrics.scrollHeight, (count + 1) * metrics.rowHeight);
    assert.equal(metrics.height, Math.min(count + 1, metrics.maxRows) * metrics.rowHeight);
    if (count === 64 || count === 2048) {
      assert.equal(await page.evaluate(`document.querySelector('${viewport}').tabIndex`), 0);
      assert.equal(
        await page.evaluate(
          `document.querySelector('${viewport}').closest('[role="tabpanel"]').tabIndex`,
        ),
        -1,
      );
      assert.equal(
        await page.evaluate(`(() => {
        const viewport = document.querySelector('${viewport}');
        return viewport.getAttribute('role') === 'region' &&
          viewport.getAttribute('aria-labelledby') === viewport.closest('[role="tabpanel"]').getAttribute('aria-labelledby');
      })()`),
        true,
      );
      await page.evaluate(`(() => {
        const viewport = document.querySelector('${viewport}');
        document.querySelector('${frontmatter} [role="tab"][aria-selected="true"]').focus();
        window.treeScrollEnd = new Promise((resolve) => viewport.addEventListener("scrollend", resolve, {once: true}));
      })()`);
      for (const type of ["keyDown", "keyUp"]) {
        await page.send("Input.dispatchKeyEvent", {
          type,
          key: "Tab",
          code: "Tab",
          windowsVirtualKeyCode: 9,
        });
      }
      assert.equal(
        await page.evaluate(`document.activeElement === document.querySelector('${viewport}')`),
        true,
      );
      for (const type of ["keyDown", "keyUp"]) {
        await page.send("Input.dispatchKeyEvent", {
          type,
          key: "PageDown",
          code: "PageDown",
          windowsVirtualKeyCode: 34,
        });
      }
      await page.waitFor(`document.querySelector('${viewport}').scrollTop > 0`);
      await page.evaluate("window.treeScrollEnd.then(() => true)");
      assert.equal(
        await page.evaluate(`document.activeElement === document.querySelector('${viewport}')`),
        true,
      );
      await page.evaluate(`document.querySelector('${viewport}').scrollTop = 0`);
    }
    if (count !== 2048) {
      assert.equal(metrics.rows, count + 1);
    } else {
      assert.ok(metrics.rows < 60, JSON.stringify(metrics));
      await page.evaluate(`document.querySelector('${viewport}').scrollTop = 1000000`);
      await page.waitFor(
        `document.querySelector('${viewport}').textContent.includes('field-2047')`,
      );
      assert.ok(await page.evaluate(`document.querySelectorAll('${viewport} .srow').length < 60`));
      await page.evaluate(`document.querySelector('${viewport}').scrollTop = 0`);
      await page.waitFor(`document.querySelector('${viewport} .srow-container[data-path="$"]')`);
    }
  }
  await page.evaluate(
    `document.querySelector('${viewport} .srow-container[data-path="$"]').focus()`,
  );
  async function enter() {
    for (const type of ["keyDown", "keyUp"]) {
      await page.send("Input.dispatchKeyEvent", {
        type,
        key: "Enter",
        code: "Enter",
        windowsVirtualKeyCode: 13,
        ...(type === "keyDown" ? { text: "\r" } : {}),
      });
    }
  }
  await enter();
  await page.waitFor(
    `document.querySelector('${viewport} .srow-container')?.getAttribute('aria-expanded') === 'false'`,
  );
  const collapsed = await measure("large-collapsed");
  assert.equal(collapsed.rows, 1);
  assert.equal(collapsed.height, collapsed.rowHeight);
  assert.equal(await page.evaluate("document.activeElement.dataset.path"), "$");
  await enter();
  await page.waitFor(
    `document.querySelector('${viewport} .srow-container')?.getAttribute('aria-expanded') === 'true'`,
  );
  assert.equal(await page.evaluate("document.activeElement.dataset.path"), "$");
  console.error(JSON.stringify(measurements));
  console.log("frontmatter Tree layout in Chrome: passed");
} finally {
  await page?.close();
  server.kill();
  await exited;
}
