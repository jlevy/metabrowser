// Measure the production flat Values table, including its CSS transitions. Pausing and
// seeking native transitions makes intermediate geometry deterministic without sleeps.
// Run with --webkit on macOS for the same geometry probe in a nonactivating WKWebView.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const html = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/styles.css">
<script src="/static/icons.js"></script>
<script>window.metabrowser = { icons: window.MetabrowserIcons, ownDelegate() {}, registerView() {} };</script>
<script src="/static/plugin-sdk-views.js"></script>
<script type="module">
import {mountNodeTable} from '/static/structured-node-table.js';
window.mountNodeTable = mountNodeTable;
</script></head><body><div id="host" style="width:700px"></div></body></html>`;
const server = http.createServer((req, res) => {
  const pathname = new URL(req.url, "http://localhost").pathname;
  if (pathname === "/") {
    res.writeHead(200, { "content-type": "text/html" });
    res.end(html);
    return;
  }
  const file = path.join(root, "src/metabrowser", pathname);
  if (!pathname.startsWith("/static/") || !file.startsWith(root) || !fs.existsSync(file)) {
    res.writeHead(404);
    res.end();
    return;
  }
  res.writeHead(200, { "content-type": file.endsWith(".css") ? "text/css" : "text/javascript" });
  fs.createReadStream(file).pipe(res);
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const setup = `(() => {
  const host = document.getElementById('host');
  const scalar = (value) => ({kind:'string', value, child_count:0});
  const rows = () => [...host.querySelectorAll('tbody > tr')];
  const toggles = () => [...host.querySelectorAll('.structured-branch-toggle')];
  const more = () => host.querySelector('.structured-page-controls button');
  const tick = () => new Promise(requestAnimationFrame);
  const animations = () => host.getAnimations({subtree:true});
  const isRowAnimation = animation => ["grid-template-rows", "border-bottom-width"].includes(animation.transitionProperty);
  const isGlyphAnimation = animation => animation.transitionProperty === "transform" && animation.effect.target.classList.contains("toggle-chevron");
  const rowAnimations = () => animations().filter(isRowAnimation);
  const glyphAnimations = () => animations().filter(isGlyphAnimation);
  const glyphAngle = () => {
    const glyph = toggles()[0].querySelector(".toggle-chevron");
    const matrix = new DOMMatrix(getComputedStyle(glyph).transform);
    return Math.atan2(matrix.b, matrix.a) * 180 / Math.PI;
  };
  const finish = async () => {
    const running = [...new Set([...animations(), ...(window.values.seeking ?? [])])]
      .filter(animation => animation.effect.getComputedTiming().endTime !== Infinity);
    window.values.seeking = [];
    for (const animation of running) animation.finish();
    await Promise.allSettled(running.map(animation => animation.finished));
    await Promise.resolve();
  };
  window.values = {
    rows, toggles, more, tick, animations, rowAnimations, glyphAnimations, glyphAngle, finish,
    async mount(count = 16, width = 700, rtl = false, nested = false, inline = true) {
      window.values.handle?.dispose();
      host.style.width = width + 'px';
      host.dir = rtl ? 'rtl' : 'ltr';
      const children = Array.from({length:count}, (_, i) => ({segment:'field-' + i,
        node:nested ? {kind:'object', child_count:1, children:[{segment:'inside',
          node:scalar('a nested wrapped value '.repeat(4))}]}
        : scalar('a long value that wraps across the narrow pane '.repeat(2))}));
      const group = {kind:'object', child_count:count, children:inline ? children.slice(0,16) : []};
      const leaf = {segment:'after', node:scalar('following sibling')};
      window.values.holds = [];
      window.values.hold = false;
      window.values.handle = window.mountNodeTable(host, async (position, signal, depth, limit) => {
        if (!position.path.length) return {status:'ready', document_count:2,
          node:{kind:'object', child_count:2}, children:[{segment:'group', node:group}, leaf]};
        const answer = {status:'ready', node:group,
          children:children.slice(position.offset, position.offset + limit),
          next_offset:position.offset + limit < count ? position.offset + limit : null,
          page_limit:100};
        if (window.values.hold) return new Promise(resolve => {
          window.values.holds.push({signal, resolve:() => resolve(answer)});
        });
        return answer;
      });
      await window.values.handle.ready;
    },
    afterTop() { return rows().at(-1).getBoundingClientRect().top; },
    sample(progress) {
      const running = animations();
      this.seeking = running;
      for (const animation of running) {
        animation.pause();
        animation.currentTime = animation.effect.getComputedTiming().duration * progress;
      }
      return {top:this.afterTop(), count:running.filter(isRowAnimation).length,
        glyph:glyphAngle(), glyphCount:running.filter(isGlyphAnimation).length,
        rows:rows().filter(row => row.classList.contains('structured-row-closing'))
          .map(row => ({height:row.getBoundingClientRect().height, inert:row.inert,
            hidden:row.getAttribute('aria-hidden')}))};
    },
  };
})()`;
let chrome;
try {
  if (process.argv.includes("--webkit")) {
    const swift = spawn(
      "/usr/bin/swift",
      [
        "-module-cache-path",
        path.join(process.env.TMPDIR, "swift-values-module-cache"),
        path.join(import.meta.dirname, "structured-values-motion-webkit.swift"),
        `http://127.0.0.1:${server.address().port}/`,
      ],
      { stdio: ["pipe", "pipe", "pipe"] },
    );
    const output = [];
    const errors = [];
    swift.stdout.on("data", (chunk) => output.push(chunk));
    swift.stderr.on("data", (chunk) => errors.push(chunk));
    swift.stdin.end(`
      while (!window.mountNodeTable) await new Promise(resolve => setTimeout(resolve, 20));
      ${setup};
      await values.mount();
      document.body.getBoundingClientRect();
      values.rows()[1].querySelector('button').focus();
      values.toggles()[0].click();
      const focus = document.activeElement === values.toggles()[0];
      const close = [values.sample(0), values.sample(0.5), values.sample(1)];
      const hidden = close[0].rows.every(row => row.inert && row.hidden === 'true');
      const zero = close[2].rows.every(row => row.height === 0);
      await values.finish();
      const removed = values.rows().length === 2;
      values.toggles()[0].click();
      const open = [values.sample(0), values.sample(0.5), values.sample(1)];
      await values.finish();
      return {focus, hidden, zero, removed,
        close:close.map(sample => sample.top), open:open.map(sample => sample.top),
        closeTransitions:close[0].count, openTransitions:open[0].count};
    `);
    const exitCode = await new Promise((resolve, reject) => {
      swift.once("error", reject);
      swift.once("exit", resolve);
    });
    assert.equal(exitCode, 0, Buffer.concat(errors).toString());
    const result = JSON.parse(Buffer.concat(output).toString());
    assert.ok(result.focus && result.hidden && result.zero && result.removed);
    assert.ok(result.closeTransitions > 0 && result.openTransitions > 0);
    assert.ok(result.close[0] > result.close[1] && result.close[1] > result.close[2]);
    assert.ok(result.open[0] < result.open[1] && result.open[1] < result.open[2]);
    process.stderr.write(`${JSON.stringify(result)}\n`);
    process.stdout.write("structured Values motion in offscreen WebKit: passed\n");
  } else {
    chrome = await launchChrome(process.env.CHROME_BIN, { profiles: process.env.CHROME_PROFILES });
    await chrome.send("Page.navigate", { url: `http://127.0.0.1:${server.address().port}/` });
    await chrome.waitFor("window.mountNodeTable !== undefined");
    await chrome.evaluate(setup);
    const measurements = [];
    for (const [width, rtl] of [
      [700, false],
      [320, true],
    ]) {
      await chrome.evaluate(`values.mount(16, ${width}, ${rtl})`);
      assert.equal(await chrome.evaluate("values.animations().length"), 0, "mount is immediate");
      const open = await chrome.evaluate("values.afterTop()");
      const previewDrawn =
        "values.toggles()[0].querySelector('.structured-branch-preview').getClientRects().length > 0";
      assert.equal(
        await chrome.evaluate(previewDrawn),
        false,
        "the first open row shows only the count",
      );
      const closed = await chrome.evaluate(`(() => {
      values.rows()[1].querySelector('button').focus();
      values.toggles()[0].click();
      return {focus:document.activeElement === values.toggles()[0],
        expanded:values.toggles()[0].getAttribute('aria-expanded'),
        start:values.sample(0), middle:values.sample(0.5), end:values.sample(1)};
    })()`);
      assert.equal(closed.focus, true, "focus returns before the closing frame");
      assert.equal(closed.expanded, "false");
      assert.ok(
        closed.start.glyphCount > 0 &&
          closed.start.glyph > closed.middle.glyph &&
          closed.middle.glyph > closed.end.glyph,
        "the production glyph rotates closed",
      );
      assert.equal(
        await chrome.evaluate(previewDrawn),
        true,
        "closing restores the abbreviated preview",
      );
      assert.ok(closed.start.count > 0, "close has native CSS transitions");
      assert.ok(closed.start.rows.every((row) => row.inert && row.hidden === "true"));
      assert.ok(closed.start.top > closed.middle.top && closed.middle.top > closed.end.top);
      assert.ok(
        closed.end.rows.every((row) => row.height === 0),
        "no padding or border residue",
      );
      await chrome.evaluate("values.finish()");
      assert.equal(await chrome.evaluate("values.rows().length"), 2, "completion removes exits");
      const opened = await chrome.evaluate(`(() => {
      values.toggles()[0].click();
      return {start:values.sample(0), middle:values.sample(0.5), end:values.sample(1)};
    })()`);
      assert.ok(opened.start.count > 0, "user open has native CSS transitions");
      assert.ok(
        opened.start.glyphCount > 0 &&
          opened.start.glyph < opened.middle.glyph &&
          opened.middle.glyph < opened.end.glyph,
        "the production glyph rotates open",
      );
      assert.equal(
        await chrome.evaluate(previewDrawn),
        false,
        "opening hides the abbreviated preview",
      );
      assert.ok(opened.start.top < opened.middle.top && opened.middle.top < opened.end.top);
      assert.ok(Math.abs(opened.end.top - open) < 1, "reopen preserves wrapping and table layout");
      await chrome.evaluate("values.finish()");
      assert.equal(
        await chrome.evaluate(`document.querySelectorAll('table').length === 1 &&
      [...document.querySelector('tbody').children].every(row => row.tagName === 'TR' &&
        [...row.children].every(cell => cell.tagName === 'TH' || cell.tagName === 'TD'))`),
        true,
      );
      measurements.push({
        width,
        rtl,
        close: [closed.start.top, closed.middle.top, closed.end.top],
        open: [opened.start.top, opened.middle.top, opened.end.top],
      });
    }
    await chrome.evaluate("values.mount()");
    const retainedView = await chrome.evaluate(`async function retainView() {
      const host = document.getElementById('host');
      values.toggles()[0].click(); await values.finish();
      values.toggles()[0].click(); await values.finish();
      const settledEntries = host.querySelectorAll('.structured-row-enter').length;
      host.hidden = true; document.body.getBoundingClientRect();
      await values.tick();
      host.hidden = false; document.body.getBoundingClientRect();
      const settledReplay = values.rowAnimations().length;
      values.toggles()[0].click(); await values.finish();
      values.toggles()[0].click(); values.sample(0.4);
      host.hidden = true; document.body.getBoundingClientRect();
      await values.tick(); await values.tick();
      const canceledEntries = host.querySelectorAll('.structured-row-enter').length;
      host.hidden = false; document.body.getBoundingClientRect();
      const canceledReplay = values.rowAnimations().length;
      values.seeking = [];
      values.toggles()[0].click(); await values.finish();
      values.toggles()[0].click(); values.sample(0.4); values.handle.dispose();
      return {settledEntries, settledReplay, canceledEntries, canceledReplay,
        abortedEntries:host.querySelectorAll('.structured-row-enter').length};
    }; retainView()`);
    assert.deepEqual(
      retainedView,
      {
        settledEntries: 0,
        settledReplay: 0,
        canceledEntries: 0,
        canceledReplay: 0,
        abortedEntries: 0,
      },
      "showing a retained view never replays an earlier gesture",
    );
    await chrome.evaluate("values.mount(1, 700, false, false, false)");
    const loadingExit = await chrome.evaluate(`async function closeLoading() {
      values.hold = true;
      values.toggles()[0].click();
      await values.tick();
      document.body.getBoundingClientRect();
      const spinning = values.animations().some(a => a.effect.getComputedTiming().endTime === Infinity);
      values.toggles()[0].click();
      await values.finish();
      return {spinning, rows:values.rows().length};
    }; closeLoading()`);
    assert.deepEqual(
      loadingExit,
      { spinning: true, rows: 2 },
      "a spinner cannot hold the exit open",
    );
    await chrome.evaluate("values.mount(20)");
    const ownership = await chrome.evaluate(`async function check() {
    values.hold = true;
    values.more().click();
    const old = values.holds[0];
    values.toggles()[0].click();
    const aborted = old.signal.aborted;
    values.toggles()[0].click();
    const reused = values.rows().length;
    values.more().click();
    const pendingPreserved = values.holds.length === 1;
    old.resolve(); await Promise.resolve(); await Promise.resolve();
    const afterOld = values.rows().length;
    await Promise.resolve(); await Promise.resolve();
    await values.finish();
    return {aborted, reused, afterOld, pendingPreserved, complete:values.rows().length,
      inert:values.rows().some(row => row.inert || row.getAttribute('aria-hidden') === 'true')};
  }; check()`);
    assert.deepEqual(ownership, {
      aborted: false,
      reused: 19,
      afterOld: 19,
      pendingPreserved: true,
      complete: 22,
      inert: false,
    });
    assert.equal(await chrome.evaluate("values.animations().length"), 0, "More adds immediately");
    await chrome.evaluate("values.toggles()[0].click(); values.handle.dispose()");
    await chrome.evaluate("values.finish()");
    assert.equal(await chrome.evaluate("values.rows().length"), 2);

    await chrome.evaluate("values.mount()");
    const documentSwitch = await chrome.evaluate(`async function switchDocument() {
    const old = document.querySelector('table');
    values.toggles()[0].click();
    const picker = document.querySelector('select');
    picker.value = '1'; picker.dispatchEvent(new Event('change'));
    await values.tick();
    await values.finish();
    return {replaced:document.querySelector('table') !== old,
      closing:values.rows().some(row => row.inert), animations:values.animations().length};
  }; switchDocument()`);
    assert.deepEqual(documentSwitch, { replaced: true, closing: false, animations: 0 });

    for (const [count, nested] of [
      [16, false],
      [32, false],
      [64, false],
      [128, false],
      [256, false],
      [2048, false],
      [16, true],
    ]) {
      await chrome.evaluate(`values.mount(${count}, 700, false, ${nested})`);
      await chrome.evaluate(`async function grow() {
      while (values.more()) { values.more().click(); await Promise.resolve(); await Promise.resolve(); }
    }; grow()`);
      const timing = await chrome.evaluate(`async function measure() {
      document.body.getBoundingClientRect();
      const start = performance.now();
      values.toggles()[0].click();
      const scripted = performance.now();
      const mid = values.sample(0.5);
      const laidOut = performance.now();
      await values.finish();
      const opening = performance.now();
      values.toggles()[0].click();
      document.body.getBoundingClientRect();
      const openTransitions = values.rowAnimations().length;
      const openGlyphTransitions = values.glyphAnimations().length;
      const openMs = performance.now() - opening;
      const openGlyph = [values.sample(0).glyph, values.sample(0.5).glyph, values.sample(1).glyph];
      await values.finish();
      return {openTransitions, openGlyphTransitions, openGlyph, closeGlyph:mid.glyph, openMs, rows:${count * (nested ? 2 : 1)}, nested:${nested}, script:scripted-start, layout:laidOut-scripted,
        transitions:mid.count};
    }; measure()`);
      assert.ok(
        timing.openGlyphTransitions > 0 && timing.closeGlyph > 0 && timing.closeGlyph < 90,
        "the glyph animates even for oversized branches",
      );
      assert.ok(
        timing.openGlyph[0] < timing.openGlyph[1] && timing.openGlyph[1] < timing.openGlyph[2],
      );
      if (count >= 128) {
        assert.equal(timing.transitions, 0, "oversized branches remove rows immediately");
        assert.equal(timing.openTransitions, 0, "oversized branches appear immediately");
      } else {
        assert.ok(timing.transitions > 0, "small flat and nested branches animate");
        assert.ok(timing.openTransitions > 0, "small flat and nested branches enter");
      }
      measurements.push(timing);
    }
    await chrome.send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-reduced-motion", value: "reduce" }],
    });
    const reduced = [];
    for (const count of [16, 128]) {
      await chrome.evaluate(`values.mount(${count})`);
      await chrome.evaluate(`async function growReduced() {
        while (values.more()) {values.more().click(); await Promise.resolve(); await Promise.resolve();}
      }; growReduced()`);
      await chrome.evaluate("document.body.getBoundingClientRect()");
      const motion = await chrome.evaluate(`(() => {
        const row = values.rows()[1];
        row.classList.add("structured-row-enter");
        const duration = parseFloat(getComputedStyle(row.querySelector(".structured-row-slide")).transitionDuration) * 1000;
        row.classList.remove("structured-row-enter");
        const glyphDuration = parseFloat(getComputedStyle(values.toggles()[0].querySelector(".toggle-chevron")).transitionDuration) * 1000;
        values.toggles()[0].click();
        return {duration, glyphDuration, rowTravel:values.rowAnimations().length,
          active:[...new Set(values.animations().map(a => a.effect.getComputedTiming().duration))]};
      })()`);
      assert.ok(
        motion.duration <= 1 &&
          motion.glyphDuration <= 1 &&
          motion.active.every((duration) => duration <= 1),
        "rows and the production glyph use reduced motion",
      );
      if (count === 128) {
        assert.equal(motion.rowTravel, 0, "large reduced-motion branches retain only glyph travel");
      }
      await chrome.evaluate("values.finish()");
      assert.equal(await chrome.evaluate("values.rows().length"), 2);
      assert.equal(
        await chrome.evaluate("values.glyphAngle()"),
        0,
        "the reduced-motion glyph closes",
      );
      await chrome.evaluate("values.toggles()[0].click(); values.finish()");
      assert.equal(
        await chrome.evaluate("values.glyphAngle()"),
        90,
        "the reduced-motion glyph opens",
      );
      reduced.push({ rows: count, ...motion });
    }
    process.stderr.write(
      `${JSON.stringify({ measurements, retainedView, ownership, documentSwitch, reduced })}\n`,
    );
    process.stdout.write("structured Values motion in Chrome: passed\n");
  }
} finally {
  await chrome?.close();
  server.close();
}
