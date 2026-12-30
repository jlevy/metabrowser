// Real Source excerpts, their syntax service, and surrounding KPress layout.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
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
  page = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1280,
  });
  await page.send("Page.enable");
  async function key(key, code, virtualKey) {
    await page.send("Input.dispatchKeyEvent", {
      type: "keyDown",
      key,
      code,
      windowsVirtualKeyCode: virtualKey,
    });
    await page.send("Input.dispatchKeyEvent", {
      type: "keyUp",
      key,
      code,
      windowsVirtualKeyCode: virtualKey,
    });
  }
  const active =
    '#preview-pane > .preview-surface-host[data-surface-state="active"] > [data-active-view="true"]';
  const frontmatter = `${active} details.kpress-frontmatter:not(.metabrowser-kpress-diagnostics)`;
  const pre = `${frontmatter} pre.source-excerpt`;
  const viewport = `${pre} > code`;
  const choose = (section, label) =>
    page.evaluate(
      `[...document.querySelector(${JSON.stringify(section)}).querySelectorAll('[role="tab"]')].find((tab) => tab.textContent === ${JSON.stringify(label)}).click()`,
    );
  const measure = () =>
    page.evaluate(`(() => {
    const block = document.querySelector('${viewport}');
    const code = block;
    const panel = block.closest('[role="tabpanel"]');
    const details = block.closest('details');
    const pane = document.querySelector('#preview-pane');
    const rows = [...code.querySelectorAll('.source-excerpt-line')];
    const codeStyle = getComputedStyle(code);
    const line = parseFloat(codeStyle.lineHeight);
    return {
      height: block.clientHeight, content: rows.reduce((height, row) => height + row.getBoundingClientRect().height, 0), line,
      fontSize: parseFloat(codeStyle.fontSize),
      letterSpacing: codeStyle.letterSpacing,
      width: block.clientWidth, scrollWidth: block.scrollWidth, scrollHeight: block.scrollHeight,
      rows: rows.map((row) => ({ height: row.getBoundingClientRect().height, line: Number(row.dataset.line), text: row.textContent })),
      copy: panel.querySelector('[data-mb-copy-payload]').textContent,
      copyRight: panel.querySelector('.content-copy-btn').getBoundingClientRect().right,
      right: block.closest('pre').getBoundingClientRect().right, detailRight: details.getBoundingClientRect().right,
      paneFits: pane.scrollWidth <= pane.clientWidth + 1,
      paragraphCount: document.querySelectorAll('${active} .kpress-prose p').length,
      regularCodeCount: document.querySelectorAll('${active} .kpress-prose pre:not(.source-excerpt)').length,
      proseFits: [...document.querySelectorAll('${active} .kpress-prose p, ${active} .kpress-prose pre:not(.source-excerpt)')].every((element) => element.getBoundingClientRect().right <= pane.getBoundingClientRect().right + 1),
      highlighted: code.querySelectorAll('.hljs-string').length,
    };
  })()`);
  const measurements = {};
  for (const name of ["small", "wide", "tall"]) {
    await page.send("Page.navigate", { url: `${base}/view/${name}.form.md` });
    await page.waitFor(`document.querySelector('${frontmatter}[open] .structured-node-grid')`);
    await choose(frontmatter, "Source");
    await page.waitFor(`document.querySelector('${pre} > code.hljs')`);
    const authored = (await readFile(path.join(root, `${name}.form.md`), "utf8")).split(
      "---\r\n",
    )[1];
    assert.ok(
      await page.evaluate(`(() => {
      const code = document.querySelector('${viewport}');
      return code.tabIndex === 0 && code.getAttribute('role') === 'region' &&
        code.closest('[role="tabpanel"]').tabIndex === -1 &&
        document.getElementById(code.getAttribute('aria-labelledby'))?.textContent === 'Source';
    })()`),
      "the named Source scrollport owns the panel tab stop",
    );
    const measured = await measure();
    measurements[name] = measured;
    assert.equal(measured.copy, authored, `${name}: exact authored CRLF copy`);
    assert.deepEqual(
      measured.rows.map((row) => row.text),
      authored.slice(0, -2).split("\r\n"),
    );
    assert.deepEqual(
      measured.rows.map((row) => row.line),
      measured.rows.map((_, index) => index + 1),
    );
    assert.ok(measured.highlighted > 0, `${name}: highlighted string values`);
    assert.equal(
      measured.fontSize,
      12,
      `${name}: frontmatter Source keeps Role 3 12px scale over KPress .kpress code`,
    );
    assert.equal(
      measured.letterSpacing,
      "normal",
      `${name}: frontmatter Source clears KPress inline-code letter-spacing`,
    );
    assert.ok(
      measured.right <= measured.detailRight + 1,
      `${name}: excerpt fits disclosure ${JSON.stringify(measured)}`,
    );
    assert.ok(
      measured.copyRight <= measured.right + 1,
      `${name}: copy stays at visible right edge`,
    );
    assert.ok(
      measured.paragraphCount > 0 && measured.regularCodeCount > 0,
      "ordinary Markdown is measured",
    );
    assert.ok(
      measured.paneFits && measured.proseFits,
      `${name}: surrounding document fits ${JSON.stringify(measured)}`,
    );
    assert.ok(
      measured.rows.every((row) => Math.abs(row.height - measured.line) <= 1),
      `${name}: logical lines stay on one visual line ${JSON.stringify(measured)}`,
    );
    if (name !== "tall") {
      assert.ok(
        measured.height <= measured.content + 1,
        `${name}: compact content height ${JSON.stringify(measured)}`,
      );
      assert.ok(measured.scrollHeight <= measured.height + 1, `${name}: no vertical scrolling`);
    } else {
      assert.ok(
        measured.height < measured.content / 2,
        `tall: bounded viewport ${JSON.stringify(measured)}`,
      );
      assert.ok(measured.scrollHeight > measured.height, "tall: local vertical scroll");
      await page.evaluate(`document.querySelector('${viewport}').focus()`);
      await key("PageDown", "PageDown", 34);
      await page.waitFor(`document.querySelector('${viewport}').scrollTop > 0`);
      await page.evaluate(`document.querySelector('${viewport}').scrollTop = 1000000`);
      const reached = await page.evaluate(`(() => {
        const block = document.querySelector('${viewport}');
        const last = block.querySelector('.source-excerpt-line:last-child').getBoundingClientRect();
        return block.scrollTop > 0 && last.bottom <= block.getBoundingClientRect().bottom + 1;
      })()`);
      assert.ok(reached, "the final source line remains reachable inside the viewport");
    }
    if (name === "wide") {
      assert.ok(measured.scrollWidth > measured.width, "wide: local horizontal overflow");
      await page.evaluate(`document.querySelector('${viewport}').focus()`);
      await key("ArrowRight", "ArrowRight", 39);
      await page.waitFor(`document.querySelector('${viewport}').scrollLeft > 0`);
      await page.evaluate(`document.querySelector('${viewport}').scrollLeft = 1000000`);
      assert.ok(await page.evaluate(`document.querySelector('${viewport}').scrollLeft > 0`));
      await page.send("Emulation.setDeviceMetricsOverride", {
        width: 760,
        height: 900,
        deviceScaleFactor: 1,
        mobile: false,
      });
      await page.evaluate(
        "new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))",
      );
      const narrow = await measure();
      measurements.narrow = narrow;
      assert.ok(narrow.width < measured.width, "excerpt shrinks with the pane");
      assert.ok(narrow.paneFits && narrow.proseFits, "narrow document keeps local overflow");
      assert.ok(
        narrow.right <= narrow.detailRight + 1 && narrow.copyRight <= narrow.right + 1,
        "narrow excerpt and copy control fit",
      );
      assert.ok(
        narrow.rows.every((row) => Math.abs(row.height - narrow.line) <= 1),
        "narrow source still preserves logical lines",
      );
      await page.send("Emulation.clearDeviceMetricsOverride");
    }
  }
  // A fenced excerpt retains its existing wrapping contract; only front matter changed.
  const fence = `${active} details.metabrowser-structured-fence`;
  await page.evaluate(`document.querySelector('${fence} > summary').click()`);
  await page.waitFor(`document.querySelector('${fence} .structured-node-grid')`);
  await choose(fence, "Source");
  await page.waitFor(`document.querySelector('${fence} pre.source-excerpt > code.hljs')`);
  assert.ok(
    await page.evaluate(`(() => {
    const code = document.querySelector('${fence} pre.source-excerpt > code');
    const rows = code.querySelectorAll('.source-excerpt-line');
    return code.scrollWidth <= code.clientWidth + 1 && rows[1].offsetHeight > rows[0].offsetHeight;
  })()`),
    "structured fences still wrap long lines",
  );
  await page.evaluate(
    `window.metabrowser.navigation.open({ path: "tall.form.md" }, { viewId: "source" }).then(() => true)`,
  );
  await page.waitFor(
    `document.querySelector('${active} pre.metabrowser-source-lines:not(.source-excerpt)')`,
  );
  const fullSource = await page.evaluate(`(() => {
    const block = document.querySelector('${active} pre.metabrowser-source-lines');
    return { scrollHeight: block.scrollHeight, height: block.clientHeight };
  })()`);
  assert.ok(
    fullSource.height > measurements.tall.height * 2,
    "standalone Source keeps its full height",
  );
  assert.ok(
    fullSource.scrollHeight <= fullSource.height + 1,
    "standalone Source uses the page's vertical scroll",
  );
  if (process.env.FRONTMATTER_SOURCE_MEASURE === "1") {
    console.error(
      JSON.stringify(
        Object.fromEntries(
          Object.entries(measurements).map(([name, value]) => [
            name,
            {
              height: value.height,
              content: value.content,
              line: value.line,
              width: value.width,
              scrollWidth: value.scrollWidth,
              scrollHeight: value.scrollHeight,
              lineCount: value.rows.length,
              copyRight: value.copyRight,
              right: value.right,
            },
          ]),
        ),
      ),
    );
  }
  console.log("frontmatter Source layout in served Chrome: passed");
} finally {
  await page?.close();
  server.kill();
  await exited;
}
