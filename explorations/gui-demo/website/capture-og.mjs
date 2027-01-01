// Render the 1200x630 Open Graph social share PNG directly in Chrome using the
// site's own self-hosted Public fontset, design tokens, logo, and Overview still.
//
// Usage:
//   node explorations/gui-demo/website/capture-og.mjs http://127.0.0.1:PORT/ website/posters/og-image.png
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { launchChrome } from "../../../tests/dom/chrome-session.mjs";

const url = new URL(process.argv[2]);
const output = process.argv[3];
assert.match(url.origin, /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/);
assert.ok(output, "Expected output PNG path");

const WIDTH = 1200;
const HEIGHT = 630;
const chrome =
  process.env.CHROME_PATH ??
  (process.platform === "darwin"
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : "google-chrome");

const browser = await launchChrome(chrome, {
  profiles: process.env.TMPDIR,
  width: WIDTH,
  height: HEIGHT,
  args: ["--force-color-profile=srgb"],
});
const { send, evaluate, waitFor } = browser;

try {
  await send("DOM.enable");
  await send("CSS.enable");
  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await send("Emulation.setDeviceMetricsOverride", {
    width: WIDTH,
    height: HEIGHT,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await send("Page.navigate", { url: url.href });
  await waitFor(
    'document.readyState === "complete" && !!document.querySelector(".mb-hero > h1")',
    60000,
  );
  await evaluate("document.fonts.ready.then(() => true)");

  await evaluate(`(async () => {
    const icon = document.querySelector(".mb-hero-logo")?.getAttribute("src") ?? "";
    const still = document.querySelector("#still img")?.getAttribute("src") ?? "";
    if (!icon || !still) {
      throw new Error("Missing hero logo or overview still on live site");
    }
    const style = document.createElement("style");
    style.textContent = \`
      * {
        box-sizing: border-box;
      }
      html, body {
        margin: 0;
        padding: 0;
        width: 1200px;
        height: 630px;
        overflow: hidden;
        background: var(--bg);
        color: var(--text);
        font-family: var(--font-sans);
        -webkit-font-smoothing: antialiased;
      }
      .og-canvas {
        width: 1200px;
        height: 630px;
        padding: 30px 56px 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        background: var(--bg);
      }
      .og-brand {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 14px;
        margin-bottom: 26px;
      }
      .og-brand img {
        display: block;
        width: 68px;
        height: 68px;
        filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.1));
      }
      .og-brand-name {
        font-family: var(--font-sans);
        font-size: 28px;
        font-weight: var(--weight-bold);
        letter-spacing: 0.2em;
        padding-left: 0.2em;
        text-transform: uppercase;
        color: var(--text);
        line-height: 1;
      }
      .og-frame {
        width: 1088px;
        flex: 1 1 auto;
        min-height: 0;
        border: 1px solid #d5dbe2;
        border-bottom: 0;
        border-radius: 12px 12px 0 0;
        box-shadow: 0 10px 32px rgba(15, 23, 42, 0.1), 0 2px 8px rgba(15, 23, 42, 0.05);
        overflow: hidden;
        background: var(--bg);
      }
      .og-frame img {
        display: block;
        width: 100%;
        height: auto;
      }
    \`;
    document.head.append(style);
    document.body.className = "";
    document.body.innerHTML = "";
    const canvas = document.createElement("div");
    canvas.className = "og-canvas";
    canvas.innerHTML = \`
      <div class="og-brand">
        <img src="\${icon}" width="68" height="68" alt="">
        <span class="og-brand-name">METABROWSER</span>
      </div>
      <div class="og-frame"><img src="\${still}" alt=""></div>
    \`;
    document.body.append(canvas);
    await Promise.all(
      [...document.images].map((img) =>
        img.complete
          ? img.decode().catch(() => {})
          : new Promise((resolve, reject) => {
              img.onload = () => img.decode().then(resolve, resolve);
              img.onerror = reject;
            }),
      ),
    );
    await document.fonts.ready;
    await new Promise(requestAnimationFrame);
  })()`);

  // Assert the real self-hosted Public font rendered (never system fallbacks).
  const { root } = await send("DOM.getDocument", { depth: 0 });
  const selector = ".og-brand-name";
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector });
  assert.ok(nodeId, `Missing ${selector}`);
  const { fonts } = await send("CSS.getPlatformFontsForNode", { nodeId });
  assert.ok(
    fonts.some((f) => f.isCustomFont && f.familyName.startsWith("Public Sans")),
    `${selector}: expected Public Sans, got ${JSON.stringify(fonts)}`,
  );

  const shot = await send("Page.captureScreenshot", { format: "png" });
  const bytes = Buffer.from(shot.data, "base64");
  writeFileSync(output, bytes);
  console.log(`Captured ${output} (${WIDTH}x${HEIGHT}, ${bytes.length} bytes)`);
} finally {
  await browser.close();
}
