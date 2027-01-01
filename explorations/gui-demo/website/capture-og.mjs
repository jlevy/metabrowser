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
    const headline = document.querySelector(".mb-hero > h1")?.textContent?.trim() ?? "";
    const lead = document.querySelector(".mb-hero > h1 + p")?.textContent?.trim() ?? "";
    const subtitle = lead.includes(". ") ? lead.slice(0, lead.indexOf(". ") + 1) : lead;
    const still = document.querySelector("#still img")?.getAttribute("src") ?? "";
    if (!icon || !headline || !subtitle || !still) {
      throw new Error("Missing hero logo, headline, subtitle, or overview still on live site");
    }
    const style = document.createElement("style");
    style.textContent = \`
      html, body {
        margin: 0;
        padding: 0;
        width: 1200px;
        height: 630px;
        overflow: hidden;
        background: var(--bg);
        color: var(--text);
        font-family: var(--font-sans);
      }
      .og-canvas {
        box-sizing: border-box;
        width: 1200px;
        height: 630px;
        padding: 40px 64px 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        background: var(--bg);
      }
      .og-brand {
        display: inline-flex;
        align-items: center;
        gap: 14px;
        margin-bottom: 18px;
      }
      .og-brand img {
        display: block;
        width: 56px;
        height: 56px;
      }
      .og-brand-name {
        font-family: var(--font-sans);
        font-size: 26px;
        font-weight: var(--weight-bold);
        letter-spacing: 0.14em;
        font-variant-caps: all-small-caps;
        color: var(--text);
        line-height: 1;
      }
      .og-title {
        font-family: var(--kpress-host-font-serif);
        font-size: 52px;
        font-weight: var(--mb-prose-body-weight, 400);
        letter-spacing: -0.022em;
        line-height: 1.12;
        color: var(--text);
        max-width: 22ch;
        text-wrap: balance;
        margin: 0 0 14px;
      }
      .og-sub {
        font-family: var(--font-sans);
        font-size: 20px;
        line-height: 1.4;
        color: var(--text);
        max-width: 58ch;
        margin: 0 0 26px;
      }
      .og-frame {
        width: 100%;
        flex: 1;
        min-height: 0;
        border: var(--kpress-card-border, var(--panel-border));
        border-bottom: 0;
        border-radius: 10px 10px 0 0;
        box-shadow: var(--kpress-card-shadow, var(--shadow-md));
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
        <img src="\${icon}" width="56" height="56" alt="">
        <span class="og-brand-name">Metabrowser</span>
      </div>
      <h1 class="og-title"></h1>
      <p class="og-sub"></p>
      <div class="og-frame"><img src="\${still}" alt=""></div>
    \`;
    canvas.querySelector(".og-title").textContent = headline;
    canvas.querySelector(".og-sub").textContent = subtitle;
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

  // Assert the real self-hosted Public fonts rendered (never system fallbacks).
  const { root } = await send("DOM.getDocument", { depth: 0 });
  for (const [selector, family] of [
    [".og-title", "Gelasio"],
    [".og-brand-name", "Public Sans"],
    [".og-sub", "Public Sans"],
  ]) {
    const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector });
    assert.ok(nodeId, `Missing ${selector}`);
    const { fonts } = await send("CSS.getPlatformFontsForNode", { nodeId });
    assert.ok(
      fonts.some((f) => f.isCustomFont && f.familyName.startsWith(family)),
      `${selector}: expected ${family}, got ${JSON.stringify(fonts)}`,
    );
  }

  const shot = await send("Page.captureScreenshot", { format: "png" });
  const bytes = Buffer.from(shot.data, "base64");
  writeFileSync(output, bytes);
  console.log(`Captured ${output} (${WIDTH}x${HEIGHT}, ${bytes.length} bytes)`);
} finally {
  await browser.close();
}
